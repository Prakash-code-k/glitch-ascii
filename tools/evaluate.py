"""Score how closely the ASCII art matches the original image.

    pip install -e ".[dev]"
    python tools/evaluate.py photo.jpg --width 120 --compare out.png

How the score works: the art is drawn the way a terminal draws it (characters on
black, 8x16-pixel cells). A viewer's eye blurs neighbouring characters together,
so both the drawing and the photo are blurred in linear light at three "viewing
distances" (half a cell, one cell, two cells), brightness-normalised (eyes adapt
to the brightest thing on screen), and compared with SSIM. 1.0 means identical;
random characters score about 0.09.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter
from skimage.metrics import structural_similarity

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from glitch_ascii.converter import _load_font, image_to_ascii, load_image  # noqa: E402

CW, CH = 8, 16


def draw(art, page=(0, 0, 0)):
    font = _load_font(CW / 0.6021)
    asc, desc = font.getmetrics()
    yoff = (CH - asc - desc) / 2
    im = Image.new("RGB", (art.cols * CW, art.rows * CH), page)
    d = ImageDraw.Draw(im)
    for y, line in enumerate(art.lines):
        for x, ch in enumerate(line):
            if art.bg is not None:
                d.rectangle((x * CW, y * CH, x * CW + CW - 1, y * CH + CH - 1), fill=tuple(int(v) for v in art.bg[y, x]))
            if ch != " ":
                fg = tuple(int(v) for v in art.fg[y, x]) if art.fg is not None else (255, 255, 255)
                d.text((x * CW, y * CH + yoff), ch, font=font, fill=fg)
    return im


def _lin(a):
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def _srgb(a):
    a = np.clip(a, 0, 1)
    return np.where(a <= 0.0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - 0.055)


def score(drawn, original, color=False, sigmas=(4, 8, 16)):
    W, H = drawn.size
    r = _lin(np.asarray(drawn, dtype=np.float64) / 255)
    o = _lin(np.asarray(original.resize((W, H), Image.LANCZOS), dtype=np.float64) / 255)
    lum = lambda a: a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722
    if not color:
        r, o = lum(r)[..., None], lum(o)[..., None]
    vals = []
    for s in sigmas:
        rb = np.stack([gaussian_filter(r[..., c], s) for c in range(r.shape[-1])], -1)[::s // 2, ::s // 2]
        ob = np.stack([gaussian_filter(o[..., c], s) for c in range(o.shape[-1])], -1)[::s // 2, ::s // 2]
        rb = _srgb(rb / max(np.percentile(lum(rb) if color else rb, 99.5), 1e-6))
        ob = _srgb(ob / max(np.percentile(lum(ob) if color else ob, 99.5), 1e-6))
        vals.append(structural_similarity(rb, ob, data_range=1.0, channel_axis=-1))
    return float(np.mean(vals))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("image")
    p.add_argument("--width", type=int, default=120)
    p.add_argument("--compare", metavar="PNG", help="also save original + all styles side by side")
    a = p.parse_args()
    img = load_image(a.image)
    modes = [("mono", {}, False), ("colour", {"color": True}, True), ("photo", {"photo": True}, True)]
    drawn = []
    for name, kw, col in modes:
        im = draw(image_to_ascii(img, a.width, **kw))
        drawn.append(im)
        print(f"{name:<7} score {score(im, img, col):.3f}")
    if a.compare:
        h = drawn[0].height
        panels = [img.resize((round(img.width * h / img.height), h))] + drawn
        out = Image.new("RGB", (sum(x.width for x in panels) + 10 * (len(panels) - 1), h), (30, 30, 30))
        x = 0
        for im in panels:
            out.paste(im, (x, 0))
            x += im.width + 10
        out.save(a.compare)
        print(f"saved {a.compare}")


if __name__ == "__main__":
    main()
