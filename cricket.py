"""Pure delivery transitions for a five-over exhibition game."""
from random import choices

TEAMS = ["Mumbai Waves", "Delhi Comets"]
SQUADS = [
    "A.Sen V.Shah M.Rao K.Desai R.Jain Y.Patel S.Kumar N.Roy P.Das H.Naik D.Pal".split(),
    "I.Khan R.Mehra T.Dev N.Singh A.Verma J.Kaul U.Sharma S.Lal P.Gill D.Rana B.Jha".split(),
]
LIMIT = 30
OUTCOMES = ("0", "1", "2", "3", "4", "6", "W", "Wd", "Nb")


def sample():
    return choices(OUTCOMES, weights=[26, 32, 12, 1, 14, 6, 5, 3, 1])[0]


def advance(prev, outcome):
    if outcome not in OUTCOMES:
        raise ValueError("Unknown delivery")
    start = not prev or prev["ended"]
    game = 1 if not prev else prev["game"] + int(start and prev["innings"] == 2)
    innings = (1 if not prev else 3 - prev["innings"]) if start else prev["innings"]
    target = (prev["runs"] + 1 if innings == 2 else None) if start else prev["target"]
    free_hit = not start and prev.get("nextFreeHit", False)
    # The only dismissal in this simulator is bowled.
    if free_hit and outcome == "W":
        outcome = "0"
    before = 0 if start else prev["legalBalls"]
    striker, partner = (0, 1) if start else prev["nextPair"]
    bat = int(outcome) if outcome.isdigit() else 0
    extra = int(outcome in ("Wd", "Nb"))
    legal = before + 1 - extra
    runs = (0 if start else prev["runs"]) + bat + extra
    wickets = (0 if start else prev["wickets"]) + int(outcome == "W")
    pair = [wickets + 1 if outcome == "W" else striker, partner]
    if bat % 2:
        pair.reverse()
    if not extra and legal % 6 == 0:
        pair.reverse()
    ended = wickets == 10 or legal == LIMIT or (target is not None and runs >= target)
    return dict(
        type="ball", seq=1 if not prev else prev["seq"] + 1, game=game,
        freeHit=free_hit, nextFreeHit=outcome == "Nb" or (free_hit and outcome == "Wd"),
        innings=innings, target=target, over=before // 6 + 1, ball=before % 6 + 1,
        outcome=outcome, batRuns=bat, extras=extra, wicket=outcome == "W",
        batter=SQUADS[innings - 1][striker], partner=SQUADS[innings - 1][partner],
        bowler=SQUADS[2 - innings][10 - before // 6], nextPair=None if ended else pair,
        legalBalls=legal, overs=f"{legal // 6}.{legal % 6}",
        runs=runs, wickets=wickets, runRate=round(6 * runs / legal, 2) if legal else 0,
        ended=ended,
    )
