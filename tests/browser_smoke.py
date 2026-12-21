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
