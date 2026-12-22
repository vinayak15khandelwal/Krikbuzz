import time
import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from realtime import Hub, subscribe
import auth
import store
from cricket import TEAMS, LIMIT


async def simulate(hub):
    while True:
        await asyncio.sleep(2)
        try:
            await hub.deliver()
        except Exception:
            logging.exception("Delivery failed, retrying next tick")


@asynccontextmanager
async def lifespan(app):
    store.init()
    app.state.hub = Hub(store.deliver())
    task = asyncio.create_task(simulate(app.state.hub))
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Krikbuzz Live", lifespan=lifespan)
app.include_router(auth.router)
app.add_api_websocket_route("/ws", subscribe)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc):
    return JSONResponse({"detail": "Check the fields and try again"}, status_code=422)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path in ("/", "/index.html"):
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    return response


@app.get("/api/time")
def clock():
    return {"ms": time.time_ns() // 1_000_000}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/matches")
def matches():
    with store.db() as conn:
        return [{"id": "demo", "teams": TEAMS, "limit": LIMIT, "latest": store.latest(conn)}]


def check_match(match_id: str):
    if match_id != "demo":
        raise HTTPException(404, "Match not found")


@app.get("/api/matches/{match_id}/balls", dependencies=[Depends(check_match)])
def balls(since: int = Query(0, ge=0, le=2**63 - 1)):
    return {"balls": store.replay(since)}


@app.post("/api/matches/{match_id}/simulate", dependencies=[Depends(auth.admin), Depends(check_match)])
async def manual(request: Request):
    return await request.app.state.hub.deliver()


app.mount("/", StaticFiles(directory="web", html=True))
