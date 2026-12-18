"""Record docs/index.html as docs/img/demo.gif by stepping its time slider, so every frame is exact.

Uses the installed Edge (no browser download):
    uv run python scripts/health.py -- uv run --with playwright python scripts/make_demo_gif.py
"""

import functools
import io
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image
from playwright.sync_api import sync_playwright

FPS, SLOWDOWN, SCENE_S = 8, 20, 0.6  # 12 s of GIF showing the first 600 ms at 1/20 speed
WIDTH, COLORS = 840, 64
KEY = [(255, 90, 60), (63, 185, 80), (125, 138, 160), (79, 209, 197)]  # page colours that carry meaning


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory="docs"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    frames = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(viewport=dict(width=1120, height=900))
        page.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
        page.wait_for_function("document.getElementById('tNow').textContent !== '0 ms'")  # data loaded, animation running
        page.add_style_tag(content=".controls { display: none !important; }")
        page.evaluate("document.getElementById('scrub').step = 'any'")
        for n in range(int(SCENE_S * SLOWDOWN * FPS)):
            # set the time, then wait two animation frames so the canvas has been redrawn with it
            page.evaluate("""v => new Promise(done => { const s = document.getElementById('scrub'); s.value = v;
                s.dispatchEvent(new Event('input')); requestAnimationFrame(() => requestAnimationFrame(done)); })""",
                          n / (SLOWDOWN * FPS) * 1000)
            im = Image.open(io.BytesIO(page.locator(".stage").screenshot())).convert("RGB")
            frames.append(im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.Resampling.LANCZOS))
        browser.close()
    srv.shutdown()
    # One palette for all frames and no dithering: less flicker, smaller file. The page's key colours cover few
    # pixels, so a plain palette drops them and drone boxes turn the same pink as strong signals: reserve them,
    # plus a half-dark step of each for antialiased text.
    key = KEY + [tuple(c // 2 for c in k) for k in KEY]
    n = COLORS - len(key)
    flat = frames[-1].quantize(n).getpalette()[: 3 * n] + [c for k in key for c in k]
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat + flat[:3] * (256 - len(flat) // 3))
    out = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
    out[0].save("docs/img/demo.gif", save_all=True, append_images=out[1:], duration=1000 // FPS, loop=0, optimize=True)
    print(len(out), "frames", out[0].size)


if __name__ == "__main__":
    main()
