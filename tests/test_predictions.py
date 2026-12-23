import asyncio
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth
import predictions
import store
from main import app

URL = "/api/matches/demo/"
PICK = dict(innings=1, over=2, bucket="0-5")


async def idle(hub):
    await asyncio.Event().wait()


class Predictions(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, KRK_DB=temp + "/db"))
        self.enterContext(patch("main.simulate", idle))
        self.enterContext(patch("store.sample", return_value="0"))
        self.client = self.enterContext(TestClient(app))
        with store.db() as conn:
            for i in range(1, 4):
                conn.execute("INSERT INTO users VALUES(?,?,?,?,?)",
                             (i, f"{i}@example.org", f"Fan {i}", b"unused", "fan"))
                conn.execute("INSERT INTO sessions VALUES(?,?,?)", (auth.digest(str(i)), i, 4102444800))

    def headers(self, user):
        return {"Authorization": f"Bearer {user}"}

    def submit(self, user=1, **kwargs):
        return self.client.post(URL + "predictions", json={**PICK, **kwargs}, headers=self.headers(user))

    def board(self):
        return self.client.get(URL + "leaderboard").json()["leaderboard"]

    def history(self, user=1):
        return self.client.get(URL + "predictions/me", headers=self.headers(user)).json()["predictions"]

    def play(self, *events):
        for event in events:
            last = store.deliver(event)
        return last

    def test_auth_validation(self):
        self.assertEqual(self.client.post(URL + "predictions", json=PICK).status_code, 401)
        self.assertEqual(self.client.get(URL + "predictions/me").status_code, 401)
        self.assertEqual(self.client.post("/api/matches/bad/predictions", json=PICK,
                                         headers=self.headers(1)).status_code, 404)
        for item in [dict(bucket="11"), dict(over=True), dict(innings=3), dict(userId=2), dict(points=10)]:
            self.assertEqual(self.submit(**item).status_code, 422)
        for item in [dict(over=1), dict(over=3), dict(innings=2), dict(game=2)]:
            self.assertEqual(self.submit(**item).status_code, 409)
        self.assertEqual(self.history(), [])

    def test_boundaries(self):
        for runs, expected in [(0,"0-5"), (5,"0-5"), (6,"6-10"), (10,"6-10"), (11,"11+"), (36,"11+")]:
            self.assertEqual(predictions.bucket_for(runs), expected)

    def test_all_buckets_and_ranks(self):
        for over, events, scores in [(2, "410000", [10,3,0]), (3, "600000", [3,10,3]),
                                     (4, "640000", [3,10,3]), (5, "641000", [0,3,10])]:
            for user, bucket in enumerate(predictions.BUCKETS, 1):
                self.assertEqual(self.submit(user, over=over, bucket=bucket).status_code, 200)
            if over == 2:
                self.assertEqual(self.board(), [])
                self.play(*"00000")
            self.play(*events)
            self.assertEqual([self.history(i)[0]["points"] for i in range(1,4)], scores)
        board = self.board()
        self.assertEqual([p["points"] for p in board], [26,16,16])
        self.assertEqual([p["userId"] for p in board], [2,1,3])
        self.assertNotIn("email", board[0])
        store.init()
        self.play("0")
        self.assertEqual(self.board(), board)

    def test_extra_locks_before_first_legal_ball(self):
        self.play(*"00000")
        self.assertEqual(self.submit().status_code, 200)
        b = self.play("Wd")
        self.assertEqual(b["overs"], "1.0")
        self.assertFalse(b["overComplete"])
        self.assertEqual(self.submit(2).status_code, 409)
        self.assertEqual(self.submit(2, over=3).status_code, 200)
        self.play("Nb", *"40000")
        self.assertEqual(self.board(), [])
        self.play("0")
        self.assertEqual(self.history()[0]["actualRuns"], 6)
        self.assertEqual(self.history()[0]["points"], 3)

    def test_no_ball_locks(self):
        self.play(*"00000", "Nb")
        self.assertEqual(self.submit().status_code, 409)

    def test_chase_void_and_next_game(self):
        self.play(*"0" * 23, "0")
        self.assertEqual(self.submit(innings=2, over=1).status_code, 200)
        self.play(*"00000", "0")
        self.assertEqual(self.submit(innings=2, over=2).status_code, 200)
        b = self.play("Wd")
        self.assertTrue(b["ended"])
        self.assertEqual([p["status"] for p in self.history()], ["void","scored"])
        self.assertEqual(self.board()[0]["played"], 1)
        self.assertEqual(self.submit(game=2, over=1).status_code, 200)
        self.play("1")
        self.assertEqual(self.submit(game=2).status_code, 200)
        self.assertEqual(self.submit(2,game=1).status_code, 409)

    def test_racing_duplicates(self):
        start = Barrier(12)
        def submit(i):
            start.wait()
            return self.submit(bucket=predictions.BUCKETS[i % 3]).status_code
        with ThreadPoolExecutor(12) as pool:
            codes = list(pool.map(submit, range(12)))
        self.assertEqual(sorted(codes), [200] + [409] * 11)
        self.assertEqual(len(self.history()), 1)
        self.assertEqual(self.history(2), [])

    def test_delivery_race(self):
        self.play(*"00000")
        start = Barrier(2)
        def delivery():
            start.wait()
            return store.deliver("Wd")
        with ThreadPoolExecutor(2) as pool:
            future = pool.submit(delivery)
            start.wait()
            response = self.submit()
            ball = future.result()
        if response.status_code == 200:
            self.assertLess(response.json()["afterSeq"], ball["seq"])
        else:
            self.assertEqual(response.status_code, 409)
            self.assertEqual(self.history(), [])
        self.assertEqual(self.submit(2).status_code, 409)

    def test_existing_day2_database(self):
        self.play(*"14")
        with store.db() as conn:
            previous = store.latest(conn)
            for field in ("overRuns", "nextPrediction", "overComplete"):
                del previous[field]
            conn.execute("UPDATE balls SET payload=? WHERE seq=3", (json.dumps(previous),))
            conn.execute("DROP TABLE predictions")
        store.init()
        self.assertEqual(self.play("Wd")["overRuns"], 6)
        self.assertEqual(self.submit().status_code, 200)

    def test_replay_shows_committed_score(self):
        self.submit()
        with self.client.websocket_connect("/ws?matchId=demo&since=1") as ws:
            for _ in range(11):
                self.client.portal.call(app.state.hub.deliver)
                ball = ws.receive_json()
            self.assertTrue(ball["overComplete"])
            self.assertEqual(self.board()[0]["points"], 10)
