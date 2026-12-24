"""A constrained commentary vocabulary. No shot direction or speed is recorded."""
import re

from cricket import OUTCOMES

PHRASES = {
    "0": ["no run", "a dot ball", "no addition to the score"],
    "1": ["one run", "a single", "one added to the total"],
    "2": ["two runs", "a couple of runs", "two added to the total"],
    "3": ["three runs", "three for the batter", "three added to the total"],
    "4": ["four runs", "a boundary for four", "four for the batter"],
    "6": ["six runs", "a maximum", "six for the batter"],
    "W": ["bowled", "a wicket", "out bowled"],
    "Wd": ["wide, one extra", "one wide, bowl again", "a wide adds one"],
    "Nb": ["no-ball, one extra", "one extra for a no-ball", "no-ball, bowl again"],
}

OPENERS = ["{bowler} to {batter}", "{batter} faces {bowler}", "{bowler} bowls to {batter}"]


def render(ball, bank=None):
    outcome = ball["outcome"]
    choices = bank.get(outcome) if bank else None
    if choices:
        line = choices[ball["seq"] % len(choices)]
    else:
        line = OPENERS[0] + " — " + PHRASES[outcome][ball["seq"] % 3] + "."
    text = line.format(bowler=ball["bowler"], batter=ball["batter"])
    if ball["freeHit"]:
        text = "Free hit. " + text
    return text


def validate(data):
    result = {}
    for code in OUTCOMES:
        lines = data.get(code)
        if not isinstance(lines, list):
            continue
        valid = []
        for line in lines[:6]:
            if not isinstance(line, str) or len(line) > 140:
                continue
            # Only approved, outcome-specific grammar can enter the rendering cache.
            parts = re.split(r"\s*(?:[—–:|]| - )\s*", line.strip().rstrip(".!").lower())
            if len(parts) != 2 or parts[0] not in OPENERS or parts[1] not in PHRASES[code]:
                continue
            safe = parts[0] + " — " + parts[1] + "."
            if safe not in valid:
                valid.append(safe)
        if valid:
            result[code] = valid
    return result
