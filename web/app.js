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
  if (!response.ok) throw new Error(body.detail || "Request failed");
  return body;
}

let match;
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
  const chase = b.target ? "Need " + (b.target - b.runs) + " off " + (match.limit - b.legalBalls) : "vs " + match.teams[1];
  return chase + "  ·  CRR " + b.runRate.toFixed(2);
}

function draw(b) {
  el("meta").textContent = "Demo " + b.game + "   /   Five overs   /   Innings " + b.innings;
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
      node("strong", labels[x.outcome] || x.batRuns + " runs"),
      node("span", x.bowler + " to " + x.batter));
    return row;
  }));
  const totals = Array(match.limit / 6).fill(0);
  innings.forEach(x => totals[x.over - 1] += x.batRuns + x.extras);
  el("bars").replaceChildren(...totals.map((runs, index) => {
    const bar = node("div", index < b.over ? runs : "–", index + 1 === b.over ? "bar active" : "bar");
    const fill = node("div", "");
    fill.style.height = 3 + 96 * runs / Math.max(...totals, 1) + "px";
    bar.append(fill, node("small", "Ov " + (index + 1)));
    return bar;
  }));
  el("players").replaceChildren(...[["Batter", b.batter], ["Non-striker", b.partner], ["Bowler", b.bowler]].map(([role, name]) => {
    const row = node("div", "", "player");
    row.append(node("span", role), node("strong", name));
    return row;
  }));
}

async function poll() {
  try {
    if (!match) {
      [match] = await request("matches");
      // Backfill a bounded window for the graphs, even after weeks of play.
      cursor = Math.max(0, (match.latest?.seq || 0) - 120);
    }
    const { balls } = await request("matches/demo/balls?since=" + cursor);
    if (balls.length) {
      historyBalls = historyBalls.concat(balls).slice(-120);
      draw(balls.at(-1));
      cursor = balls.at(-1).seq;
    }
    el("status").textContent = "Live";
    el("status").className = "live";
  } catch {
    el("status").textContent = "Retrying…";
    el("status").className = "";
  } finally {
    setTimeout(poll, 1000);
  }
}
poll();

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
    session = null;
    el("account").textContent = "Sign in";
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
  } catch (error) {
    el("error").textContent = error.message;
  } finally {
    el("submit").disabled = false;
  }
};
