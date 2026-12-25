# Day 1 | Trace one delivery

## Your opening minute

“I separated the cricket rules from storage and transport. The timer and the admin endpoint both call the same write function. It locks the database for writing, reads the last delivery, calculates the next state and commits a snapshot. A fan can ask for every event strictly after their last sequence. Because that number never resets, the same cursor works across innings, games and server restarts.”

## Read the code in this order

1. **cricket.py**. sample picks an outcome using relative weights. advance takes a previous event and a supplied outcome. The same inputs produce the same result, which makes edge cases easy to test. The previous event's ended flag starts a new innings. Only the transition from innings two to one increments game. The second innings target equals the first total plus one.
2. **Scoring**. Before a delivery, integer division by six selects the over and remainder selects the slot. A wide uses a sequence number and adds a run but leaves that slot open. After seven legal balls, overs displays 1.1. At 14 runs the rate is 14 × 6 / 7 = 12, never 14 / 1.1. A no-ball sets nextFreeHit. A wide carries it forward. A bowled event on a free hit becomes a dot. Odd runs swap batters. Completing an over swaps them again. After a wicket the incoming batter index is wickets + 1 because the openers occupied 0 and 1.
3. **store.py**. The context manager commits or rolls back and closes the connection. WAL lets readers continue while a writer appends. BEGIN IMMEDIATE reserves the write lock before reading the previous row. Without that lock two writers could calculate the same sequence. The composite primary key also rejects duplicates. A snapshot costs extra storage but makes the latest score a single indexed lookup.
4. **main.py**. Lifespan initializes storage, appends one delivery, starts a two-second loop and cancels it on shutdown. asyncio.to_thread keeps blocking database work off the event loop. The delay is a target, not a hard deadline under faults. Route dependencies validate the match and admin role. The static mount comes last so it cannot shadow API routes.
5. **auth.py**. Signup takes only name, email and password. The database defaults the role to fan. A random 16-byte salt precedes each scrypt result. Two slots limit concurrent memory use. Login compares derived bytes and uses a dummy value for missing accounts. The random bearer token is returned once. Its digest identifies a session. A join reads today's role from the user table on every protected request. Logout deletes the session. A leaked bearer token still works until revoked or expired.
6. **web/app.js**. The first request finds the latest sequence. The browser requests a recent suffix once, then subscribes at its last applied sequence. See Day 2 below. textContent inserts names as plain text. The live region announces the score. CSS collapses the layout on narrow screens. The stadium is an original SVG.
7. **tests/test_day1.py**. Each contract test gets a temporary SQLite database. The write race runs eight threads for 50 inserts. This checks ordering and uniqueness, not network latency.

## Rehearse the difficult questions

**What if I disconnect after delivery 41?** Today GET /api/matches/demo/balls?since=41 returns 42 onward. The socket uses the same exclusive cursor. Each send advances only that reader. See the worked example below.

**How will you stop invented numbers?** Have the model select a supported question type and validated entity. Compute answers from stored deliveries scoped by game and innings. Render numbers from query results in code. Refuse unsupported requests. For top scorer sum batRuns by batter, exclude extras and return ties. Commentary should run after commit in a separate worker keyed by sequence.

**What fails first at 100,000 fans?** The old one-second polling would produce about 100,000 requests per second. With sockets, slow clients, network capacity and per-connection queues become critical. Serialize once, bound queues, disconnect slow consumers with replay, distribute broadcasts across hubs and use durable storage to recover gaps. Redis pub/sub alone has no replay. Measure before claiming capacity.

## Three-minute drill

Explain why 0.6 in the feed and 1.0 on the scoreboard can describe the same delivery. Explain why a submitted admin role is ignored. Then show the replay endpoint in /docs and describe the difference between seq, game, innings and over. Finish by naming one limitation you measured and one improvement you still need to test.

# Day 2 | Explain the live path

**Thirty-second answer.** “If my phone loses signal after 41, it reconnects with since=41. The server sends 42 onward. Every client reads through the same ordered log with its own position. The last 256 balls are cached. Older balls come from SQLite. When a reader catches up, it waits for a notification. One slow phone never holds up the publisher.”

## Trace these lines during the interview

1. In main.py the startup delivery initializes one Hub. Both the timer and admin route call Hub.deliver. The async lock covers commit and publication together. SQLite alone orders commits, but two background calls could otherwise return in reverse order.
2. In realtime.py publish stores the JSON once, replaces the event and wakes existing readers. The event carries no ball data. The data stays in the log, so multiple wakeups can safely collapse into one.
3. In batch, a reader checks head before waiting. There is no await between checking and starting the wait on the same event loop. On wake it checks again. If head is 44, a reader at 41 gets 42, 43 and 44. If 45 arrives while 43 is being sent, the next batch starts at 45. There is no separate live queue to merge.
4. An older reader asks page_after for at most 128 rows with cursor < seq <= head. If the cache advances during that read, the next iteration checks its position again. The browser only applies the next contiguous event. It ignores old duplicates, closes on a gap and reconnects using its last applied number. A full page reload starts a fresh snapshot.
5. The receiver watches for disconnects. A blocked send has a five-second deadline. Either path cleans up both tasks. The browser retries with increasing delays and random jitter. The 8.5-second watchdog handles a silent socket while the simulator should be producing balls every two seconds.
6. In verify.py point out the 50 real connections, shared baseline, 300 measurements and comparison with HTTP. Unit tests additionally cover a persistent restart, a cache miss and simultaneous wakeups. Browser tests toggle network access and verify the new subscription cursor.

**Limit to acknowledge.** This design has one publisher and one in-process cache. At 100,000 fans, per-connection memory, TLS, bandwidth and concurrent sends need measurement. Multiple workers today would each start their own timer. Separate the writer first, then use shared durable storage and Redis notifications. Keep cursor-based replay for missed notifications. AI commentary should run independently after commit.

# Day 3 | Defend the prediction engine

**Opening answer.** “A prediction is tied to a fan, a match, a game, an innings and an over. The backend checks eligibility while it holds the same SQLite write lock used by the simulator. It scores the over in the transaction that writes the closing ball. The socket only publishes after the transaction commits, so both the fan and a spectator can immediately read the updated standings.”

## Trace a pick

1. In predictions.py, window returns the next available over. A wide can occupy slot 1 without advancing legalBalls. The delivery's over field already changed, so a fan cannot wait to see that wide and then pick the same over.
2. In main.py, Pick restricts bucket, innings and over and rejects extra fields. auth.current supplies the user ID. The caller cannot choose another fan or submit points. The optional game number protects against stale clients after a loop.
3. predict calls BEGIN IMMEDIATE before reading the latest event. Two writers cannot both validate against stale state. If the pick commits first it counts. If the first delivery commits first the pick gets HTTP 409. The UNIQUE constraint prevents duplicate clicks across tabs even if the UI is bypassed.
4. In store.py, deliver computes the event and calls apply_ball. A new over resets the accumulated total. Otherwise add batRuns and extras to the previous overRuns. Day 2 events lack that field, so historical_runs reconstructs the current over from stored events on the first upgrade delivery.
5. At six legal balls or innings end, bucket_for maps 0–5, 6–10 and 11 or more. An exact pick earns 10. If the buckets differ and either is the middle one, they are adjacent and earn 3. Only opposite end buckets earn 0. A conditional update touches pending rows once. A failed write rolls the entire transaction back.
6. In web/app.js, the closing ball triggers updateFans. A short delay combines replay bursts. A revision number discards outdated HTTP responses. Reconnecting also refreshes the board and personal history. The public socket carries the over result, while private picks require bearer authentication.
7. tests/test_predictions.py races 12 submissions, checks a delivery racing a fan, covers the 5/6 and 10/11 boundaries, and verifies migration. tests/score_browser.py checks a signed-in fan and an anonymous spectator independently.

## Common follow-ups

**Show me the maths.** A wide, a no-ball, a four and five dots produce six runs from six legal balls. The middle choice earns 10 and both neighbours earn 3. The first wide locked the over.

**Why include game when the contract does not require it?** The match ID stays demo forever. Without game, an old entry would block the same fan when the next simulated game reaches that over. Three-field clients still work because the server supplies the current game.

**What happens after a crash?** The closing delivery and points both persist or both roll back. On restart the simulator reads the last committed event. Standings aggregate scored rows, so there is no separate counter to double-increment.

**What becomes expensive at scale?** Every fan requesting a fresh aggregate at the same time creates a burst. At larger scale, maintain one materialized leaderboard per match, broadcast a shared version or top ranks and fetch personal results separately. Measure write contention before moving to a shared database.

# Day 4 | Explain how AI stays grounded

**Opening answer.** “I let the model interpret questions and compose constrained commentary. The database is the authority for every number. The WebSocket publisher never waits for an AI network request. If the provider is unavailable, the scoreboard continues, and the API labels the fallback.”

## Follow a ball

1. In main.py, lifespan starts the Studio alongside the simulator. Its warm task calls provider.Model.bank. The provider writes short English lines using two name slots and an outcome-specific vocabulary.
2. In commentary.validate, the server checks both parts against the allowed vocabulary for the outcome. A claim like a 110-metre six cannot enter the cache. In store.deliver, commentary.render inserts the actual batter and bowler before the transaction commits. The stored line is replayed unchanged. Uncached outcomes use the local call. This trades some variety for a predictable delivery path.
3. When an innings ends, Studio.after schedules a task after publication. snapshot walks backwards from that exact sequence until the innings changes. The next game cannot leak into the recap. The model selects three distinct indexes, including the final score. Invalid selections fall back to score, leading batter and highest over. The app stores the recap before notifying fans.

## Follow a question

For “Who is the top scorer?” the API takes a snapshot of the current game before calling the model. The question must fall within the supported vocabulary. Local rules handle direct questions and the model can classify paraphrases. A conflicting model label cannot override an explicit known statistic. A typed intent selects a Python calculation. No generated SQL runs and no raw model prose becomes a statistic.

Suppose A.Sen makes one, then a wide goes past V.Shah and V.Shah makes one. The team has three. The batters have one each. leaders sums batRuns, excludes the extra and returns both names on a tie. A leading scorer query defaults to the current game. Standard score and rate questions default to the current innings. The UI shows the snapshot sequence because another ball could arrive while the question is processing.

**Limitations to explain honestly.** The English vocabulary is intentionally bounded. Some legitimate paraphrases will be refused. An ambiguous request can still be misclassified even though all returned numbers come from stored data. The plugin key is required for model-backed work. The model generates reusable lines in batches, so repeated outcome types can share wording. Rule-based filtering alone cannot catch every abusive phrase.

## Follow a chat message

1. Bearer authentication supplies the account. The server checks nonempty text and maximum length. Normalization catches common obfuscation. A hard block returns 422 and nothing is stored.
2. A preliminary rate check avoids paying for an already-full window. The model evaluates untrusted message text outside the database transaction. If approval is unavailable, arbitrary text is held back.
3. Under BEGIN IMMEDIATE, count rows where created is strictly greater than now minus ten seconds. Five rows means HTTP 429. Otherwise insert the sixth candidate only if a slot has expired. The second check prevents simultaneous approvals from defeating the first check.
4. The event is published after commit. The browser receives one copy via HTTP and another through the socket and keeps one row per ID. It uses textContent for names and chat. The per-socket lock serializes outgoing frames. Disconnect cleanup removes the notification queue.

## Rehearsal

Explain why a blocked message cannot appear in history. Explain why ball 42 remains the same after reconnect. Explain why the model cannot invent a player's run total. Then show tests/test_engagement.py for the blocked-provider test, the concurrent limit test and malformed model responses. Finally demonstrate the two-browser test in tests/score_browser.py.

# Day 5 | Twenty-minute walkthrough

| Minutes | Demonstration | Code to open |
| --- | --- | --- |
| 0–2 | Show the live score. Compare an extra and a legal ball. | cricket.advance, store.deliver |
| 2–5 | Trace signup, bearer lookup and admin checks. Explain the transaction boundary. | auth.py, main.py |
| 5–9 | Disconnect, wait for two balls and reconnect. Show the cursor, overlapping replay and the test output. | web/app.js, realtime.Hub.batch, verify.py |
| 9–12 | Explain why two simultaneous submissions cannot both win the same slot. Show the scoreboard after settlement. | predictions.py, tests/test_predictions.py |
| 12–15 | Ask about the top scorer and then weather. Show the answer sequence, moderation checks and model status. | facts.py, engagement.py, provider.py |
| 15–18 | Compare the two innings, reload offline and show the saved timestamp. Walk through voice and alert permissions. | web/app.js, web/sw.js, web/extras.js, alerts.py |
| 18–20 | Explain Redis failure recovery and the next scaling limits. | relay.py, tests/redis_check.py |

## Follow one delivery to the screen

1. Hub.publish puts the serialized committed ball in a 256-entry window. It signals waiting readers and optionally queues a copy for the Redis publisher. A slow Redis connection cannot delay the primary's local socket wake-up.
2. In app.js, consume ignores duplicates and rejects a gap. drawSheet groups deliveries by game and selected innings. Strike rate is runs × 100 divided by balls faced. Economy is conceded runs × 6 divided by legal balls. A bowled wicket ends the batter's row. The over chart adds batter runs and extras. An empty denominator displays a dash.
3. The browser saves public data separately from the service worker's shell cache. A tab reconnects from its own sequence. A fresh page loads the newest suffix and uses the saved score while waiting. If a game ever exceeds the 120-event window, the browser's earliest player figures could be incomplete. The full event log is still on the server.
4. The voice handler puts a transcript into the existing question form. The answer therefore has the same data source and refusal rules. The microphone test supplies a synthetic transcript. It cannot verify the physical microphone.
5. Studio.after starts an alert batch when a wicket falls. The push library encrypts the notification for each subscription and signs the request. The worker displays it and focuses the match on click. The test replaces HTTP transport after encryption and simulates an expired endpoint.

## What fails first at 100,000 fans?

At one event per two seconds and about 1 KB per message, ball traffic alone averages roughly 50 MB/s before framing and TLS. The burst at each delivery matters more than that average. I would measure event-loop delay, open descriptors, per-client send queues, CPU, outbound bytes and the rate of leaderboard reads before naming one bottleneck. Reconnect storms add database work.

I would move the event log to shared PostgreSQL, keep one elected writer, publish committed events through a transactional outbox, and distribute sockets among stateless readers. A reader repairs gaps by sequence. I would cache a leaderboard snapshot per settlement, share rate limits, and move notification batches to workers. I would then repeat load tests from several regions and report the slowest fan, gaps, duplicates and replay recovery. The local two-process test demonstrates the handoff on one host. It does not establish capacity at 100,000 connections.
