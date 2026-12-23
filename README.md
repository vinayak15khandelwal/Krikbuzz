# Krikbuzz Live | Day 3 of 5

A mobile match centre for a simulated five-over game. Public visitors can follow the game without registering. The browser loads a recent snapshot over HTTP and follows /ws?matchId=demo&since=N for ordered replay and live scoring.

## Start locally

Extract the archive. In this folder, run `py -3.12 run.py` on Windows or `python3.12 run.py` on Linux/macOS. The launcher creates a virtual environment, installs packages, runs isolated tests, starts one server and opens http://127.0.0.1:8000. Internet is needed to install packages. Stop with Ctrl+C. Use `py -3.12 run.py --test` to run tests only.

For a faster restart on Windows use `.venv\Scripts\python.exe -m uvicorn main:app`. Interactive API documentation is at /docs. To make your own registered user an admin, run `py -3.12 promote.py your-email@example.com` in this directory. Only the database operator should run that command. There is no default password.

## Five working days, IST

| Date | Focus | Exit check |
| --- | --- | --- |
| Dec 21 | M1, M2, basic M7. Auth, simulator, persisted events and responsive UI | Test role injection, scoring, concurrent writes and restart. |
| Dec 23 | M3. Native WebSockets, reconnect and first deployment | Run 50 subscribers against the live host, compare ordered sequences with REST, disconnect during replay and record worst delivery latency. |
| Dec 24 | M4. Free fan predictions and leaderboard | Unique fan/game/innings/over, lock on first delivery including extras, race submissions against starts, award 10/3/0 once. |
| Dec 25 | M5, M6. Chat, moderation, commentary and Ask | Test 5 messages per rolling 10 seconds, 422 blocks, model timeout, fabricated stats and unavailable answers. |
| Dec 26 | M7, engineering, bonuses and walkthrough | Retest public contracts and load. Prioritize offline scorecard, then voice input, wicket push, innings highlights and two-instance Redis if verified. |

The supplied window ends Dec 27 at 11:59 PM IST. Reserve Dec 27 for regressions and submission. Confirm the portal's countdown given the conflicting five-day label. Only working live features count.

## Data and operation

Use one Uvicorn worker and one replica. Each process starts its own timer. Keep data/live.sqlite on a persistent local volume, or set KRK_DB to an absolute database filename. Never commit the database or API credentials. Use HTTPS/WSS for deployment. Before scaling out, move to shared Postgres and separate the simulator into one elected writer. Today's per-IP auth throttle is process-local. Configure trusted proxy addresses before relying on client IPs behind a host.

The simulator generates dots, 1–4, sixes, bowled wickets, one-run wides and one-run no-balls. It excludes byes, run-outs and bat runs on no-balls. The browser shows the latest ten deliveries of this innings and keeps a 120-event window. The full history remains in storage. Auth tokens are held in memory, so a reload signs the UI out. Server sessions expire after 24 hours or explicit logout.

See WALKTHROUGH.md for the code tour. The source archive includes a Git bundle of the local commits. To recover the history in a separate directory, run `git clone history.bundle ../krikbuzz-git` from this folder. No remote is configured.

Optional browser smoke test from the repository root, using a Python environment with the app dependencies installed.

```sh
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

This runs a temporary server and disposable database. It checks 1280, 390 and 320 pixel widths, JavaScript errors, signup and logout.

## Day 2 verification

Run `.venv\Scripts\python.exe verify.py` from PowerShell. This starts an isolated server with a temporary database. To measure your own deployment instead, append its HTTPS base URL. Allow roughly 20–40 seconds plus startup. The test fails on missing, duplicate or out-of-order sequence numbers and excessive latency.

With all 50 clients connected, the test records the next six balls per client. It estimates clock offset using the lowest round trip of five /api/time requests. Latency starts at the event createdAt timestamp just before SQLite insertion. The threshold includes half that round trip plus 1 ms for timestamp precision. Clock drift and network asymmetry can affect public measurements. The test disconnects one reader, waits for two deliveries, compares replay with REST and checks the next live sequence. This is a short sample, not a sustained load guarantee.

## Public deployment checklist

1. Push main to GitHub. The Match centre checks workflow runs on push and pull requests.
2. Connect the Krikbuzz repository's main branch to one Railway service. The Dockerfile reads PORT and railway.toml sets the health check. Mount a persistent volume at /data before relying on stored events. Confirm storage cost and available credits. Keep one replica and disable sleeping while the demo must run.
3. Generate a public HTTPS domain. Check /api/health and the scoreboard. In GitHub Actions, run Match centre checks manually with that HTTPS base URL as live_url. Save the measurements from Verify deployed match.
4. Confirm the last sequence still exists after a restart. A fresh volume starts at 1. A persistent volume should advance from the previous head. No API secrets are required for Day 2.

## Day 3 | Predictions

Sign in, pick one runs range for the displayed over and watch the leaderboard change at the end of that over. Points have no monetary value. Guests can read scores and standings. Each signed-in user sees up to eight of their own entries. Existing SQLite databases upgrade at startup. No new environment variables or dependencies are needed.

| Method | Route | Result |
| --- | --- | --- |
| POST | /api/matches/demo/predictions | Bearer token required. Returns the saved pick and the sequence it followed. |
| GET | /api/matches/demo/predictions/me | Bearer token required. Returns the caller's recent predictions only. |
| GET | /api/matches/demo/leaderboard | Public leaderboard array inside a leaderboard property. Includes rank, userId, name, points, exact and played. |

Read the latest ball's nextPrediction to discover the current window. For example, during the first over the body can be `{"innings":1,"over":2,"bucket":"6-10"}`. The UI also sends the optional game number to prevent an old tab from submitting to a later demo. Overs are one-based and the only valid buckets are 0-5, 6-10 and 11+. Missing credentials return 401. Wrong windows and duplicates return 409. Invalid values and unexpected fields return 422.

The first delivery locks its over even on an extra. During over five the next available window is over one of the next innings or game. The scorer includes extras and settles a shortened last over on its actual total. An over that never begins is void. Totals accumulate over demo games. Ties sort by more exact results, then lower user ID. Pending and void entries contribute nothing.

Run `python -m unittest discover -s tests -v` and `python verify.py` in the virtual environment. With Playwright and Chromium installed, run `python tests/score_browser.py` to verify scoring from two browser sessions. It uses an isolated database and a predictable stream of singles. The production simulator remains random.
