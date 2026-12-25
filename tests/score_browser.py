"""Two independent browser sessions, driven by a deterministic test server."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


def serve(port):
    import uvicorn
    import main
    import store

    # Keep the real timer and sockets. Six singles always score the middle bucket.
    store.sample = lambda: "1"
    uvicorn.run(main.app, host="127.0.0.1", port=port, log_level="warning")


def check(url):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        fan = browser.new_page(viewport={"width": 390, "height": 844})
        viewer = browser.new_page()
        for page in (fan, viewer):
            page.goto(url)
            page.wait_for_selector("#pickState:text('Open')")
        fan.click('[data-bucket="6-10"]')
        fan.click("#switch")
        fan.fill("[name=name]", "Riya")
        fan.fill("[name=email]", "riya@example.org")
        fan.fill("[name=password]", "local-test-only")
        fan.click("#submit")
        fan.wait_for_selector("text=Sign out")
        # Submit early in an over so a real timer tick cannot close the window mid-click.
        for _ in range(150):
            if fan.evaluate("historyBalls.at(-1).ball <= 3 && socket?.readyState === 1"):
                break
            fan.wait_for_timeout(100)
        fan.click('[data-bucket="6-10"]')
        fan.wait_for_selector("#pickState:text('Saved')")
        assert fan.locator("#choices button:disabled").count() == 3
        for page in (fan, viewer):
            page.wait_for_selector("#ranking strong:text('Riya')", timeout=45000)
            assert "10 pts" in page.locator("#ranking").inner_text()
        fan.wait_for_selector("#myRank:text('10 pts')")
        assert viewer.locator("#myHistory").is_hidden()
        assert viewer.locator("#myRank").is_hidden()
        fan.click(".suggest button:first-child")
        fan.wait_for_selector("#answer:has-text('Top scorer')")
        fan.fill("#question", "What is the weather?")
        fan.click('#askForm button[type="submit"]')
        fan.wait_for_selector("#answer:has-text('recorded deliveries')")
        for page in (fan, viewer):
            page.click('[aria-controls="chatPanel"]')
        fan.fill("#message", "Great shot!")
        fan.click("#chatForm button")
        for page in (fan, viewer):
            page.wait_for_selector("#messages span:text('Great shot!')")
            assert page.locator("#messages p").count() == 1
        fan.fill("#message", "You idiot!")
        fan.click("#chatForm button")
        fan.wait_for_selector("#chatInfo:has-text('respectful')")
        assert viewer.locator("#messages p").count() == 1
        fan.click("summary")
        assert "6 runs" in fan.locator("#results").inner_text()
        assert fan.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


if __name__ == "__main__":
    if len(sys.argv) == 2:
        sys.path.insert(0, os.getcwd())
        serve(int(sys.argv[1]))
    else:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        with tempfile.TemporaryDirectory() as folder:
            process = subprocess.Popen(
                [sys.executable, __file__, str(port)],
                env=dict(os.environ, GROQ_API_KEY="", KRK_DB=os.path.join(folder, "test.sqlite")),
            )
            try:
                for _ in range(100):
                    try:
                        with urlopen(url + "/api/health", timeout=1):
                            break
                    except OSError:
                        time.sleep(.1)
                check(url)
                print("Fan and spectator both received the scored leaderboard")
            finally:
                process.terminate()
                process.wait()
