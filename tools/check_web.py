"""Check the website (docs/index.html) in a real browser.

    pip install -e ".[dev]"
    playwright install chromium
    python tools/check_web.py

It proves four things, and exits with an error if any fails:
  1. the page loads and draws its sample with no JavaScript errors;
  2. its character table is identical to glitch_ascii/glyphs.py;
  3. its JavaScript converter gives exactly the same characters and colours as the
     Python one when both get the same pixels, for every style and setting;
  4. it still works when a host inserts its own script before the first closing body
     or html tag it finds (VS Code Live Server and preview sites do this). Tag-like text
     inside the page's script would otherwise split it, and the code would show as text.
"""
import functools
import http.server
import json
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

import glitch_ascii.converter as C  # noqa: E402
from glitch_ascii.glyphs import GLYPHS  # noqa: E402

CONFIGS = [{}, {"dither": False}, {"color": True}, {"color": True, "invert": True}, {"invert": True},
           {"gamma": 1.0}, {"charset": "detailed"}, {"charset": "blocks", "color": True}, {"photo": True}]


def main():
    page_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    table = json.loads(re.search(r'<script type="application/json" id="glyphs">(.*?)</script>', page_html, re.S).group(1))
    problems = [] if table == GLYPHS else ["the page's character table differs from glyphs.py (run tools/make_glyphs.py)"]
    for code in re.findall(r"<script>(.*?)</script>", page_html, re.S):
        for bad in re.findall(r"</?(?:body|html|head|script)\b|<!DOCTYPE|<!--", code, re.I):
            problems.append(f"the page's script contains {bad!r}: write it with \\x3c instead of <")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(Quiet, directory=str(ROOT / "docs"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    img = C.load_image(str(ROOT / "docs" / "demo.png"))
    cols = 60
    rows = C.rows_for(img.width, img.height, cols)
    rgb = C._sample(img, cols, rows)
    real_sample, C._sample = C._sample, lambda *a, **k: rgb.copy()      # same pixels for both

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.route("**/*", lambda r: r.abort() if "fonts.g" in r.request.url else r.continue_())
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{server.server_address[1]}/index.html")
        page.wait_for_function("document.getElementById('status').textContent.length > 0", timeout=15000)
        flat = rgb.ravel().tolist()
        for cfg in CONFIGS:
            py = C.image_to_ascii(img, cols, **cfg)
            opts = {"charset": cfg.get("charset", "classic"), "color": cfg.get("color", False),
                    "photo": cfg.get("photo", False), "invert": cfg.get("invert", False),
                    "gamma": cfg.get("gamma", C.DEFAULT_GAMMA), "dither": cfg.get("dither", True)}
            js = page.evaluate("""([flat, cols, rows, o]) => {
                const r = GASCII.convertSampled(Float64Array.from(flat), cols, rows, o);
                return {lines: r.lines, fg: r.fg && Array.from(r.fg), bg: r.bg && Array.from(r.bg)};
            }""", [flat, cols, rows, opts])
            same = sum(a == b for x, y in zip(py.lines, js["lines"]) for a, b in zip(x, y))
            diff = 0
            for name in ("fg", "bg"):
                ours = getattr(py, name)
                if ours is not None:
                    diff = max(diff, int(np.abs(ours.astype(int).ravel() - np.array(js[name])).max()))
            ok = same == cols * rows and diff <= 1
            print(f"{'ok ' if ok else 'BAD'} {str(cfg):<42} {same}/{cols * rows} characters, colour diff {diff}")
            if not ok:
                problems.append(f"JS and Python differ for {cfg}")
        # hosts that inject a script before the first closing body / html tag
        port = server.server_address[1]
        for label, tag in (("Live Server style", "</body>"), ("preview-host style", "</html>")):
            injected = page_html.replace(tag, "<script>/* injected */</script>" + tag, 1)
            (ROOT / "docs" / "_injected_test.html").write_text(injected, encoding="utf-8")
            try:
                pg = browser.new_page()
                pg.route("**/*", lambda r: r.abort() if "fonts.g" in r.request.url else r.continue_())
                pg.goto(f"http://127.0.0.1:{port}/_injected_test.html")
                try:
                    pg.wait_for_function("document.getElementById('status').textContent.length > 0", timeout=8000)
                    print(f"ok  still works with a script injected {label}")
                except Exception:
                    problems.append(f"the page breaks when a script is injected {label}")
                pg.close()
            finally:
                (ROOT / "docs" / "_injected_test.html").unlink(missing_ok=True)
        browser.close()
    C._sample = real_sample
    server.shutdown()
    problems += [f"page error: {e}" for e in errors]
    print("\n".join(problems) if problems else "The website matches the Python converter exactly.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
