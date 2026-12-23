"""Rules and storage for free, non-redeemable fan points."""
from cricket import LIMIT

BUCKETS = ("0-5", "6-10", "11+")

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions(
    id INTEGER PRIMARY KEY,
    match_id TEXT NOT NULL,
    game INTEGER NOT NULL,
    innings INTEGER NOT NULL CHECK(innings IN (1,2)),
    over_no INTEGER NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id),
    bucket TEXT NOT NULL CHECK(bucket IN ('0-5','6-10','11+')),
    after_seq INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','scored','void')),
    actual_runs INTEGER,
    points INTEGER CHECK(points IN (0,3,10)),
    UNIQUE(match_id, game, innings, over_no, user_id)
);
CREATE INDEX IF NOT EXISTS picks_by_user ON predictions(match_id,user_id,id);
CREATE INDEX IF NOT EXISTS picks_by_status ON predictions(match_id,status,user_id);
"""


def window(ball):
    game, innings, over = ball["game"], ball["innings"], ball["over"]
    if ball["ended"] or over == LIMIT // 6:
        return dict(game=game + int(innings == 2), innings=3 - innings, over=1)
    return dict(game=game, innings=innings, over=over + 1)


def bucket_for(runs):
    return BUCKETS[0 if runs <= 5 else 1 if runs <= 10 else 2]


def record(conn, ball, user_id, pick):
    target = window(ball)
    if (pick.innings != target["innings"] or pick.over != target["over"]
            or pick.game is not None and pick.game != target["game"]):
        raise ValueError("That over is closed or unavailable. Check the next over.")
    result = conn.execute("""
        INSERT INTO predictions(match_id,game,innings,over_no,user_id,bucket,after_seq)
        VALUES ('demo',?,?,?,?,?,?) ON CONFLICT DO NOTHING
    """, (target["game"], pick.innings, pick.over, user_id, pick.bucket, ball["seq"]))
    if not result.rowcount:
        raise ValueError("You already predicted this over.")
    return dict(**target, bucket=pick.bucket, status="pending", afterSeq=ball["seq"])


def apply_ball(conn, previous, ball):
    """Update the score and close predictions inside the delivery transaction."""
    ball["nextPrediction"] = window(ball)
    same = previous and all(previous[k] == ball[k] for k in ("game", "innings", "over"))
    prior_runs = 0
    if same:
        prior_runs = previous.get("overRuns")
        if prior_runs is None:
            # First deployment over an existing Day 2 innings.
            prior_runs = historical_runs(conn, previous)
    ball["overRuns"] = prior_runs + ball["batRuns"] + ball["extras"]
    ball["overComplete"] = ball["ended"] or ball["legalBalls"] == ball["over"] * 6
    if not ball["overComplete"]:
        return
    key = (ball["game"], ball["innings"], ball["over"])
    actual = bucket_for(ball["overRuns"])
    conn.execute("""
        UPDATE predictions SET actual_runs=?, status='scored', points=CASE
          WHEN bucket=? THEN 10
          WHEN bucket='6-10' OR ?='6-10' THEN 3
          ELSE 0 END
        WHERE match_id='demo' AND game=? AND innings=? AND over_no=? AND status='pending'
    """, (ball["overRuns"], actual, actual, *key))
    if ball["ended"]:
        conn.execute("""
            UPDATE predictions SET status='void'
            WHERE match_id='demo' AND game=? AND innings=? AND over_no>? AND status='pending'
        """, key)


def historical_runs(conn, latest):
    import json
    runs = 0
    for row in conn.execute("SELECT payload FROM balls WHERE match_id='demo' ORDER BY seq DESC"):
        event = json.loads(row[0])
        if any(event[k] != latest[k] for k in ("game", "innings", "over")):
            break
        runs += event["batRuns"] + event["extras"]
    return runs


def standings(conn):
    rows = conn.execute("""
        SELECT u.id AS userId, u.name, SUM(p.points) AS points,
               SUM(p.points=10) AS exact, COUNT(*) AS played
        FROM predictions p JOIN users u ON u.id=p.user_id
        WHERE p.match_id='demo' AND p.status='scored'
        GROUP BY u.id ORDER BY points DESC, exact DESC, u.id
    """)
    return [dict(row, rank=i) for i, row in enumerate(rows, 1)]


def recent(conn, user_id):
    return [dict(row) for row in conn.execute("""
        SELECT game,innings,over_no AS over,bucket,status,actual_runs AS actualRuns,points
        FROM predictions WHERE match_id='demo' AND user_id=? ORDER BY id DESC LIMIT 8
    """, (user_id,))]
