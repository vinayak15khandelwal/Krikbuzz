import hashlib
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from threading import Lock, BoundedSemaphore

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator

from store import db

router = APIRouter(prefix="/api/auth")
attempts = defaultdict(deque)
lock = Lock()
slots = BoundedSemaphore(2)


class Credentials(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize(cls, value):
        return value.lower()


class Signup(Credentials):
    name: str = Field(min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def clean(cls, value):
        if not value.strip():
            raise ValueError("Name required")
        return value.strip()


def derive(password, salt):
    with slots:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=192 << 20)


def throttle(request: Request):
    with lock:
        now = time.monotonic()
        key = request.client.host if request.client else "local"
        for host in list(attempts):
            if attempts[host][-1] <= now - 60:
                del attempts[host]
        history = attempts[key]
        while history and history[0] <= now - 60:
            history.popleft()
        if len(history) >= 30:
            raise HTTPException(429, "Please retry in a minute")
        history.append(now)


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def session(conn, uid):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    conn.execute("DELETE FROM sessions WHERE expires<=?", (now,))
    conn.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), uid, now + 86400))
    user = conn.execute("SELECT id,name,email,role FROM users WHERE id=?", (uid,)).fetchone()
    return {"token": token, "user": dict(user)}


@router.post("/signup", dependencies=[Depends(throttle)])
def signup(data: Signup):
    salt = secrets.token_bytes(16)
    stored = salt + derive(data.password, salt)
    with db() as conn:
        try:
            uid = conn.execute("INSERT INTO users(email,name,password) VALUES(?,?,?)",
                               (data.email, data.name, stored)).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Email already registered")
        return session(conn, uid)


@router.post("/login", dependencies=[Depends(throttle)])
def login(data: Credentials):
    with db() as conn:
        row = conn.execute("SELECT id,password FROM users WHERE email=?", (data.email,)).fetchone()
        stored = row["password"] if row else bytes(80)
        valid = secrets.compare_digest(derive(data.password, stored[:16]), stored[16:])
        if not row or not valid:
            raise HTTPException(401, "Invalid email or password")
        return session(conn, row["id"])


def current(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    with db() as conn:
        user = conn.execute("""
          SELECT id,email,name,role FROM users JOIN sessions ON users.id=sessions.user_id
          WHERE digest=? AND expires>?
        """, (digest(auth.credentials), int(time.time()))).fetchone()
    if not user:
        raise HTTPException(401, "Please sign in again")
    return dict(user)


def admin(user=Depends(current)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admin only")


@router.post("/logout")
def logout(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    with db() as conn:
        conn.execute("DELETE FROM sessions WHERE digest=?", (digest(auth.credentials),))
    return {"status": "ok"}
