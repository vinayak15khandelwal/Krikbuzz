const el = id => document.getElementById(id);
const node = (tag, text, style = "") => {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = style;
  return item;
};

async function request(path, options = {}) {
  const response = await fetch("/api/" + path, { signal: AbortSignal.timeout(path.startsWith("auth/") ? 25000 : 6000), ...options });
  const body = await response.json();
  if (!response.ok) throw Object.assign(new Error(body.detail || "Request failed"), { status: response.status });
  return body;
}

let match;
let needsSnapshot = true;
let historyBalls = [];
let cursor = 0;
const labels = { W: "Wicket", Wd: "Wide", Nb: "No-ball", 0: "Dot ball", 1: "Single", 4: "Four", 6: "Six" };

function chip(value) {
  const style = { W: "wicket", 4: "boundary", 6: "six", "": "pending" };
  return node("span", value, "chip " + (style[value] || ""));
}

function situation(b) {
  if (b.ended && b.target) {
    if (b.runs >= b.target) return match.teams[1] + " win by " + (10 - b.wickets) + " wickets";
    const margin = b.target - 1 - b.runs;
    return margin ? match.teams[0] + " win by " + margin + " runs" : "Match tied";
  }
  if (b.ended) return match.teams[1] + " need " + (b.runs + 1) + " to win";
  const chase = b.target ? "Need " + (b.target - b.runs) + " off " + (match.limit - b.legalBalls) :  (match.limit - b.legalBalls) + " balls left";
  return chase + "  ·  CRR " + b.runRate.toFixed(2);
}

function draw(b) {
  el("meta").textContent = "Game " + b.game + "   ·   Five overs   ·   Innings " + b.innings;
  el("batting").textContent = match.teams[b.innings - 1];
  el("total").textContent = b.runs + "/" + b.wickets;
  el("overs").textContent = b.overs + " ov";
  el("situation").textContent = situation(b) + (b.nextFreeHit && !b.ended ? " · Free hit next" : "");
  const innings = historyBalls.filter(x => x.game === b.game && x.innings === b.innings);
  const over = innings.filter(x => x.over === b.over);
  const chips = over.map(x => chip(x.outcome));
  for (let n = b.legalBalls; n < b.over * 6 && !b.ended; n++) chips.push(chip(""));
  el("chips").replaceChildren(...chips);
  el("over").textContent = "Over " + b.over;
  el("feed").replaceChildren(...innings.slice(-10).reverse().map(x => {
    const row = node("li", "");
    row.append(node("b", (x.over - 1) + "." + x.ball), chip(x.outcome),
      node("div", x.commentary || x.bowler + " to " + x.batter + " — " +
        (labels[x.outcome] || x.batRuns + " runs"), "call"));
    return row;
  }));
  el("overRuns").textContent = b.overRuns + (b.overRuns === 1 ? " run" : " runs");
  el("opponent").textContent = "vs " + match.teams[2 - b.innings];
  drawSheet(b);
  if (navigator.onLine) {
    try { localStorage.setItem("krikbuzz.public.v1", JSON.stringify({match, historyBalls})); } catch {}
  }
}

function makeTable(title, headings, rows) {
  const table = node("table", "");
  const head = table.createTHead().insertRow();
  for (const label of [title, ...headings]) {
    const th = node("th", label);
    th.scope = "col";
    head.append(th);
  }
  const body = table.createTBody();
  for (const fields of rows) {
    const row = body.insertRow();
    fields.forEach(value => row.insertCell().textContent = value);
  }
  return table;
}

function drawSheet(b) {
  if (el("inn").dataset.game !== String(b.game)) {
    el("inn").dataset.game = b.game;
    el("inn").value = "live";
  }
  el("inn").options[2].disabled = b.innings < 2;
  const number = Number(el("inn").value) || b.innings;
  const rows = historyBalls.filter(x => x.game === b.game && x.innings === number);
  if (!rows.length) return;
  const end = rows.at(-1);
  const bat = new Map(), bowl = new Map();
  const totals = Array(match.limit / 6).fill(0);
  let extras = 0;
  for (const x of rows) {
    for (const name of [x.batter, x.partner]) {
      if (!bat.has(name)) bat.set(name, {runs:0, balls:0, fours:0, sixes:0, out:false});
    }
    const player = bat.get(x.batter);
    player.runs += x.batRuns;
    player.balls += Number(x.outcome !== "Wd");
    player.fours += Number(x.batRuns === 4);
    player.sixes += Number(x.batRuns === 6);
    player.out = x.wicket;
    if (!bowl.has(x.bowler)) bowl.set(x.bowler, {runs:0, balls:0, wickets:0});
    const bowler = bowl.get(x.bowler);
    bowler.balls += Number(!x.extras);
    bowler.runs += x.batRuns + x.extras;
    bowler.wickets += Number(x.wicket);
    extras += x.extras;
    totals[x.over - 1] += x.batRuns + x.extras;
  }
  el("caption").textContent = match.teams[number-1] + " · " + end.runs + "/" + end.wickets + " · " + end.overs + " overs";
  const batting = [...bat].map(([name,p]) => [name + (p.out ? " · out" : ""),p.runs,p.balls,p.fours,p.sixes,
    p.balls ? (100*p.runs/p.balls).toFixed(1) : "–"]);
  const bowling = [...bowl].map(([name,p]) => [name,Math.floor(p.balls/6)+"."+p.balls%6,p.runs,p.wickets,
    p.balls ? (6*p.runs/p.balls).toFixed(2) : "–"]);
  el("stats").replaceChildren(makeTable("Batting", ["R","B","4s","6s","SR"], batting),
    makeTable("Bowling", ["O","R","W","Econ"], bowling));
  el("chartTag").textContent = "Innings " + number;
  el("bars").replaceChildren(...totals.map((runs,index) => {
    const bar = node("div", index < end.over ? runs : "–", index+1 === end.over ? "bar active" : "bar");
    const fill = node("div", "");
    fill.style.height = 3 + 91*runs / Math.max(...totals,1) + "px";
    bar.append(fill,node("small","Ov "+(index+1)));
    return bar;
  }));
  const count = n => rows.filter(x => x.batRuns === n).length;
  el("counts").replaceChildren(...[["Fours",count(4)],["Sixes",count(6)],["Extras",extras]].map(([label,value]) => {
    const cell = node("div","");
    cell.append(node("small",label),node("b",value));
    return cell;
  }));
}
el("inn").onchange = () => { if (match && historyBalls.length) drawSheet(historyBalls.at(-1)); };
let starting = false;
let socket;
let retries = 0;
let retryTimer;
let watchdog;

function statusLabel(text, live = false) {
  el("status").textContent = text;
  el("status").className = live ? "live" : "";
  el("stale").hidden = live;
  const last = historyBalls.at(-1);
  el("stale").textContent = last ? "Last known score · " + new Date(last.createdAt).toLocaleString() : "Waiting for a connection. No saved score yet.";
  if (live) updateFans();
  renderPicks();
}

function retry() {
  clearTimeout(watchdog);
  clearTimeout(retryTimer);
  statusLabel(navigator.onLine ? "Reconnecting…" : "Offline");
  const delay = Math.min(10000, 350 * 2 ** Math.min(retries++, 5));
  retryTimer = setTimeout(connect, delay + Math.random() * 250);
}

function consume(ball) {
  if (ball.type !== "ball" || ball.seq <= cursor) return;
  if (ball.seq !== cursor + 1) throw new Error("Sequence gap");
  historyBalls.push(ball);
  if (historyBalls.length > 120) historyBalls.shift();
  cursor = ball.seq;
}

async function connect() {
  clearTimeout(retryTimer);
  if (socket || starting) return;
  if (!navigator.onLine) return retry();
  starting = true;
  try {
    if (needsSnapshot) {
      const [demo] = await request("matches");
      const start = Math.max(0, (demo.latest?.seq || 0) - 120);
      const { balls } = await request("matches/demo/balls?since=" + start);
      cursor = start;
      historyBalls = [];
      balls.forEach(consume);
      match = demo;
      needsSnapshot = false;
      if (balls.length) draw(balls.at(-1));
    }
    if (socket) return;
    const url = new URL("/ws", location.href);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    url.search = new URLSearchParams({ matchId: "demo", since: cursor });
    const ws = socket = new WebSocket(url);
    function arm() {
      clearTimeout(watchdog);
      watchdog = setTimeout(() => ws.close(), 8500);
    }
    arm();
    ws.onopen = () => {
      syncRoom();
      statusLabel(retries ? "Syncing…" : "Live", !retries);
      updateFans(true);
    };
    ws.onmessage = event => {
      if (ws !== socket || ws.readyState !== WebSocket.OPEN) return;
      try {
        const ball = JSON.parse(event.data);
        if (ball.type === "chat") return addMessage(ball, true);
        if (ball.type === "summary") return showRecap(ball);
        if (ball.type !== "ball") return;
        consume(ball);
        if (historyBalls.at(-1).seq === ball.seq) draw(ball);
        retries = 0;
        statusLabel("Live", true);
        arm();
      } catch {
        ws.close();
      }
    };
    ws.onclose = event => {
      if (ws !== socket) return;
      socket = null;
      if (event.code === 1008) needsSnapshot = true;
      retry();
    };
  } catch {
    retry();
  } finally {
    starting = false;
  }
}
window.addEventListener("offline", () => {
  statusLabel("Offline");
  socket?.close();
});
window.addEventListener("online", connect);

const dialog = document.querySelector("dialog");
const form = el("form");
let signup = false;
let session;
function mode(create) {
  signup = create;
  el("nameLabel").hidden = !create;
  form.elements.name.required = create;
  form.elements.password.autocomplete = create ? "new-password" : "current-password";
  el("title").textContent = el("submit").textContent = create ? "Create account" : "Sign in";
  el("switch").textContent = create ? "Sign in" : "Create account";
  el("error").textContent = "";
}
el("account").onclick = async () => {
  if (!session) {
    mode(false);
    dialog.showModal();
    return;
  }
  try {
    await request("auth/logout", { method: "POST", headers: { Authorization: "Bearer " + session.token } });
    resetSession();
  } catch {
    el("account").textContent = "Retry sign out";
  }
};
el("close").onclick = () => dialog.close();
dialog.onclose = () => form.reset();
el("switch").onclick = () => mode(!signup);
form.onsubmit = async event => {
  event.preventDefault();
  el("submit").disabled = true;
  try {
    session = await request("auth/" + (signup ? "signup" : "login"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(form)))
    });
    el("account").textContent = "Sign out · " + session.user.name;
    dialog.close();
    updateFans(true);
    renderPicks();
  } catch (error) {
    el("error").textContent = error.message;
  } finally {
    el("submit").disabled = false;
  }
};

const choices = [...document.querySelectorAll("#choices button")];
let picks = [];
let leaders = [];
let saving = false;
let revision = 0;
let notice = "";
let refreshedAt = "";
let refreshTimer;

function sameOver(a, b) {
  return a && b && a.game === b.game && a.innings === b.innings && a.over === b.over;
}

function renderPicks() {
  const latest = historyBalls.at(-1);
  const target = latest?.nextPrediction;
  if (!target) return;
  const selected = picks.find(p => sameOver(p, target));
  const live = el("status").classList.contains("live");
  const targetKey = [target.game, target.innings, target.over].join("/");
  if (el("target").dataset.key !== targetKey) notice = "";
  el("target").dataset.key = targetKey;
  el("target").textContent = match.teams[target.innings - 1] + " · Innings " + target.innings +
    " · Over " + target.over + (target.game !== latest.game ? " · Next game" : "");
  el("pickState").textContent = !live ? "Syncing" : selected ? "Saved" : saving ? "Saving…" : "Open";
  for (const button of choices) {
    button.disabled = !live || !!selected || saving;
    button.classList.toggle("picked", selected?.bucket === button.dataset.bucket);
  }
  const active = picks.find(p => p.status === "pending" && sameOver(p, latest));
  const last = picks.find(p => p.status === "scored");
  const hint = selected ? "Your pick is " + selected.bucket + ". One entry per over." :
    session ? "Choose once before the first delivery." : "Sign in to predict. Free to play.";
  const progress = active ? " In play: " + active.bucket + "." :
    last ? " Last result: +" + last.points + " pts." : "";
  const message = notice || hint + progress;
  if (el("feedback").textContent !== message) el("feedback").textContent = message;
  el("myHistory").hidden = !picks.length;
  el("results").replaceChildren(...picks.map(p => {
    const result = p.status === "scored" ? p.actualRuns + " runs · +" + p.points + " pts" :
      p.status === "void" ? "Over skipped" : "Pending";
    return node("p", "Game " + p.game + " · Inn " + p.innings + " · Ov " + p.over + " · " + p.bucket + " → " + result);
  }));
}

function renderBoard() {
  const me = leaders.find(row => row.userId === session?.user.id);
  el("myRank").hidden = !me;
  el("myRank").textContent = me ? "You · #" + me.rank + " · " + me.points + " pts · " + me.exact + " exact" : "";
  const rows = leaders.map(person => {
    const li = node("li", "");
    li.append(node("b", "#" + person.rank), node("strong", person.name), node("span", person.points + " pts"));
    return li;
  });
  el("ranking").replaceChildren(...(rows.length ? rows :
    [node("li", "The first scored prediction will appear here when its over ends.", "empty")]));
}

function updateFans(force = false) {
  const ball = historyBalls.at(-1);
  if (!ball?.nextPrediction) return;
  // One revision per closing delivery, including shortened innings.
  if (!force && refreshedAt && !ball.overComplete) return;
  const key = String(ball.seq);
  if (!force && key === refreshedAt) return;
  if (!force && key !== refreshedAt) notice = "";
  refreshedAt = key;
  const id = ++revision;
  clearTimeout(refreshTimer);
  // Coalesce replay bursts into one standings request.
  refreshTimer = setTimeout(async () => {
    try {
      const [board, mine] = await Promise.all([
        request("matches/demo/leaderboard"),
        session ? request("matches/demo/predictions/me", {
          headers: { Authorization: "Bearer " + session.token }
        }) : Promise.resolve({ predictions: [] })
      ]);
      if (id !== revision) return;
      if (notice.startsWith("Could not confirm")) notice = "";
      leaders = board.leaderboard;
      picks = mine.predictions;
      renderBoard();
      renderPicks();
    } catch (error) {
      if (id !== revision) return;
      if (error.status === 401) return resetSession();
      el("ranking").replaceChildren(node("li", "Scores unavailable. Retrying…"));
      refreshTimer = setTimeout(() => updateFans(true), 3000);
    }
  }, 100);
}

function resetSession() {
  session = null;
  picks = [];
  notice = "";
  el("account").textContent = "Sign in";
  renderBoard();
  renderPicks();
  updateFans(true);
}

for (const button of choices) {
  button.onclick = async () => {
    if (!session) return el("account").click();
    const owner = session;
    const target = historyBalls.at(-1).nextPrediction;
    saving = true;
    notice = "";
    renderPicks();
    try {
      const saved = await request("matches/demo/predictions", {
        method: "POST",
        headers: { Authorization: "Bearer " + owner.token, "Content-Type": "application/json" },
        body: JSON.stringify({ ...target, bucket: button.dataset.bucket })
      });
      if (owner === session) picks = [saved, ...picks.filter(p => !sameOver(p, saved))];
    } catch (error) {
      if (owner !== session) return;
      if (error.status === 401) return resetSession();
      notice = error.status ? error.message : "Could not confirm your pick. Checking…";
    } finally {
      saving = false;
      renderPicks();
      updateFans(true);
    }
  };
}

const viewButtons = document.querySelectorAll(".views button");
const room = el("messages");
let unread = 0;
let summarySeq = 0;
let chatTimer;
let recentIds = new Set();

for (const button of viewButtons) {
  button.onclick = () => {
    for (const option of viewButtons) {
      const active = option === button;
      option.setAttribute("aria-pressed", String(active));
      el(option.getAttribute("aria-controls")).hidden = !active;
    }
    if (!el("chatPanel").hidden) {
      unread = 0;
      el("unread").textContent = "";
      room.scrollTop = room.scrollHeight;
    }
  };
}

function addMessage(item, incoming) {
  if (recentIds.has(item.id)) return;
  recentIds.add(item.id);
  el("emptyChat")?.remove();
  const follow = room.scrollHeight - room.scrollTop - room.clientHeight < 48;
  const row = node("p", "");
  row.dataset.id = item.id;
  const when = new Date(item.createdAt).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
  row.append(node("strong", item.name), node("small", when), node("span", item.text));
  const later = [...room.children].find(sibling => Number(sibling.dataset.id) > item.id);
  room.insertBefore(row, later || null);
  while (room.children.length > 50) {
    recentIds.delete(Number(room.firstChild.dataset.id));
    room.firstChild.remove();
  }
  if (follow || !incoming) room.scrollTop = room.scrollHeight;
  if (incoming && el("chatPanel").hidden) el("unread").textContent = String(++unread);
}

function showRecap(data) {
  if (!data || data.seq <= summarySeq) return;
  summarySeq = data.seq;
  el("summaryTitle").textContent = "Game " + data.game + " · Innings " + data.innings;
  el("highlights").replaceChildren(...data.highlights.map((line, i) => {
    const row = node("p", "");
    row.append(node("b", "0" + (i + 1)), node("span", line));
    return row;
  }));
}

async function syncRoom() {
  clearTimeout(chatTimer);
  try {
    const [chat, recap] = await Promise.all([request("matches/demo/chat"), request("matches/demo/summary")]);
    chat.messages.forEach(m => addMessage(m, false));
    if (el("emptyChat")) el("emptyChat").textContent = "Start the conversation. How was that over?";
    showRecap(recap.summary);
  } catch {
    if (el("emptyChat")) el("emptyChat").textContent = "Reconnecting to chat…";
    chatTimer = setTimeout(syncRoom, 5000);
  }
}

el("chatForm").onsubmit = async event => {
  event.preventDefault();
  if (!session) return el("account").click();
  const input = el("message");
  const text = input.value.trim();
  if (!text) return;
  const button = event.currentTarget.querySelector("button");
  button.disabled = true;
  el("chatInfo").textContent = "Checking message…";
  try {
    const saved = await request("matches/demo/chat", {
      method: "POST", headers: { Authorization: "Bearer " + session.token, "Content-Type": "application/json" },
      body: JSON.stringify({ text })
    });
    addMessage(saved, false);
    if (input.value.trim() === text) input.value = "";
    el("chatInfo").textContent = "Sent";
  } catch (error) {
    if (error.status === 401) resetSession();
    el("chatInfo").textContent = error.status ? error.message : "Could not confirm delivery. Check chat before retrying.";
  } finally {
    button.disabled = false;
  }
};

el("askForm").onsubmit = async event => {
  event.preventDefault();
  const question = el("question").value.trim();
  if (!question) return;
  const controls = el("askPanel").querySelectorAll("button,input");
  controls.forEach(c => c.disabled = true);
  el("answer").textContent = "Checking the scorebook…";
  try {
    const result = await request("matches/demo/ask", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question })
    });
    el("answer").replaceChildren(node("div", result.answer), node("small", "Through delivery #" + result.seq));
  } catch (error) {
    el("answer").textContent = error.status ? error.message : "Scorebook unavailable. Try again.";
  } finally {
    controls.forEach(c => c.disabled = false);
  }
};

for (const button of document.querySelectorAll(".suggest button")) {
  button.onclick = () => {
    el("question").value = button.dataset.q;
    el("askForm").requestSubmit();
  };
}
try {
  const cached = JSON.parse(localStorage.getItem("krikbuzz.public.v1"));
  if (cached?.historyBalls?.length) {
    match = cached.match;
    historyBalls = cached.historyBalls;
    cursor = historyBalls.at(-1).seq;
    draw(historyBalls.at(-1));
    statusLabel("Syncing…");
    // A new visit loads a fresh snapshot. An open tab reconnects with its cursor.
  }
} catch {}
connect();
