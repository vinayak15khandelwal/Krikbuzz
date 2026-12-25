"""Run two socket hosts against a disposable database and a private Redis process."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from urllib.request import urlopen

import redis
from websockets.sync.client import connect


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def stop(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=10)


def server(name, env, stack):
    number = port()
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", name, "--port", str(number),
                                "--log-level", "warning"], env=env)
    stack.callback(stop, process)
    for _ in range(100):
        if process.poll() is not None:
            break
        try:
            with urlopen(f"http://127.0.0.1:{number}/api/health", timeout=1):
                return f"ws://127.0.0.1:{number}/ws?matchId=demo&since="
        except OSError:
            time.sleep(.1)
    raise RuntimeError(name + " failed to start")


def check():
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        number = port()
        service = subprocess.Popen([os.getenv("REDIS_SERVER", "redis-server"),
                                    "--bind", "127.0.0.1", "--port", str(number),
                                    "--save", "", "--dir", tmp, "--loglevel", "warning"])
        stack.callback(stop, service)
        env = dict(os.environ, KRK_DB=os.path.join(tmp, "demo.db"), GROQ_API_KEY="",
                   KRK_REDIS_URL=f"redis://127.0.0.1:{number}")
        primary = server("main:app", env, stack)
        follower = server("relay:follower", env, stack)
        client = redis.Redis(port=number)
        stack.callback(client.close)
        with connect(primary + "0", proxy=None) as a, connect(follower + "0", proxy=None) as b:
            def same():
                left = json.loads(a.recv(timeout=10))
                right = json.loads(b.recv(timeout=10))
                assert left == right, (left, right)
                return left
            first = same()
            assert first["seq"] == 1
            for _ in range(100):
                if client.publish("krikbuzz:demo", '{"type":"probe"}'):
                    break
                time.sleep(.03)
            assert json.loads(b.recv(timeout=5))["type"] == "probe"
            second = same()
            assert second["seq"] == 2
            assert client.info("commandstats")["cmdstat_publish"]["calls"] >= 2
            stop(service)
            third = same()
            assert third["seq"] == 3
            with connect(follower + "1", proxy=None) as back:
                assert json.loads(back.recv(timeout=5)) == second
                assert json.loads(back.recv(timeout=5)) == third
        print("Two socket hosts passed live, Redis outage and reconnect checks")


if __name__ == "__main__":
    check()
