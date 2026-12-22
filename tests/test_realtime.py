import asyncio
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import auth
from main import app
from realtime import Hub


class Feed(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, KRK_DB=folder + "/events.sqlite"))
        self.client = self.enterContext(TestClient(app))
        app.dependency_overrides[auth.admin] = lambda: None
        self.addCleanup(app.dependency_overrides.clear)

    def tick(self):
        return self.client.post("/api/matches/demo/simulate").json()

    def test_reconnect_during_publish(self):
        with self.client.websocket_connect("/ws?matchId=demo&since=0") as ws:
            cursor = ws.receive_json()["seq"]
        for _ in range(3):
            self.tick()
        with self.client.websocket_connect(f"/ws?matchId=demo&since={cursor}") as ws:
            last = self.tick()
            expected = self.client.get(f"/api/matches/demo/balls?since={cursor}").json()["balls"]
            self.assertIn(last, expected)
            for event in expected:
                self.assertEqual(ws.receive_json(), event)

    def test_bad_subscription(self):
        for query in ("matchId=other", "matchId=demo&since=-1", "matchId=demo&since=999999"):
            with self.client.websocket_connect("/ws?" + query) as ws:
                with self.assertRaises(WebSocketDisconnect) as ctx:
                    ws.receive_json()
                self.assertEqual(ctx.exception.code, 1008)


class Restart(unittest.TestCase):
    def test_replay_after_restart(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, KRK_DB=folder + "/db"):
            with TestClient(app) as first:
                ball = first.get("/api/matches").json()[0]["latest"]
            with TestClient(app) as second:
                with second.websocket_connect("/ws?matchId=demo&since=0") as ws:
                    self.assertEqual(ws.receive_json(), ball)
                    self.assertEqual(ws.receive_json()["seq"], ball["seq"] + 1)


class Window(unittest.IsolatedAsyncioTestCase):
    async def test_page_while_publishing(self):
        hub = Hub({"seq": 1})
        for seq in range(2, 301):
            hub.publish({"seq": seq})
        with patch("store.page_after", return_value=[(i, "") for i in range(1, 129)]) as page:
            first = await hub.batch(0)
            page.assert_called_once_with(0, 300)
        hub.publish({"seq": 301})
        second = await hub.batch(first[-1][0])
        third = await hub.batch(second[-1][0])
        self.assertEqual([i for i, _ in first + second + third], list(range(1, 302)))

    async def test_waiters(self):
        hub = Hub({"seq": 1})
        readers = [asyncio.create_task(hub.batch(1)) for _ in range(50)]
        await asyncio.sleep(0)
        hub.publish({"seq": 2})
        results = await asyncio.wait_for(asyncio.gather(*readers), 2)
        self.assertTrue(all(batch[0][0] == 2 for batch in results))
