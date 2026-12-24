"""A constrained commentary vocabulary. No shot direction or speed is recorded."""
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
    variants = choices or [(0, 0), (0, 1), (1, 2)]
    intro, call = variants[ball["seq"] % len(variants)]
    text = OPENERS[intro].format(**ball) + " — " + PHRASES[outcome][call] + "."
    if ball["freeHit"]:
        text = "Free hit. " + text
    return text


def validate(data):
    result = {}
    for code in OUTCOMES:
        pairs = data.get(code)
        if not isinstance(pairs, list):
            continue
        valid = []
        for pair in pairs[:6]:
            if (isinstance(pair, list) and len(pair) == 2 and
                    all(type(x) is int and 0 <= x <= 2 for x in pair) and tuple(pair) not in valid):
                valid.append(tuple(pair))
        if valid:
            result[code] = valid
    return result
