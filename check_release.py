"""Wait for the new public assets, then measure WebSocket delivery."""
import asyncio
import sys
import time
from pathlib import Path

import httpx

from verify import verify


def wait_for_release(base, seconds=360):
    expected = Path(__file__).with_name("web").joinpath("app.js").read_text(encoding="utf-8")
    deadline = time.monotonic() + seconds
    with httpx.Client(base_url=base, timeout=8, trust_env=not base.startswith("http://127.0.0.1:")) as api:
        while True:
            try:
                js = api.get("/app.js").raise_for_status().text
                if js.splitlines() == expected.splitlines():
                    if api.get("/api/health").raise_for_status().json() != {"status": "ok"}:
                        raise RuntimeError("Unexpected health response")
                    key = api.get("/api/matches/demo/push/key").raise_for_status().json()
                    if not key.get("publicKey"):
                        raise RuntimeError("Missing public push key")
                    api.get("/sw.js").raise_for_status()
                    status = api.get("/api/matches/demo/ai-status").raise_for_status().json()
                    print("Release assets and API ready. AI status", status, flush=True)
                    if not status.get("ready") or status.get("commentaryOutcomes") != 9:
                        print("AI coverage incomplete. Recheck ai-status after warm-up before submission.")
                    return
            except httpx.HTTPError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError("New build unavailable. Check deployment logs before retrying.")
            print("Waiting for deployed build...", flush=True)
            time.sleep(10)


if __name__ == "__main__":
    url = sys.argv[1].rstrip("/")
    wait_for_release(url)
    asyncio.run(verify(url))
