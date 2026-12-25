import asyncio
import os
import tempfile
import unittest
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

import alerts
from main import app

ROOT = "/api/matches/demo/push"


class Alerts(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, KRK_DB=temp + "/push.sqlite"))
        self.client = self.enterContext(TestClient(app))
        self.public = self.client.get(ROOT + "/key").json()["publicKey"]
        self.device = dict(endpoint="https://fcm.googleapis.com/fcm/send/test",
                           keys=dict(p256dh=self.public, auth=alerts.encode(os.urandom(16))))

    def test_registration(self):
        for endpoint in ["https://localhost/test", "https://fcm.googleapis.com@localhost/test",
                         "http://fcm.googleapis.com/test", "https://fcm.googleapis.com.evil/test"]:
            self.assertEqual(self.client.post(ROOT, json=dict(self.device, endpoint=endpoint)).status_code, 422)
        with alerts.store.db() as conn:
            alerts.init(conn)
        self.assertEqual(alerts.key()["publicKey"], self.public)
        for _ in range(2):
            self.assertEqual(self.client.post(ROOT, json=self.device).status_code, 200)
        self.assertEqual(len(alerts.subscriptions()[1]), 1)
        self.assertEqual(self.client.post(ROOT + "/remove", json=self.device).status_code, 200)
        self.assertFalse(alerts.subscriptions()[1])

    def test_encrypted_and_expired(self):
        ball = dict(seq=4, bowler="Bob", batter="Alice", runs=12, wickets=1, overs="0.4")
        response = requests.Response()
        response.status_code = 410
        response._content = b"Expired"
        with patch.object(requests.Session, "send", return_value=response) as transport:
            self.client.post(ROOT, json=self.device)
            asyncio.run(alerts.dispatch(ball))
            request = transport.call_args.args[0]
            self.assertIn("vapid ", request.headers["Authorization"])
            self.assertNotIn(b"Alice", request.body)
            self.assertFalse(transport.call_args.kwargs["allow_redirects"])
            self.assertFalse(alerts.subscriptions()[1])
