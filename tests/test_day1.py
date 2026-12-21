import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import store
from cricket import advance
from main import app


def play(*events):
    last = None
    for event in events:
        last = advance(last, event)
    return last


class CricketTests(unittest.TestCase):
    def test_extras(self):
        b = play("Wd", "Nb")
        self.assertEqual((b["runs"], b["overs"], b["runRate"]), (2, "0.0", 0))
        b = advance(b, "4")
        self.assertEqual((b["runRate"], b["overs"]), (36, "0.1"))

    def test_free_hit(self):
        b = play("Nb", "Wd", "W")
        self.assertTrue(b["freeHit"])
        self.assertEqual(b["wickets"], 0)
        self.assertEqual(advance(b, "W")["wickets"], 1)

    def test_over(self):
        b = play(*"00000", "Wd", "1")
        self.assertEqual((b["overs"], b["over"], b["nextPair"]), ("1.0", 1, [0, 1]))
        b = advance(b, "2")
        self.assertEqual((b["over"], b["ball"], b["runRate"]), (2, 1, 3.43))

    def test_all_out(self):
        b = play(*"W" * 10)
        self.assertTrue(b["ended"])
        self.assertIsNone(b["nextPair"])
        self.assertEqual(advance(b, "0")["innings"], 2)

    def test_chase_on_extra_and_loop(self):
        b = play(*"0" * 30, "Wd")
        self.assertEqual((b["target"], b["legalBalls"], b["ended"]), (1, 0, True))
        b = advance(b, "6")
        self.assertEqual((b["game"], b["seq"], b["innings"], b["target"]), (2, 32, 1, None))

    def test_tie(self):
        b = play(*"0" * 60)
        self.assertTrue(b["ended"])
        self.assertEqual(b["runs"], b["target"] - 1)


class Contracts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.dict(os.environ, KRK_DB=folder.name + "/test.sqlite"))
        self.client = self.enterContext(TestClient(app))

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/api/matches").json()[0]["id"], "demo")

    def test_validation(self):
        self.assertEqual(self.client.get("/api/matches/x/balls").status_code, 404)
        self.assertEqual(self.client.get("/api/matches/demo/balls?since=-1").status_code, 422)
        response = self.client.post("/api/auth/signup", json={"password": "secret"})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("secret", response.text)

    def test_order_and_restart(self):
        with ThreadPoolExecutor(8) as workers:
            events = list(workers.map(store.deliver, ["1"] * 50))
        self.assertEqual(len({b["seq"] for b in events}), 50)
        store.init()
        replay = self.client.get("/api/matches/demo/balls?since=3").json()["balls"]
        self.assertGreaterEqual(len(replay), 48)
        self.assertEqual([b["seq"] for b in replay], list(range(4, 4 + len(replay))))

    def test_roles(self):
        post = self.client.post
        route = "/api/matches/demo/simulate"
        self.assertEqual(post(route).status_code, 401)
        data = dict(name="First", email="Fan@example.org", password="testing only", role="admin")
        signup = post("/api/auth/signup", json=data).json()
        self.assertEqual(signup["user"]["role"], "fan")
        self.assertNotIn("password", signup["user"])
        data["email"] = data["email"].lower()
        self.assertEqual(post("/api/auth/signup", json=data).status_code, 409)
        self.assertEqual(post("/api/auth/login", json={**data,"password":"incorrect"}).status_code, 401)
        token = post("/api/auth/login", json=data).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        self.assertEqual(post(route, headers=headers).status_code, 403)
        with store.db() as conn:
            conn.execute("UPDATE users SET role='admin'")
        self.assertEqual(post(route, headers=headers).json()["type"], "ball")
        post("/api/auth/logout", headers=headers)
        self.assertEqual(post(route, headers=headers).status_code, 401)
