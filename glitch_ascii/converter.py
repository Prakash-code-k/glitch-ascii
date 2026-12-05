"""Core logic: turn an image into ASCII art.

Nothing here prints or asks for input, so it works as a library too:

    from glitch_ascii.converter import load_image, image_to_ascii
    art = image_to_ascii(load_image("cat.jpg"), width=100, color=True)
    print(art.to_text())

How a character is chosen (classic style)
-----------------------------------------
Every character has a measured "fingerprint": how much ink it puts in each part
of a 4x8 grid over its cell (see glyphs.py). The image is cut into one patch per
character, each patch is shrunk to the same 4x8 grid, and the character whose ink
layout best matches the patch wins. So a patch with a bright diagonal edge gets
"/", a bright top half gets something like "^", a bright full patch gets "@".
Any brightness a character can't reproduce exactly is passed on to its
neighbours (Floyd-Steinberg dithering), so large areas keep the right tone.

Photo style
-----------
Each cell also gets a background colour. For every character we solve, by least
squares, for the background and ink colours that would make that character's
shape best reproduce the patch, and keep the best character. The result is still
made only of characters, but it looks almost like the photo.
"""
import base64
import html
import io
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import List, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import __version__
from .glyphs import GLYPHS, GRID_H, GRID_W
from .term import TRUECOLOR

CHARSETS = {
    "classic": " .'`^\",:;!~-_+<>=*/\\|()[]{}?#%&@$",
    "detailed": "".join(chr(c) for c in range(32, 127)),
    "simple": " .:-=+*#%@",
    "blocks": " ░▒▓█",
}
CHARSET_ALIASES = {"standard": "classic", "ascii": "detailed"}

DEFAULT_ASPECT = 0.5     # width / height of one terminal character cell
DEFAULT_GAMMA = 1.5      # >1 = more contrast, <1 = brighter mid-tones
TONE_WEIGHT = 4.0        # how much matching overall brightness matters vs. shape
SAVE_FORMATS = (".txt", ".ans", ".png", ".html")
PNG_BG_DARK, PNG_INK_DARK = (12, 12, 12), (225, 225, 225)
PNG_BG_LIGHT, PNG_INK_LIGHT = (246, 246, 246), (25, 25, 25)

_K = GRID_W * GRID_H
_glyph_cache = {}


# ------------------------------------------------------------------ helpers
def resolve_charset(charset: str) -> str:
    name = CHARSET_ALIASES.get(charset, charset)
    chars = CHARSETS.get(name, charset)
    missing = [c for c in chars if c not in GLYPHS]
    if len(chars) < 2 or missing:
        raise ValueError(f"Unknown charset or unsupported characters: {charset!r}")
    if " " not in chars:
        chars = " " + chars
    return chars


def _glyph_matrix(chars):
    if chars not in _glyph_cache:
        G = np.array([[b / 255 for b in bytes.fromhex(GLYPHS[c])] for c in chars])
        _glyph_cache[chars] = G
    return _glyph_cache[chars]


def _luma(rgb):
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def _stretch(x, lo=1.0, hi=99.0, max_black=0.25):
    """Spread values over the full 0..1 range, ignoring the extreme 1% at each end.

    The black point is capped: in a logo on a dark-blue background the blue is the
    "darkest" thing, and stretching it all the way to black would erase it.
    """
    a, b = min(np.percentile(x, lo), max_black), np.percentile(x, hi)
    if b - a < 0.02:                     # flat image: leave it alone
        return np.clip(x, 0, 1)
    return np.clip((x - a) / (b - a), 0, 1)


# --------------------------------------------------------------------- data
@dataclass
class AsciiArt:
    lines: List[str]
    fg: Optional[np.ndarray] = None     # (rows, cols, 3) uint8 character colours
    bg: Optional[np.ndarray] = None     # (rows, cols, 3) uint8 cell colours (photo style)
    light: bool = False                 # made for a light-background terminal

    @property
    def rows(self) -> int:
        return len(self.lines)

    @property
    def cols(self) -> int:
        return len(self.lines[0]) if self.lines else 0

    @property
    def color(self) -> bool:
        return self.fg is not None

    def to_text(self, color: bool = True, depth: int = TRUECOLOR) -> str:
        """The art as a string. With colour it carries ANSI colour codes:
        24-bit by default, or the 256-colour palette for terminals without true colour."""
        if not color or self.fg is None or not depth:
            return "\n".join(self.lines)
        if depth == TRUECOLOR:
            code = lambda c: "2;%d;%d;%d" % (c[0], c[1], c[2])
            fg = self.fg.tolist()
            bg = self.bg.tolist() if self.bg is not None else None
        else:
            code = lambda c: "5;%d" % c
            fg = rgb_to_256(self.fg).tolist()
            bg = rgb_to_256(self.bg).tolist() if self.bg is not None else None
        out = []
        for y, line in enumerate(self.lines):
            parts, last = [], None
            for x, ch in enumerate(line):
                if bg is not None:
                    key = (fg[y][x], bg[y][x])
                    if key != last:
                        parts.append(f"\x1b[38;{code(key[0])};48;{code(key[1])}m")
                        last = key
                elif ch != " ":                       # spaces need no colour
                    key = fg[y][x]
                    if key != last:
                        parts.append(f"\x1b[38;{code(key)}m")
                        last = key
                parts.append(ch)
            out.append("".join(parts) + "\x1b[0m")
        return "\n".join(out)


_CUBE = np.array([0, 95, 135, 175, 215, 255])


def rgb_to_256(rgb: np.ndarray) -> np.ndarray:
    """Nearest colour in the standard 256-colour terminal palette (6x6x6 cube + greys)."""
    rgb = np.asarray(rgb, dtype=np.int64)
    idx = np.abs(rgb[..., None] - _CUBE).argmin(-1)                  # per channel 0..5
    cube = _CUBE[idx]
    cube_code = 16 + 36 * idx[..., 0] + 6 * idx[..., 1] + idx[..., 2]
    grey_i = np.clip(np.round((rgb.mean(-1) - 8) / 10), 0, 23).astype(np.int64)
    grey = (8 + 10 * grey_i)[..., None]
    d_cube = ((rgb - cube) ** 2).sum(-1)
    d_grey = ((rgb - grey) ** 2).sum(-1)
    return np.where(d_grey < d_cube, 232 + grey_i, cube_code)


# -------------------------------------------------------------------- input
MAX_DOWNLOAD = 25 * 1024 * 1024


def _strip(raw: str) -> str:
    p = raw.strip()
    if p.startswith("& "):                            # PowerShell drag-and-drop: & 'C:\a b.png'
        p = p[2:].strip()
    if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'":
        p = p[1:-1]                                   # "C:\My Photos\a.jpg"
    return p


def is_url(raw: str) -> bool:
    return _strip(raw).lower().startswith(("http://", "https://", "data:image/"))


def clean_path(raw: str) -> str:
    """Accept paths the way people actually type, paste or drag-and-drop them."""
    p = _strip(raw)
    if p.lower().startswith("file:"):                 # file:///C:/a%20b.png, file:///home/me/a.png
        return urllib.request.url2pathname(urllib.parse.urlparse(p).path)
    if os.name != "nt":
        p = re.sub(r"\\(.)", r"\1", p)                # my\ photo.jpg (macOS/Linux drag)
    return os.path.expandvars(os.path.expanduser(p))


def _fetch(url: str):
    """Download an image from a web address (or decode a data: URI) into memory."""
    if url.lower().startswith("data:"):
        header, _, payload = url.partition(",")
        try:
            data = base64.b64decode(payload) if ";base64" in header else urllib.parse.unquote_to_bytes(payload)
        except ValueError as e:
            raise ValueError(f"That data: address is damaged ({e})") from e
        return io.BytesIO(data), "pasted-image"
    req = urllib.request.Request(url, headers={
        "User-Agent": f"glitch-ascii/{__version__} (+https://github.com/Prakash-code-k/glitch-ascii)",
        "Accept": "image/*,*/*;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read(MAX_DOWNLOAD + 1)
    except urllib.error.HTTPError as e:
        raise ValueError(f"Couldn't download the image: the website said {e.code} {e.reason}") from e
    except (urllib.error.URLError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise ValueError(f"Couldn't download the image ({reason}). Check the address and your internet.") from e
    if len(data) > MAX_DOWNLOAD:
        raise ValueError("That image is bigger than 25 MB")
    name = os.path.basename(urllib.parse.urlparse(url).path) or "downloaded-image"
    return io.BytesIO(data), urllib.parse.unquote(name)


def load_image(raw_path: str) -> Image.Image:
    """Open an image from a file path, a web address (http/https) or a data: URI."""
    if not raw_path or not raw_path.strip():
        raise FileNotFoundError("No path given")
    try:                                              # optional: iPhone HEIC photos
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    if is_url(raw_path):
        source, path = _fetch(_strip(raw_path))
        label = path
    else:
        path = clean_path(raw_path)
        if os.path.isdir(path):
            raise IsADirectoryError(f"That's a folder, not an image: {path}")
        if not os.path.isfile(path):
            raise FileNotFoundError(f"No file found at: {path}")
        source, label = path, os.path.basename(path)
    try:
        img = Image.open(source)
        img.seek(0)                                   # first frame of GIFs
        img = ImageOps.exif_transpose(img)            # phone-camera rotation
        img.load()
    except Exception as e:
        hint = ""
        if label.lower().endswith((".heic", ".heif")):
            hint = " iPhone HEIC photos need: pip install pillow-heif"
        elif is_url(raw_path):
            hint = " The address may point to a web page rather than the image itself."
        raise ValueError(f"Not an image I can read: {label}.{hint}") from e
    return _finish(img, path)


def _finish(img: Image.Image, name: str) -> Image.Image:
    if img.mode in ("RGBA", "LA", "P", "PA"):        # transparent areas -> black
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (0, 0, 0, 255))
        img = Image.alpha_composite(bg, img)
    img = img.convert("RGB")
    img.filename = name
    return img


def load_clipboard_image() -> Image.Image:
    """The image on the clipboard (copied in a browser, a screenshot, or a copied file)."""
    try:
        from PIL import ImageGrab
        data = ImageGrab.grabclipboard()
    except Exception as e:                            # Linux without wl-paste / xclip, etc.
        need = " (install wl-clipboard or xclip)" if sys.platform.startswith("linux") else ""
        raise ValueError(f"Couldn't read the clipboard here{need}.") from e
    if isinstance(data, list):                        # files copied in Explorer / Finder
        files = [f for f in data if os.path.isfile(f)]
        if files:
            return load_image(files[0])
    if isinstance(data, Image.Image):
        return _finish(data, "clipboard image")
    raise ValueError("There's no image on the clipboard. Copy an image first, then try again.")


# ---------------------------------------------------------------- converting
def rows_for(img_w: int, img_h: int, cols: int, aspect: float = DEFAULT_ASPECT) -> int:
    return max(1, round(img_h / img_w * cols * aspect))


def fit_width(img_w: int, img_h: int, max_cols: int, max_rows: int,
              aspect: float = DEFAULT_ASPECT) -> int:
    """Largest width whose art fits inside max_cols x max_rows."""
    by_height = int(max_rows * img_w / (img_h * aspect))
    return max(1, min(max_cols, by_height))


def _sample(img, cols, rows):
    """Image -> float array (rows*GRID_H, cols*GRID_W, 3) in 0..1."""
    size = (cols * GRID_W, rows * GRID_H)
    method = Image.BOX if size[0] <= img.width and size[1] <= img.height else Image.LANCZOS
    return np.asarray(img.resize(size, method), dtype=np.float64) / 255


def _cells(a, rows, cols):
    """(rows*GH, cols*GW, ...) -> (rows*cols, GH*GW, ...)"""
    extra = a.shape[2:]
    a = a.reshape(rows, GRID_H, cols, GRID_W, *extra).swapaxes(1, 2)
    return a.reshape(rows * cols, _K, *extra)


def _classic(target, chars, rows, cols, dither):
    """Pick the best-matching character for every cell. target: (rows*GH, cols*GW) 0..1."""
    G = _glyph_matrix(chars)
    gmean = G.mean(1)
    gsum = G.sum(1)
    T = _cells(target, rows, cols) * gmean.max()      # white == densest character
    m = T.mean(1)
    base = (G ** 2).sum(1)[None, :] - 2 * T @ G.T     # squared shape error (minus a constant)
    tw = TONE_WEIGHT * _K
    if not dither:
        idx = (base + tw * (m[:, None] - gmean[None, :]) ** 2).argmin(1)
        return idx.reshape(rows, cols)

    idx = np.empty(rows * cols, dtype=np.int64)
    err = np.zeros((rows + 1, cols + 2))             # brightness carried to neighbours
    for y in range(rows):
        er, nxt = err[y], err[y + 1]
        for x in range(cols):
            i = y * cols + x
            e = er[x + 1]
            d = base[i] - 2 * e * gsum + tw * (m[i] + e - gmean) ** 2
            j = int(d.argmin())
            idx[i] = j
            r = m[i] + e - gmean[j]                  # what this cell couldn't show
            er[x + 2] += r * 0.4375                  # 7/16 right
            nxt[x] += r * 0.1875                     # 3/16 down-left
            nxt[x + 1] += r * 0.3125                 # 5/16 down
            nxt[x + 2] += r * 0.0625                 # 1/16 down-right
    return idx.reshape(rows, cols)


def _photo(rgb, chars, rows, cols):
    """Least-squares fit of (character, ink colour, background colour) per cell."""
    G = _glyph_matrix(chars)
    Gc = G - G.mean(1, keepdims=True)
    gg = (Gc ** 2).sum(1)
    P = _cells(rgb, rows, cols)                       # (N, k, 3)
    Pm = P.mean(1)                                    # (N, 3)
    Pc = (P - Pm[:, None, :]).swapaxes(1, 2)          # (N, 3, k)
    dots = (Pc.reshape(-1, _K) @ Gc.T).reshape(len(P), 3, -1)   # (N, 3, n)
    flat = gg < 1e-9
    gain = (dots ** 2).sum(1) / np.where(flat, 1, gg)[None, :]
    gain[:, flat] = -1
    best = gain.argmax(1)
    if flat.any():                                    # nearly flat patch: plain space
        best = np.where(gain.max(1) < 1e-6, int(np.argmax(flat)), best)
    slope = dots[np.arange(len(best)), :, best] / np.where(flat[best], 1, gg[best])[:, None]
    slope[flat[best]] = 0
    bg = Pm - slope * G.mean(1)[best][:, None]
    fg = bg + slope
    to8 = lambda a: (np.clip(a, 0, 1) * 255).round().astype(np.uint8).reshape(rows, cols, 3)
    return best.reshape(rows, cols), to8(fg), to8(bg)


def image_to_ascii(img: Image.Image, width: int = 100, charset: str = "classic",
                   color: bool = False, invert: bool = False, photo: bool = False,
                   gamma: float = DEFAULT_GAMMA, aspect: float = DEFAULT_ASPECT,
                   dither: bool = True) -> AsciiArt:
    """Convert a PIL image to ASCII art.

    width   characters per line          charset  key of CHARSETS, or your own characters
    color   24-bit colour characters     invert   for light-background terminals
    photo   colour backgrounds too (looks almost like the photo; implies colour)
    gamma   >1 more contrast, <1 brighter mid-tones (classic style only)
    aspect  width/height of a terminal character cell (0.5 suits most fonts)
    dither  pass leftover brightness to neighbouring cells (smoother tones)
    """
    chars = resolve_charset(charset)
    cols = max(1, int(width))
    rows = rows_for(img.width, img.height, cols, aspect)
    rgb = _sample(img.convert("RGB"), cols, rows)

    if photo:
        idx, fg, bg = _photo(rgb, chars, rows, cols)
        return AsciiArt(["".join(chars[i] for i in r) for r in idx], fg, bg)

    if invert:                                        # ink is dark on a light screen
        rgb = 1.0 - rgb
    if color:
        # Colour shows the hue, so the character only has to show how strong the
        # colour is: its brightest channel (otherwise deep reds/blues vanish).
        level = rgb.max(-1)
    else:
        level = _luma(rgb)
    target = _stretch(level) ** gamma
    idx = _classic(target, chars, rows, cols, dither)
    lines = ["".join(chars[i] for i in r) for r in idx]

    fg = None
    if color:
        # Print each character at full brightness in the patch's hue: the amount
        # of ink already shows how bright the patch is, so don't darken it twice.
        C = _cells(rgb, rows, cols).mean(1)
        C = C / np.maximum(C.max(1, keepdims=True), 0.04)
        if invert:
            C = 1.0 - C
        fg = (np.clip(C, 0, 1) * 255).round().astype(np.uint8).reshape(rows, cols, 3)
    return AsciiArt(lines, fg, None, light=invert)


# ------------------------------------------------------------------- saving
def save(art: AsciiArt, out_path: str) -> str:
    """Save as .txt, .ans, .png or .html (picked from the extension). Returns the full path."""
    out_path = os.path.abspath(clean_path(out_path))
    ext = os.path.splitext(out_path)[1].lower()
    if ext not in SAVE_FORMATS:
        raise ValueError(f"Can't save as '{ext or 'no extension'}'. Use " + ", ".join(SAVE_FORMATS))
    folder = os.path.dirname(out_path)
    if folder and not os.path.isdir(folder):
        raise FileNotFoundError(f"Folder doesn't exist: {folder}")

    if ext == ".txt":
        _write(out_path, art.to_text(color=False) + "\n")
    elif ext == ".ans":
        _write(out_path, art.to_text(color=True) + "\n")
    elif ext == ".html":
        _save_html(art, out_path)
    else:
        _save_png(art, out_path)
    return out_path


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _load_font(size):
    for name in ("DejaVuSansMono.ttf", "Menlo.ttc", "consola.ttf", "CascadiaMono.ttf",
                 "LiberationMono-Regular.ttf", "cour.ttf", "Courier New.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)     # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


BLOCK_SHADE = {"█": 1.0, "▓": 0.75, "▒": 0.5, "░": 0.25}


def _save_png(art: AsciiArt, out_path, cell_w=10):
    cell_h = cell_w * 2
    font = _load_font(round(cell_w / 0.6))
    asc, desc = font.getmetrics()
    yoff = (cell_h - (asc + desc)) / 2
    pad = 16
    page = PNG_BG_LIGHT if art.light else PNG_BG_DARK
    ink = PNG_INK_LIGHT if art.light else PNG_INK_DARK
    canvas = Image.new("RGB", (art.cols * cell_w + 2 * pad, art.rows * cell_h + 2 * pad), page)
    draw = ImageDraw.Draw(canvas)
    for y, line in enumerate(art.lines):
        for x, ch in enumerate(line):
            x0, y0 = pad + x * cell_w, pad + y * cell_h
            back = tuple(int(v) for v in art.bg[y, x]) if art.bg is not None else page
            if art.bg is not None:
                draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + cell_h - 1), fill=back)
            if ch == " ":
                continue
            fg = tuple(int(v) for v in art.fg[y, x]) if art.fg is not None else ink
            if ch in BLOCK_SHADE:     # draw shade blocks solid so rows don't show gaps
                a = BLOCK_SHADE[ch]
                fill = tuple(round(back[i] + (fg[i] - back[i]) * a) for i in range(3))
                draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + cell_h - 1), fill=fill)
            else:
                draw.text((x0, y0 + yoff), ch, font=font, fill=fg)
    canvas.save(out_path)


def _save_html(art: AsciiArt, out_path):
    page = "#f6f6f6" if art.light else "#0c0c0c"
    ink = "#191919" if art.light else "#e1e1e1"
    rows = []
    for y, line in enumerate(art.lines):
        runs, cur, buf = [], None, []
        for x, ch in enumerate(line):
            style = ""
            if art.fg is not None:
                style = "color:#%02x%02x%02x" % tuple(art.fg[y, x])
                if art.bg is not None:
                    style += ";background:#%02x%02x%02x" % tuple(art.bg[y, x])
            if style != cur and buf:
                runs.append((cur, "".join(buf)))
                buf = []
            cur = style
            buf.append(ch)
        if buf:
            runs.append((cur, "".join(buf)))
        rows.append("".join(f'<span style="{s}">{html.escape(t)}</span>' if s else html.escape(t)
                            for s, t in runs))
    doc = ("<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>ASCII art</title>"
           f"<style>body{{background:{page};margin:24px}}"
           f"pre{{font:10px/1.0 Menlo,Consolas,'DejaVu Sans Mono',monospace;color:{ink}}}</style>"
           "</head><body><pre>" + "\n".join(rows) + "</pre></body></html>")
    _write(out_path, doc)
