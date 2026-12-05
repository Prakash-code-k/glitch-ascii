"""Set the image the website shows when it first opens.

    python tools/set_default_image.py photo.jpg
    python tools/set_default_image.py "https://example.com/picture.jpg"
    python tools/set_default_image.py photo.jpg --name "my photo.jpg"

The image is shrunk (it only needs a few hundred pixels for ASCII art) and embedded
inside docs/index.html, so the page keeps working offline and never depends on
another website. Make sure you're allowed to use the image on a public site.
"""
import argparse
import base64
import html
import io
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from glitch_ascii.converter import load_image  # noqa: E402

PAGE = ROOT / "docs" / "index.html"
MAX_SIDE = 480


def main(argv=None):
    ap = argparse.ArgumentParser(description="Set the website's default image.")
    ap.add_argument("image", help="image file, or a web address (https://...)")
    ap.add_argument("--name", help="name shown in the status line (default: from the file)")
    a = ap.parse_args(argv)

    img = load_image(a.image)                     # files, https:// links and data: URIs
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85, optimize=True, progressive=True)
    uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    name = a.name or os.path.basename(str(getattr(img, "filename", "") or "")) or "sample.jpg"
    if not re.search(r"\.(jpe?g|png|webp|gif)$", name, re.I):
        name = "sample.jpg"                       # Google thumbnail links have no file name
    page = PAGE.read_text(encoding="utf-8")
    tag = f'<template id="sample" data-name="{html.escape(name, quote=True)}" data-src="{uri}"></template>'
    page, n = re.subn(r'<template id="sample"[^>]*></template>', lambda m: tag, page, count=1)
    if not n:
        sys.exit("Couldn't find the default image in docs/index.html")
    PAGE.write_text(page, encoding="utf-8")
    print(f"Default image set to {name} ({img.width}x{img.height}, {len(buf.getvalue()) / 1024:.0f} KB).")


if __name__ == "__main__":
    main()
