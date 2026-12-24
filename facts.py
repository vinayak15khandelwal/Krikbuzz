"""Every displayed statistic comes from one consistent slice of the log."""
from collections import Counter
import re

from cricket import TEAMS, LIMIT

REFUSAL = "I can't answer that from the recorded deliveries. Try the score, top scorer or boundaries."


def leaders(rows):
    totals = Counter()
    for b in rows:
        totals[b["batter"]] += b["batRuns"]
    high = max(totals.values())
    names = ", ".join(name for name, runs in totals.items() if runs == high)
    unit = "run" if high == 1 else "runs"
    return f"Top scorer{'s' if ',' in names else ''}: {names} ({high} {unit}{' each' if ',' in names else ''})."


def highlights(rows):
    b = rows[-1]
    overs = Counter()
    for ball in rows:
        overs[ball["over"]] += ball["batRuns"] + ball["extras"]
    best = max(overs, key=overs.get)
    counts = Counter(x["outcome"] for x in rows)
    return [
        f"{TEAMS[b['innings']-1]} finished on {b['runs']}/{b['wickets']} in {b['overs']} overs.",
        leaders(rows),
        f"Over {best} yielded {overs[best]} runs, the highest over total.",
        f"Boundaries: {counts['4']} fours and {counts['6']} sixes.",
        f"Extras: {counts['Wd']} wides and {counts['Nb']} no-balls.",
        f"Dot balls: {counts['0']}.",
    ]


PATTERNS = {
    "top": r"top scorers?|highest run scorer|highest scorer|most runs|leading (?:run )?scorer|scored (?:the )?most|leading batter|leads the scoring",
    "rate": r"run rate|crr",
    "chase": r"target|runs (?:needed|required|left)|need to win|balls (?:left|remaining)",
    "last": r"last (?:ball|delivery)|latest (?:ball|delivery)",
    "sixes": r"sixes|6s|maximums",
    "fours": r"fours|4s",
    "boundaries": r"boundaries|boundary count",
    "extras": r"extras|wides|no balls",
    "dots": r"dots|dot balls",
    "wickets": r"wickets|wicket count",
    "score": r"score|total runs|current total|scorecard|scoreboard|how many runs",
    "overs": r"overs|legal balls",
}


# Only a small cricket vocabulary is supported. Unknown names, dates, requests
# for predictions and attempts to inject instructions never reach the model.
WORDS = set("""
who s whos what whats is has the in this game match so far right now at moment
of today our current currently score scoring scored total totals runs run many much
how did are have been hit were made make lost taken fallen fall got does do need
to win chase target required needed left remaining top highest leading scorer scorers
batsman batsmen batter batters player with most more than by rate crr and or
show tell give me please can you provide count number for first second innings
last latest ball delivery legal balls overs over sixes fours 6s 4s boundaries
boundary extras wide wides no dot dots wickets wicket happened update on
batting team summary get any points tally scored leader leads leading ahead
best batting performance list big hits maximums standings situation going
chasing requirement scored yet overall scoreboard scorecard been conceded
""".split())


def supported(question):
    q = re.sub(r"[^a-z0-9]+", " ", question.lower()).strip()
    if not q or set(q.split()) - WORDS:
        return False
    if any(part in q for part in ("required run rate", "first over", "last over", "last game",
                                   "last match", "first ball", "last innings", "first and second",
                                   "second over", "who hit", "who took", "who made the last")):
        return False
    return True


def classify(question):
    q = re.sub(r"[^a-z0-9]+", " ", question.lower()).strip()
    if not supported(question):
        return None
    for key, pattern in PATTERNS.items():
        if re.search(r"\b(?:" + pattern + r")\b", q):
            return key
    return None


def answer(rows, intent, question):
    if not rows or not intent:
        return REFUSAL
    b = rows[-1]
    q = question.lower()
    if re.search(r"\b(first|1st) innings\b", q):
        rows = [r for r in rows if r["innings"] == 1]
    elif re.search(r"\b(second|2nd) innings\b", q):
        rows = [r for r in rows if r["innings"] == 2]
    elif intent in {"sixes", "fours", "boundaries", "extras", "dots", "wickets"} and re.search(r"\b(match|game|overall)\b", q):
        pass
    elif intent != "top" or "this innings" in q or "current innings" in q:
        rows = [r for r in rows if r["innings"] == b["innings"]]
    if not rows:
        return REFUSAL
    b = rows[-1]
    team = TEAMS[b["innings"]-1]
    label = f"{team} · Innings {b['innings']}"
    if rows[0]["innings"] != b["innings"]:
        label = "This game"
    counts = Counter(x["outcome"] for x in rows)
    if intent == "top":
        scope = "This game" if rows[0]["innings"] != b["innings"] else label
        return f"{scope} — {leaders(rows)}"
    if intent == "chase":
        if b["target"] is None:
            return f"Target: {b['runs'] + 1}." if b["ended"] else REFUSAL
        if b["ended"]:
            return f"Target: {b['target']}. The chase ended at {b['runs']}/{b['wickets']}."
        return f"Target: {b['target']}. {team} need {b['target'] - b['runs']} off {LIMIT - b['legalBalls']} legal balls."
    extras = counts["Wd"] + counts["Nb"]
    unit = "extra" if extras == 1 else "extras"
    values = {
        "score": f"{b['runs']}/{b['wickets']} after {b['overs']} overs.",
        "rate": f"Run rate: {b['runRate']:.2f}." if b["legalBalls"] else "No legal deliveries yet.",
        "wickets": f"Wickets lost: {counts['W']}.",
        "sixes": f"Sixes: {counts['6']}.",
        "fours": f"Fours: {counts['4']}.",
        "boundaries": f"{counts['4'] + counts['6']} boundaries ({counts['4']} fours, {counts['6']} sixes).",
        "extras": f"{extras} {unit} (wides: {counts['Wd']}, no-balls: {counts['Nb']}).",
        "dots": f"Dot balls: {counts['0']}.",
        "overs": f"{b['overs']} overs ({b['legalBalls']} legal balls).",
        "last": b.get("commentary", f"{b['bowler']} to {b['batter']} — {b['outcome']}."),
    }
    return f"{label} — {values[intent]}" if intent in values else REFUSAL
