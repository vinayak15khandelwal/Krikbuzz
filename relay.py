"""Optional second socket process. Both processes read the same local WAL database."""
import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis
from redis.exceptions import RedisError

import store
from realtime import Hub, subscribe

CHANNEL = "krikbuzz:demo"


def bus():
    return Redis.from_url(os.environ["KRK_REDIS_URL"], socket_connect_timeout=2, socket_timeout=3)


async def forward(queue):
    async with bus() as client:
        while True:
            payload = await queue.get()
            try:
                await client.publish(CHANNEL, payload)
            except RedisError:
                logging.warning("Redis publication failed. Socket followers can replay from storage.")


def latest():
    with store.db() as conn:
        return store.latest(conn)


async def recover(hub, through):
    while hub.head < through:
        batch = await asyncio.to_thread(store.page_after, hub.head, through)
        if not batch or batch[0][0] != hub.head + 1:
            raise RuntimeError("Check that both workers share KRK_DB")
        for _, payload in batch:
            hub.publish(json.loads(payload))


async def listen(hub):
    async with bus() as client:
        while True:
            try:
                async with client.pubsub() as channel:
                    await channel.subscribe(CHANNEL)
                    while True:
                        item = await channel.get_message(timeout=1)
                        if not item or item["type"] != "message":
                            await recover(hub, (await asyncio.to_thread(latest))["seq"])
                            continue
                        event = json.loads(item["data"])
                        if event["type"] != "ball":
                            hub.notify(event)
                        elif event["seq"] > hub.head:
                            await recover(hub, event["seq"] - 1)
                            hub.publish(event)
            except RedisError:
                await recover(hub, (await asyncio.to_thread(latest))["seq"])
                await asyncio.sleep(.5)


@asynccontextmanager
async def lifespan(app):
    initial = latest()
    if not initial or not os.getenv("KRK_REDIS_URL"):
        raise RuntimeError("Start the primary first and set KRK_REDIS_URL")
    app.state.hub = Hub(initial)
    task = asyncio.create_task(listen(app.state.hub))
    app.state.reader = task
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


follower = FastAPI(lifespan=lifespan)
follower.add_api_websocket_route("/ws", subscribe)


@follower.get("/api/health")
async def health():
    from fastapi import HTTPException
    if follower.state.reader.done():
        raise HTTPException(503, "Reader stopped")
    return {"status": "ok"}
