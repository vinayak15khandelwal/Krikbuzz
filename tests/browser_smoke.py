"""Optional browser check. Requires Playwright and its Chromium installation."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


def check(url):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        sockets = []
        page.on("websocket", lambda ws: sockets.append(ws.url))
        page.goto(url)
        page.wait_for_selector(".live")
        for width in (1280, 390, 320):
            page.set_viewport_size({"width": width, "height": 860})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#account")
        page.click("#switch")
        page.fill("[name=name]", "Test")
        page.fill("[name=email]", "fan@example.org")
        page.fill("[name=password]", "test-only-pass")
        page.click("#submit")
        page.wait_for_selector("text=Sign out")
        page.click("#account")
        page.wait_for_selector("#account:text('Sign in')")
        def wait_cursor(target):
            for _ in range(100):
                if page.evaluate("target => cursor >= target && socket?.readyState === 1", target):
                    return
                page.wait_for_timeout(100)
            raise AssertionError(f"Did not catch up to {target}")

        wait_cursor(1)
        before = page.evaluate("cursor")
        page.context.set_offline(True)
        page.wait_for_selector("#status:text('Offline')")
        page.wait_for_timeout(4500)
        resume = page.evaluate("cursor")
        page.context.set_offline(False)
        wait_cursor(before + 2)
        assert len(sockets) >= 2 and f"since={resume}" in sockets[-1], sockets
        assert page.evaluate("historyBalls.every((b,i,a) => !i || b.seq === a[i-1].seq + 1)")
        page.evaluate("navigator.serviceWorker.ready.then(() => true)")
        page.evaluate("""window.SpeechRecognition = class {
            start() {
                this.onstart()
                this.onresult({results:[[{transcript:"Who is the top scorer?"}]]})
                this.onend()
            }
        }; true""")
        page.add_init_script("window.SpeechRecognition = " + page.evaluate("window.SpeechRecognition.toString()"))
        page.reload()
        page.wait_for_selector("#status.live")
        page.click("#voice")
        page.wait_for_selector("#answer small")
        assert page.input_value("#question") == "Who is the top scorer?"
        page.context.set_offline(True)
        page.wait_for_selector("#status:text('Offline')")
        saved = page.inner_text("#total")
        position = page.evaluate("cursor")
        page.reload()
        page.wait_for_selector("#stale:text('Last known score')")
        assert page.inner_text("#total") == saved
        assert page.locator("#stats table").count() == 2
        page.context.set_offline(False)
        wait_cursor(position + 1)
        page.wait_for_selector("#status.live")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as temp:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--port", str(port)],
            env=dict(os.environ, KRK_DB=os.path.join(temp, "browser.sqlite")),
        )
        try:
            for _ in range(100):
                try:
                    with urlopen(url + "/api/health", timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            check(url)
            print("Browser checks passed")
        finally:
            server.terminate()
            server.wait()
