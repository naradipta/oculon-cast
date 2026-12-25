"""Record the demo app while performing a known flow.

    python tests/demo/record.py OUT_DIR [--cursor]

Writes OUT_DIR/kopi.webm and OUT_DIR/truth.json: what was done, to which
element, and when (seconds into the video). `--cursor` draws a moving mouse
pointer, as desktop screen recorders do.
"""

from __future__ import annotations

import functools
import http.server
import json
import sys
import threading
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

APP = Path(__file__).parent / "app"
SIZE = {"width": 1280, "height": 800}
POINTER = """
addEventListener('DOMContentLoaded', () => {
  const p = document.createElement('div');
  p.style.cssText = 'position:fixed;z-index:99;width:14px;height:20px;background:#000;border:2px solid #fff;clip-path:polygon(0 0,100% 65%,45% 70%,20% 100%);pointer-events:none';
  const at = JSON.parse(sessionStorage.at || '[640,400]');
  const put = (x, y) => { p.style.left = x + 'px'; p.style.top = y + 'px'; sessionStorage.at = JSON.stringify([x, y]); };
  put(...at); document.body.append(p);
  addEventListener('mousemove', e => put(e.clientX, e.clientY));
});
"""


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


def serve(folder: Path = APP) -> tuple[http.server.ThreadingHTTPServer, str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/"


class Recorder:
    def __init__(self, page: Page, started: float, cursor: bool):
        self.page, self.started, self.cursor = page, started, cursor
        self.truth: list[dict] = []

    def note(self, action: str, element: str | None, **extra) -> None:
        self.truth.append({"at": round(time.monotonic() - self.started, 2), "action": action, "element_id": element, **extra})

    def tap(self, testid: str, element: str, settle: float = 1.2) -> None:
        target = self.page.get_by_test_id(testid) if testid != "#remember" else self.page.locator("#remember")
        box = target.bounding_box()
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=12 if self.cursor else 1)
        self.note("tap", element)
        self.page.mouse.down()
        time.sleep(0.12)
        self.page.mouse.up()
        time.sleep(settle)

    def type(self, text: str, element: str) -> None:
        self.note("type", element, typed_text=text)
        self.page.keyboard.type(text, delay=90)
        time.sleep(1.2)

    def scroll(self, pixels: int) -> None:
        self.note("scroll", None, direction="down")
        for _ in range(12):
            self.page.mouse.wheel(0, pixels / 12)
            time.sleep(0.06)
        time.sleep(1.2)


def record(out: Path, cursor: bool = False) -> tuple[Path, list[dict]]:
    out.mkdir(parents=True, exist_ok=True)
    server, url = serve()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(viewport=SIZE, record_video_dir=str(out), record_video_size=SIZE)
            if cursor:
                context.add_init_script(POINTER)
            page = context.new_page()
            started = time.monotonic()
            page.goto(url)
            time.sleep(1.5)

            r = Recorder(page, started, cursor)
            r.tap("email", "txt_email")
            r.type("budi@example.com", "txt_email")
            r.tap("password", "txt_password")
            r.type("rahasia123", "txt_password")
            r.tap("#remember", "chk_remember")
            r.tap("sign-in", "btn_sign_in", settle=2.4)
            r.scroll(700)
            r.tap("add-papua", "btn_add_papua")
            r.tap("cart-link", "lnk_cart", settle=1.5)
            r.tap("checkout", "btn_checkout")
            r.tap("confirm-order", "btn_confirm_order", settle=1.8)

            video = page.video.path()
            context.close()
            browser.close()
    finally:
        server.shutdown()
    target = out / "kopi.webm"
    Path(video).replace(target)
    (out / "truth.json").write_text(json.dumps(r.truth, indent=2))
    return target, r.truth


if __name__ == "__main__":
    path, truth = record(Path(sys.argv[1]), cursor="--cursor" in sys.argv)
    print(path)
    for step in truth:
        print(step)
