import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

import commentary
import predictions
from cricket import advance, sample


@contextmanager
def db():
    path = Path(os.getenv("KRK_DB", "data/live.sqlite"))
    path.parent.mkdir(exist_ok=True, parents=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with db() as conn:
        conn.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
          password BLOB NOT NULL, role TEXT NOT NULL DEFAULT 'fan'
          CHECK(role IN ('fan','admin'))
        );
        CREATE TABLE IF NOT EXISTS sessions(
          digest BLOB PRIMARY KEY, user_id INTEGER REFERENCES users(id),
          expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS balls(
          match_id TEXT NOT NULL, seq INTEGER NOT NULL, payload TEXT NOT NULL,
          PRIMARY KEY(match_id,seq)
        );
        """ + predictions.SCHEMA)


def latest(conn):
    row = conn.execute("SELECT payload FROM balls WHERE match_id='demo' ORDER BY seq DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row else None


def deliver(outcome=None, bank=None):
    with db() as conn:
        # Reserve the write lock before reading. Timer and admin calls share this path.
        conn.execute("BEGIN IMMEDIATE")
        previous = latest(conn)
        event = advance(previous, outcome or sample())
        predictions.apply_ball(conn, previous, event)
        event["commentary"] = commentary.render(event, bank)
        event["commentarySource"] = "model" if bank and event["outcome"] in bank else "stats"
        event["createdAt"] = time.time_ns() // 1_000_000
        conn.execute("INSERT INTO balls VALUES ('demo',?,?)", (event["seq"], json.dumps(event)))
    return event


def replay(since):
    with db() as conn:
        rows = conn.execute("SELECT payload FROM balls WHERE match_id='demo' AND seq>? ORDER BY seq", (since,))
        return [json.loads(row[0]) for row in rows]


def page_after(cursor, through, size=128):
    with db() as conn:
        rows = conn.execute(
            "SELECT seq,payload FROM balls WHERE match_id='demo' AND seq>? AND seq<=? ORDER BY seq LIMIT ?",
            (cursor, through, size),
        )
        return [(row["seq"], row["payload"]) for row in rows]
