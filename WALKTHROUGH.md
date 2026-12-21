# Day 1 | Trace one delivery

## Your opening minute

“I separated the cricket rules from storage and transport. The timer and the admin endpoint both call the same write function. It locks the database for writing, reads the last delivery, calculates the next state and commits a snapshot. A fan can ask for every event strictly after their last sequence. Because that number never resets, the same cursor works across innings, games and server restarts.”

## Read the code in this order

1. **cricket.py**. sample picks an outcome using relative weights. advance takes a previous event and a supplied outcome. The same inputs produce the same result, which makes edge cases easy to test. The previous event's ended flag starts a new innings. Only the transition from innings two to one increments game. The second innings target equals the first total plus one.
2. **Scoring**. Before a delivery, integer division by six selects the over and remainder selects the slot. A wide uses a sequence number and adds a run but leaves that slot open. After seven legal balls, overs displays 1.1. At 14 runs the rate is 14 × 6 / 7 = 12, never 14 / 1.1. A no-ball sets nextFreeHit. A wide carries it forward. A bowled event on a free hit becomes a dot. Odd runs swap batters. Completing an over swaps them again. After a wicket the incoming batter index is wickets + 1 because the openers occupied 0 and 1.
3. **store.py**. The context manager commits or rolls back and closes the connection. WAL lets readers continue while a writer appends. BEGIN IMMEDIATE reserves the write lock before reading the previous row. Without that lock two writers could calculate the same sequence. The composite primary key also rejects duplicates. A snapshot costs extra storage but makes the latest score a single indexed lookup.
4. **main.py**. Lifespan initializes storage, appends one delivery, starts a two-second loop and cancels it on shutdown. asyncio.to_thread keeps blocking database work off the event loop. The delay is a target, not a hard deadline under faults. Route dependencies validate the match and admin role. The static mount comes last so it cannot shadow API routes.
5. **auth.py**. Signup takes only name, email and password. The database defaults the role to fan. A random 16-byte salt precedes each scrypt result. Two slots limit concurrent memory use. Login compares derived bytes and uses a dummy value for missing accounts. The random bearer token is returned once. Its digest identifies a session. A join reads today's role from the user table on every protected request. Logout deletes the session. A leaked bearer token still works until revoked or expired.
6. **web/app.js**. The first request finds the latest sequence. Each subsequent poll requests a strict suffix, renders the final snapshot and advances the cursor. Scheduling the next request after completion prevents overlapping polls. textContent inserts names as plain text. The live region announces the score. CSS collapses the layout on narrow screens. The stadium is an original SVG.
7. **tests/test_day1.py**. Each contract test gets a temporary SQLite database. The write race runs eight threads for 50 inserts. This checks ordering and uniqueness, not network latency.

## Rehearse the difficult questions

**What if I disconnect after delivery 41?** Today GET /api/matches/demo/balls?since=41 returns 42 onward. For Day 2, register a bounded live queue before reading the high-water mark H. Replay 42 through H, discard queued duplicates at or below H, then drain later events in order. Reconnect on gaps or overflow. Test a new ball arriving during replay.

**How will you stop invented numbers?** Have the model select a supported question type and validated entity. Compute answers from stored deliveries scoped by game and innings. Render numbers from query results in code. Refuse unsupported requests. For top scorer sum batRuns by batter, exclude extras and return ties. Commentary should run after commit in a separate worker keyed by sequence.

**What fails first at 100,000 fans?** Today's one-second polling would produce about 100,000 requests per second. With sockets, slow clients, network capacity and per-connection queues become critical. Serialize once, bound queues, disconnect slow consumers with replay, distribute broadcasts across hubs and use durable storage to recover gaps. Redis pub/sub alone has no replay. Measure before claiming capacity.

## Three-minute drill

Explain why 0.6 in the feed and 1.0 on the scoreboard can describe the same delivery. Explain why a submitted admin role is ignored. Then show the replay endpoint in /docs and describe the difference between seq, game, innings and over. Finish by naming one limitation you measured and one improvement you still need to test.
