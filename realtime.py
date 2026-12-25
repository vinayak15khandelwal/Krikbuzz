"""One ordered publisher per process. Each fan owns only a cursor."""
import asyncio
import json
from collections import deque

from anyio import CancelScope
from fastapi import WebSocket, WebSocketDisconnect

import store


class Hub:
    def __init__(self, initial):
        self.writer = asyncio.Lock()
        self.changed = asyncio.Event()
        self.recent = deque(maxlen=256)
        self.bank = {}
        self.listeners = set()
        self.after = None
        self.outbox = None
        self.publish(initial)

    def forward(self, payload):
        if self.outbox is not None:
            if self.outbox.full():
                self.outbox.get_nowait()
            self.outbox.put_nowait(payload)

    def notify(self, event):
        payload = json.dumps(event)
        self.forward(payload)
        for queue in self.listeners:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(payload)

    def publish(self, ball):
        self.head = ball["seq"]
        payload = json.dumps(ball)
        self.recent.append((self.head, payload))
        self.forward(payload)
        # Wake current readers. Future readers check head before waiting.
        previous = self.changed
        self.changed = asyncio.Event()
        previous.set()

    async def deliver(self):
        async with self.writer:
            ball = await asyncio.to_thread(store.deliver, bank=self.bank)
            self.publish(ball)
            if self.after:
                self.after(ball)
            return ball

    async def batch(self, cursor):
        while cursor >= self.head:
            await self.changed.wait()
        if cursor + 1 < self.recent[0][0]:
            return await asyncio.to_thread(store.page_after, cursor, self.head)
        # No await between checking the window and copying the suffix.
        count = min(128, self.head - cursor)
        offset = cursor + 1 - self.recent[0][0]
        return [self.recent[offset + i] for i in range(count)]

    async def stream(self, socket, cursor, send_lock):
        while True:
            batch = await self.batch(cursor)
            if not batch:
                await socket.close(code=1011)
                return
            for seq, payload in batch:
                if seq != cursor + 1:
                    await socket.close(code=1011)
                    return
                async with send_lock:
                    await asyncio.wait_for(socket.send_text(payload), timeout=5)
                cursor = seq


async def updates(socket, queue, send_lock):
    while True:
        payload = await queue.get()
        async with send_lock:
            await asyncio.wait_for(socket.send_text(payload), timeout=5)


async def observe_disconnect(socket):
    while True:
        if (await socket.receive())["type"] == "websocket.disconnect":
            return


async def subscribe(socket: WebSocket, matchId: str, since: int = 0):
    hub = socket.app.state.hub
    await socket.accept()
    if matchId != "demo" or not 0 <= since <= hub.head:
        await socket.close(code=1008, reason="Unknown match or invalid cursor")
        return
    queue = asyncio.Queue(maxsize=64)
    hub.listeners.add(queue)
    send_lock = asyncio.Lock()
    tasks = [asyncio.create_task(updates(socket, queue, send_lock)),
             asyncio.create_task(hub.stream(socket, since, send_lock)),
             asyncio.create_task(observe_disconnect(socket))]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        hub.listeners.discard(queue)
        for task in tasks:
            task.cancel()
        # Finish draining cancelled workers before the ASGI session exits.
        with CancelScope(shield=True):
            await asyncio.gather(*tasks, return_exceptions=True)
        if socket.client_state.name == "CONNECTED" and socket.application_state.name == "CONNECTED":
            try:
                await socket.close(code=1013)
            except (WebSocketDisconnect, OSError, RuntimeError):
                pass
