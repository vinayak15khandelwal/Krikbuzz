"""Run against a temporary local server, or pass the URL of your own deployment."""
import asyncio
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import AsyncExitStack, contextmanager
from urllib.parse import urlsplit

import httpx
from websockets.asyncio.client import connect


def now():
    return time.time_ns() / 1_000_000


async def verify(base):
    if urlsplit(base).scheme not in {"http", "https"}:
        raise ValueError("Expected http or https")
    endpoint = base.replace("http", "ws", 1) + "/ws?matchId=demo&since="
    async with httpx.AsyncClient(base_url=base, timeout=10, trust_env=urlsplit(base).hostname != "127.0.0.1") as api, AsyncExitStack() as pool:
        async def get(path):
            return (await api.get(path)).raise_for_status().json()

        async def latest():
            return (await get("/api/matches"))[0]["latest"]["seq"]

        async def read(ws, previous):
            while True:
                event = json.loads(await asyncio.wait_for(ws.recv(), 7))
                if event["type"] == "ball":
                    if event["seq"] != previous + 1:
                        raise ValueError(f"Expected {previous + 1}, received {event['seq']}")
                    return event, now()

        if await get("/api/health") != {"status": "ok"}:
            raise ValueError("Health contract mismatch")
        start = await latest()
        clients = await asyncio.gather(*(pool.enter_async_context(connect(endpoint + str(start), proxy=None if base.startswith("http://127.0.0.1:") else True))
                                         for _ in range(50)))
        samples = []
        for _ in range(5):
            before = now()
            server = (await get("/api/time"))["ms"]
            after = now()
            samples.append((after - before, server - (before + after) / 2))
        rtt, offset = min(samples)
        baseline = await latest()
        end = baseline + 6

        async def watch(ws):
            delays = []
            for seq in range(start + 1, end + 1):
                ball, arrived = await read(ws, seq - 1)
                if seq > baseline:
                    delays.append(arrived + offset - ball["createdAt"])
            return delays

        data = await asyncio.gather(*(watch(ws) for ws in clients))
        delays = sorted(t for row in data for t in row)
        print(f"50 clients | seq {baseline+1}..{end} | {len(delays)}/300 ordered deliveries")
        print(f"p95 {delays[math.ceil(.95*len(delays))-1]:.1f} ms | max {max(delays):.1f} ms | best clock RTT {rtt:.1f} ms")
        await clients[0].close()
        async with asyncio.timeout(12):
            while await latest() < end + 2:
                await asyncio.sleep(.25)
        async with connect(endpoint + str(end), proxy=None if base.startswith("http://127.0.0.1:") else True) as back:
            missed = (await get(f"/api/matches/demo/balls?since={end}"))["balls"]
            for index, expected in enumerate(missed):
                actual, _ = await read(back, end + index)
                if actual != expected:
                    raise ValueError("Replay differs from REST")
            await read(back, missed[-1]["seq"])
            print(f"Reconnected | {len(missed)} missed events match REST | next live event ordered")
        if max(delays) + rtt / 2 + 1 >= 1000:
            raise ValueError("Cannot confirm sub-second delivery within clock uncertainty")


@contextmanager
def local():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as folder:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--port", str(port), "--log-level", "warning"],
            env=dict(os.environ, KRK_DB=os.path.join(folder, "verify.sqlite")),
        )
        try:
            url = f"http://127.0.0.1:{port}"
            with httpx.Client(trust_env=False) as api:
                for _ in range(100):
                    try:
                        api.get(url + "/api/health").raise_for_status()
                        break
                    except httpx.ConnectError:
                        time.sleep(.1)
            yield url
        finally:
            server.terminate()
            server.wait()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        asyncio.run(verify(sys.argv[1].rstrip("/")))
    else:
        with local() as url:
            asyncio.run(verify(url))
