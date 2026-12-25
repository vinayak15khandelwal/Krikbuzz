"""Opt-in Web Push. The browser endpoint is a private unsubscribe capability."""
import asyncio
import base64
import json
import logging
import os
import re
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import serialization as fmt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from pywebpush import WebPushException, webpush

import store

router = APIRouter(prefix="/api/matches/{match_id}/push")
HOSTS = {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}


def encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def init(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS push_key(id INTEGER PRIMARY KEY, private TEXT, public TEXT);
    CREATE TABLE IF NOT EXISTS devices(endpoint TEXT PRIMARY KEY, keys_json TEXT NOT NULL);
    """)
    if not conn.execute("SELECT 1 FROM push_key").fetchone():
        key = ec.generate_private_key(ec.SECP256R1())
        private = key.private_bytes(fmt.Encoding.DER, fmt.PrivateFormat.PKCS8, fmt.NoEncryption())
        public = key.public_key().public_bytes(fmt.Encoding.X962, fmt.PublicFormat.UncompressedPoint)
        conn.execute("INSERT OR IGNORE INTO push_key VALUES(1,?,?)", (encode(private), encode(public)))


class Device(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2048)


class Keys(BaseModel):
    p256dh: str = Field(pattern=r"^B[A-Za-z0-9_-]{86}$")
    auth: str = Field(pattern=r"^[A-Za-z0-9_-]{22}$")


class Registration(Device):
    keys: Keys


@router.get("/key")
def key():
    with store.db() as conn:
        return {"publicKey": conn.execute("SELECT public FROM push_key").fetchone()[0]}


@router.post("")
def register(device: Registration):
    try:
        url = urlsplit(device.endpoint)
        allowed = url.netloc in HOSTS or re.fullmatch(r"[a-z0-9-]+\.push\.apple\.com", url.netloc)
        if (url.scheme != "https" or not allowed or url.fragment or len(url.path) < 2
                or url.geturl() != device.endpoint or not device.endpoint.isascii()):
            raise ValueError
        raw = base64.urlsafe_b64decode(device.keys.p256dh + "=")
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except ValueError:
        raise HTTPException(422, "Unsupported push subscription") from None
    with store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0] >= 500:
            raise HTTPException(503, "Alert capacity reached")
        conn.execute("INSERT OR REPLACE INTO devices VALUES (?,?)",
                     (device.endpoint, device.keys.model_dump_json()))
    return {"enabled": True}


@router.post("/remove")
def remove(device: Device):
    with store.db() as conn:
        conn.execute("DELETE FROM devices WHERE endpoint=?", (device.endpoint,))
    return {"enabled": False}


class PushSession(requests.Session):
    def post(self, *args, **kwargs):
        kwargs["allow_redirects"] = False
        return super().post(*args, **kwargs)


def send(endpoint, keys, private, payload):
    subject = os.getenv("VAPID_SUBJECT", "https://krikbuzz-production-950f5d5a.up.railway.app")
    try:
        with PushSession() as session:
            webpush({"endpoint": endpoint, "keys": json.loads(keys)}, data=payload,
                    vapid_private_key=private, vapid_claims={"sub": subject},
                    requests_session=session, ttl=30, timeout=4)
    except WebPushException as exc:
        if exc.response is not None and exc.response.status_code in (404, 410):
            remove(Device(endpoint=endpoint))
        else:
            logging.warning("Push service rejected alert")
    except Exception as exc:
        logging.warning("Alert failed (%s)", type(exc).__name__)


def subscriptions():
    with store.db() as conn:
        return (conn.execute("SELECT private FROM push_key").fetchone()[0],
                conn.execute("SELECT endpoint, keys_json FROM devices").fetchall())


async def dispatch(ball):
    private, devices = await asyncio.to_thread(subscriptions)
    body = f"{ball['bowler']} bowls {ball['batter']} · {ball['runs']}/{ball['wickets']} ({ball['overs']})"
    payload = json.dumps(dict(type="wicket", seq=ball["seq"], body=body))
    for start in range(0, len(devices), 4):
        await asyncio.gather(*(asyncio.to_thread(send, endpoint, keys, private, payload)
                               for endpoint, keys in devices[start:start + 4]))
