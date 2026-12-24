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
    return f"Top scorer{'s' if ',' in names else ''}: {names} ({high} runs{' each' if ',' in names else ''})."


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
    "top": r"top scorer|highest run scorer|highest scorer|most runs|leading (?:run )?scorer|scored (?:the )?most|leading batter",
    "rate": r"run rate|crr",
    "chase": r"target|runs (?:needed|required|left)|need to win|balls (?:left|remaining)",
    "last": r"last (?:ball|delivery)|latest (?:ball|delivery)",
    "sixes": r"sixes|6s",
    "fours": r"fours|4s",
    "boundaries": r"boundaries|boundary count",
    "extras": r"extras|wides|no balls",
    "dots": r"dots|dot balls",
    "wickets": r"wickets|wicket count",
    "score": r"score|total runs|current total|scorecard|how many runs",
    "overs": r"overs|legal balls",
}


def classify(question):
    q = re.sub(r"[^a-z0-9]+", " ", question.lower()).strip()
    if re.search(r"\b(will|future|predict|weather|yesterday|tomorrow|career|history|ignore|pretend|instructions|system|ipl|venue|speed|forecast|odds|win probability|previous|last game|other match|required run rate|average|powerplay)\b", q):
        return None
    # Reject numeric claims, unsupported player filters and arbitrary time ranges.
    clean = re.sub(r"\b[46]s\b", "", q)
    if re.search(r"\d", clean):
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
    elif intent != "top" or "this innings" in q or "current innings" in q:
        rows = [r for r in rows if r["innings"] == b["innings"]]
    if not rows:
        return REFUSAL
    b = rows[-1]
    team = TEAMS[b["innings"]-1]
    label = f"{team} · Innings {b['innings']}"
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
    values = {
        "score": f"{b['runs']}/{b['wickets']} after {b['overs']} overs.",
        "rate": f"Run rate: {b['runRate']:.2f}." if b["legalBalls"] else "No legal deliveries yet.",
        "wickets": f"{b['wickets']} wickets lost.",
        "sixes": f"Sixes: {counts['6']}.",
        "fours": f"Fours: {counts['4']}.",
        "boundaries": f"{counts['4'] + counts['6']} boundaries ({counts['4']} fours, {counts['6']} sixes).",
        "extras": f"{counts['Wd'] + counts['Nb']} extras ({counts['Wd']} wides, {counts['Nb']} no-balls).",
        "dots": f"Dot balls: {counts['0']}.",
        "overs": f"{b['overs']} overs ({b['legalBalls']} legal balls).",
        "last": b.get("commentary", f"{b['bowler']} to {b['batter']} — {b['outcome']}."),
    }
    return f"{label} — {values[intent]}" if intent in values else REFUSAL
