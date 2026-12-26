"""Persistent chat, snapshots and background editorial work for the demo match."""
import asyncio
from collections import deque
import json
import logging
import re
import time
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

import auth
import facts
import alerts
import store
from provider import Model

router = APIRouter(prefix="/api/matches/{match_id}")
SCHEMA = """
CREATE TABLE IF NOT EXISTS chat(
    id INTEGER PRIMARY KEY, match_id TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL,
    created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_history ON chat(match_id,id);
CREATE INDEX IF NOT EXISTS chat_window ON chat(match_id,user_id,created);
CREATE TABLE IF NOT EXISTS recaps(
    seq INTEGER PRIMARY KEY, payload TEXT NOT NULL
);
"""


def snapshot(through=None, innings_only=False):
    with store.db() as conn:
        events = []
        rows = conn.execute(
            "SELECT payload FROM balls WHERE match_id='demo' AND seq<=? ORDER BY seq DESC",
            (through if through is not None else 2**63 - 1,))
        for row in rows:
            b = json.loads(row[0])
            if events and (b["game"] != events[0]["game"] or
                           innings_only and b["innings"] != events[0]["innings"]):
                break
            events.append(b)
        return events[::-1]


def history(since):
    with store.db() as conn:
        rows = conn.execute("""
            SELECT c.id, u.name, c.text, c.created AS createdAt FROM chat c
            JOIN users u ON c.user_id=u.id
            WHERE c.match_id='demo' AND c.id>? ORDER BY c.id DESC LIMIT 50
        """, (since,))
        return [dict(r, type="chat", matchId="demo") for r in rows][::-1]


def recent_count(conn, uid, now):
    return conn.execute("""
        SELECT COUNT(*) FROM chat WHERE user_id=? AND match_id='demo' AND created>?
    """, (uid, now - 10000)).fetchone()[0]


def full_window(uid):
    with store.db() as conn:
        return recent_count(conn, uid, time.time_ns() // 1_000_000) >= 5


def persist(user, text):
    with store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = time.time_ns() // 1_000_000
        if recent_count(conn, user["id"], now) >= 5:
            raise HTTPException(429, "Five messages per 10 seconds. Please wait.")
        key = conn.execute("INSERT INTO chat(match_id,user_id,text,created) VALUES('demo',?,?,?)",
                           (user["id"], text, now)).lastrowid
        return dict(type="chat", matchId="demo", id=key, name=user["name"], text=text, createdAt=now)


def recap():
    with store.db() as conn:
        row = conn.execute("SELECT payload FROM recaps ORDER BY seq DESC LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None


def save_recap(result):
    with store.db() as conn:
        conn.execute("INSERT OR REPLACE INTO recaps VALUES (?,?)", (result["seq"], json.dumps(result)))


class Studio:
    def __init__(self, hub):
        self.hub = hub
        self.model = Model()
        self.chat_lock = asyncio.Lock()
        self.tasks = set()
        self.questions = deque()
        self.attempts = deque()
        self.bank_ready = False
        self.alert_task = None
        self.last_editorial_seq = 0

    def start(self, work):
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self.finished)
        return task

    def finished(self, task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception():
            logging.error("Background work failed (%s)", type(task.exception()).__name__)

    async def close(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.model.close()

    async def warm(self):
        if not self.model.key:
            return
        while True:
            bank = await self.model.bank()
            self.hub.bank = {**self.hub.bank, **bank}
            self.bank_ready = len(self.hub.bank) == 9
            await asyncio.sleep(3600 if self.bank_ready else 60)

    def after(self, ball):
        if ball.get("wicket") and (self.alert_task is None or self.alert_task.done()):
            self.alert_task = self.start(alerts.dispatch(ball))
        if ball["ended"]:
            self.start(self.summarize(ball))

    async def summarize(self, ball):
        rows = await asyncio.to_thread(snapshot, ball["seq"], True)
        candidates = facts.highlights(rows)
        # Idle innings still have a durable recap. Defer model selection until viewed.
        order = None
        if self.hub.listeners or self.hub.outbox is not None:
            self.last_editorial_seq = max(self.last_editorial_seq, ball["seq"])
            order = await self.model.select(candidates)
        result = dict(type="summary", seq=ball["seq"], game=ball["game"],
                      innings=ball["innings"], source="model" if order else "stats",
                      highlights=[candidates[i] for i in (order or [0, 1, 2])])
        await asyncio.to_thread(save_recap, result)
        self.hub.notify(result)


# Catch obvious abuse even when the provider is down. No arbitrary text is published
# without model approval. The restricted fallback accepts only familiar sports cheers.
BLOCK = re.compile(r"\b(?:f+u+c+k+\w*|s+h+i+t+\w*|bitch\w*|assholes?|bastards?|idiots?|"
                   r"morons?|stupid|losers?|scum|trash|useless|dumb\w*|kys|kill yourself|"
                   r"i will kill you|chutiya\w*|madarchod\w*|bhenchod\w*|behenchod\w*)\b")
CHEER = re.compile(r"(?:great|nice|good|amazing|brilliant|what a|love that) (?:shot|ball|catch|six|four|game|over|match|hit|wicket|bowling|batting)|well played|go (?:mumbai|delhi)|hello|hi|wow|gg")


def normalize(text):
    clean = unicodedata.normalize("NFKC", text).casefold()
    clean = "".join(c for c in clean if unicodedata.category(c) != "Cf")
    return re.sub(r"[^\w]+", " ", clean.translate(str.maketrans("01345@", "oieasa"))).strip()


class Message(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=280)

    @field_validator("text")
    @classmethod
    def visible(cls, value):
        if not any(unicodedata.category(c)[0] in "LNS" for c in value):
            raise ValueError("Enter a message")
        return value


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=240)


def limit(queue, key, count, seconds):
    now = time.monotonic()
    while queue and queue[0][0] <= now - seconds:
        queue.popleft()
    if sum(k == key for _, k in queue) >= count:
        raise HTTPException(429, "Too many requests. Try again shortly.")
    queue.append((now, key))


@router.get("/chat")
def messages(since: int = 0):
    if not 0 <= since < 2**63:
        raise HTTPException(422, "Invalid chat cursor")
    return {"messages": history(since)}


@router.post("/chat")
async def post_chat(body: Message, request: Request, user=Depends(auth.current)):
    studio = request.app.state.studio
    limit(studio.attempts, user["id"], 15, 10)
    cleaned = normalize(body.text)
    if BLOCK.search(cleaned) or BLOCK.search(normalize(user["name"])):
        raise HTTPException(422, "Please keep chat respectful.")
    # Avoid spending a provider call on a full window. persist repeats the check
    # while holding the database lock, so concurrent approvals cannot slip past it.
    if await asyncio.to_thread(full_window, user["id"]):
        raise HTTPException(429, "Five messages per 10 seconds. Please wait.")
    approved = await studio.model.moderate(body.text)
    if approved is False:
        raise HTTPException(422, "Please keep chat respectful.")
    if approved is None and not CHEER.fullmatch(cleaned):
        raise HTTPException(503, "Moderation unavailable. Try “Great shot!” or “Well played!”")
    async with studio.chat_lock:
        result = await asyncio.to_thread(persist, user, body.text)
        studio.hub.notify(result)
    return result


@router.get("/summary")
async def summary(request: Request):
    saved = await asyncio.to_thread(recap)
    studio = request.app.state.studio
    if (saved and saved["source"] == "stats" and studio.model.key
            and saved["seq"] > studio.last_editorial_seq and not studio.model.retry_seconds()):
        # Reserve this sequence before awaiting so simultaneous readers share one edit.
        studio.last_editorial_seq = saved["seq"]
        rows = await asyncio.to_thread(snapshot, saved["seq"], True)
        candidates = facts.highlights(rows)
        order = await studio.model.select(candidates)
        if order:
            saved.update(source="model", highlights=[candidates[i] for i in order])
            await asyncio.to_thread(save_recap, saved)
            if (await asyncio.to_thread(recap))["seq"] == saved["seq"]:
                studio.hub.notify(saved)
    return {"summary": saved}


@router.get("/ai-status")
async def status(request: Request):
    studio = request.app.state.studio
    return dict(configured=bool(studio.model.key), ready=studio.model.ready,
                commentaryOutcomes=len(studio.hub.bank),
                providerHttpStatus=studio.model.last_status,
                retryAfterSeconds=studio.model.retry_seconds())


@router.post("/ask")
async def ask(body: Question, request: Request):
    studio = request.app.state.studio
    limit(studio.questions, request.client.host if request.client else "local", 20, 60)
    question = body.question
    rows = await asyncio.to_thread(snapshot)
    seq = rows[-1]["seq"] if rows else 0
    local = facts.classify(question)
    if not facts.supported(question):
        return {"answer": facts.REFUSAL, "seq": seq, "source": "unsupported"}
    label = await studio.model.intent(question)
    # A model may map a paraphrase missed by the deterministic patterns.
    # Never accept a contradictory classification over an explicit statistic.
    intent = local or label
    return {"answer": facts.answer(rows, intent, question), "seq": seq,
            "source": "model+stats" if label and label == intent else "stats"}
