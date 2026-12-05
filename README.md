# glitch-ascii

[![PyPI](https://img.shields.io/pypi/v/glitch-ascii)](https://pypi.org/project/glitch-ascii/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://pypi.org/project/glitch-ascii/)
[![tests](https://github.com/Prakash-code-k/glitch-ascii/actions/workflows/tests.yml/badge.svg)](https://github.com/Prakash-code-k/glitch-ascii/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/Prakash-code-k/glitch-ascii/blob/main/LICENSE)

Turn any image into ASCII art, in your terminal or in your browser. Drag a picture in, paste its path or web address, or pick it from a file browser.

**Try it in your browser, nothing to install: <https://prakash-code-k.github.io/glitch-ascii/>**

![Demo: a photo shown as mono ASCII, colour ASCII and photo-style ASCII](https://raw.githubusercontent.com/Prakash-code-k/glitch-ascii/main/docs/demo.png)
<sub>Demo photo: NASA, public domain.</sub>

**Contents:** [Install](#install) · [Use](#use) · [Keys](#keys) · [Website](#website) · [Open from the website](#open-images-from-the-website-in-your-terminal) · [Options](#command-line-options) · [How it works](#how-it-works) · [Development](#development)

---

## Install

| You have | Run |
|---|---|
| Python 3.10+ (recommended) | `pipx install glitch-ascii` |
| [uv](https://docs.astral.sh/uv/) | `uv tool install glitch-ascii`, or try it once with `uvx glitch-ascii photo.jpg` |
| No Python | Download `gascii` for Windows, macOS or Linux from the [Releases page](https://github.com/Prakash-code-k/glitch-ascii/releases) |

[pipx](https://pipx.pypa.io) puts the `gascii` command on your PATH automatically. To install pipx itself, run `python -m pip install --user pipx` then `python -m pipx ensurepath`, and reopen the terminal. Plain `pip install glitch-ascii` works too.

**Works in:** Windows Terminal, cmd, PowerShell, VS Code, macOS and Linux terminals.

## Use

```bash
gascii
```

Then do one of these:

- **Drag** an image file into the terminal window and press Enter.
- **Paste** a file path, or a web address (right-click an image online → "Copy image address").
- **Press Enter** to open a file browser.
- **Copy** an image anywhere, then press `v` to paste it.

Or give the image directly:

```bash
gascii photo.jpg                    # colour ASCII art, sized to fit the window
gascii photo.jpg -p                 # photo style: looks most like the photo
gascii https://example.com/cat.jpg  # straight from the web
gascii photo.jpg -m                 # black and white
gascii photo.jpg -w 160 -o art.png  # 160 characters wide, saved as a picture
```

The whole picture always fits in the window. For more detail, maximise the window or zoom out (`Ctrl` and `-`), then press `f`.

## Keys

The same keys work in the terminal app and on the website. In the terminal, type the key and press Enter; you can also drag or paste a new image at the `>` prompt at any time.

| Key | What it does |
|---|---|
| `u` / `n` | upload a new image: file browser / type or drag a path (website: `u` opens the picker) |
| `v` | paste an image you copied |
| `s` | save as `.txt`, `.ans` (colour text: show it with `type file.ans` or `cat file.ans`), `.png` or `.html`; on the website also copy the text |
| `c` | colour on/off |
| `p` | photo style: coloured backgrounds, looks most like the photo |
| `t` | character set: `classic`, `detailed`, `simple`, `blocks` |
| `+` / `-` | brighter / more contrast |
| `[` / `]` | less / more detail (website; in the terminal, zoom out and press `f`) |
| `w` / `f` | set the width / fit the picture to the window again |
| `d` | dithering on/off |
| `i` | light-theme terminal |
| `o` | open the image in your own terminal (website, after [`--install-link`](#open-images-from-the-website-in-your-terminal)) |
| `h` | help |
| `q` | quit (terminal) |

## Website

The [website](https://prakash-code-k.github.io/glitch-ascii/) is one page, `docs/index.html`, hosted free by GitHub Pages:

- **Load images:** drag and drop, upload (works on phones too), or paste an image or link with Ctrl+V.
- **Same engine:** the converter is ported to JavaScript and gives exactly the same characters and colours as the Python version. `tools/check_web.py` checks this on every push.
- **Private:** everything runs in your browser, and images are never uploaded.
- **Use it offline:** double-click `docs/index.html`, or run `python -m http.server -d docs` and open <http://localhost:8000>.
- **Change the image it opens with:** `python tools/set_default_image.py photo.jpg`. A file or a web address both work; only use an image you're allowed to publish.

## Open images from the website in your terminal

Websites can't start programs on your computer by themselves; browsers block that for safety. So this is opt-in. Run once:

```bash
gascii --install-link
```

After that, press `o` on the website (or click "open in terminal") and the image opens in a real terminal window with the same settings. Your browser asks "Open glitch-ascii?" first; tick "always allow" to skip it next time.

- **Uploaded images** travel through the clipboard; **web images** travel as their address. That means even images the browser isn't allowed to read open fine in the terminal.
- **Safe by design:** links can only name a web image (or the clipboard) and display settings, never local files or output paths. Anything else in a link is rejected or ignored.
- **Where it works:**
  - Windows: a per-user registry entry, no admin needed. Python from the Microsoft Store can't do this, so use python.org Python or `gascii.exe`.
  - macOS: a tiny helper app in `~/Applications`. The first time, allow it to control Terminal.
  - Linux: a desktop entry.
- **To remove it:** `gascii --uninstall-link`

## Command-line options

| Flag | Meaning |
|---|---|
| `-w, --width N` | width in characters (default: fit the window) |
| `-c` / `-m` | force colour / black and white (colour is automatic when the terminal supports it) |
| `-p, --photo` | photo style |
| `-t, --charset` | `classic`, `detailed`, `simple`, `blocks` |
| `-g, --gamma G` | contrast; lower is brighter (default 1.5) |
| `-i, --invert` | for light-background terminals |
| `--no-dither` | crisper but blotchier tones |
| `--aspect A` | character width/height of your font (default 0.5); lower it if pictures look too tall |
| `-o FILE` | save to a file and exit |
| `--no-menu` | print and exit |
| `--install-link` / `--uninstall-link` | set up / remove "open in terminal" from the website |

**Terminal notes:**

- **Windows:** if `gascii` isn't recognised, use `python -m glitch_ascii photo.jpg`, or install with pipx (it fixes PATH).
- **macOS:** Terminal shows 256 colours; iTerm2, Ghostty, WezTerm and VS Code show full colour.
- **iPhone HEIC photos:** `pipx inject glitch-ascii pillow-heif`.

## How it works

![How five characters put their ink on a 4×8 grid](https://raw.githubusercontent.com/Prakash-code-k/glitch-ascii/main/docs/how-it-works.png)

Each character is picked by its **shape**, not just its darkness.

1. **Measure the characters.** Every character was drawn in a monospace font and measured: where its ink falls on a 4×8 grid (above: brighter means more ink). The results live in `glyphs.py`; regenerate them with `tools/make_glyphs.py`, which updates the website too.
2. **Cut the image into cells**, one per character, each shrunk to the same 4×8 grid. Rows are halved because terminal cells are about twice as tall as they are wide.
3. **Set the tone.** Brightness is stretched to the full range, then passed through a gamma curve. In colour mode the strongest colour channel is used, so deep blues and reds don't vanish.
4. **Match shapes.** Each cell gets the character whose ink layout is closest, so edges become `/` `\` `|` `_`. This is one matrix multiplication over every cell and character (numpy).
5. **Dither.** Brightness a cell couldn't show is passed to its neighbours (Floyd–Steinberg).
6. **Colour.** Each character is printed at full brightness in its cell's hue, because the amount of ink already shows how bright it is.
7. **Photo style.** A least-squares fit picks, per cell, the character plus ink and background colours that best reproduce it.
8. **Terminal.** Colour support is switched on in the Windows console through its API, and 256-colour terminals get the nearest palette colours.

### Quality

`tools/evaluate.py` draws the output as a terminal would, blurs it like the eye does, and compares it with the original using SSIM (1.0 = identical; random characters ≈ 0.09). Average over 6 test photos at 120 columns:

| Version | Mono | Colour |
|---|---|---|
| v1.0 (brightness → fixed character ramp) | 0.46 | 0.62 |
| v1.1+ (shape matching + dithering) | **0.72** | **0.76** |
| photo style | | **0.98** |

## Use it as a library

```python
from glitch_ascii.converter import load_image, image_to_ascii, save

art = image_to_ascii(load_image("cat.jpg"), width=100, color=True)
print(art.to_text())
save(art, "cat_ascii.png")
```

## Development

```bash
git clone https://github.com/Prakash-code-k/glitch-ascii.git
cd glitch-ascii
pip install -e ".[dev]"
pytest                                    # the test suite
playwright install chromium
python tools/check_web.py                 # website == Python, in a real browser
python tools/evaluate.py photo.jpg --compare compare.png
```

| Path | What it is |
|---|---|
| `glitch_ascii/converter.py` | image → ASCII: shape matching, dithering, colour, saving |
| `glitch_ascii/cli.py` | command line and interactive menu |
| `glitch_ascii/term.py` | terminal colour support (Windows console, 256 colours) |
| `glitch_ascii/link.py` | `gascii://` links from the website |
| `glitch_ascii/glyphs.py` | measured ink layout of every character (generated) |
| `docs/index.html` | the website |
| `tools/` | glyph generator, quality scorer, website checker, default-image setter |
| `tests/` | pytest suite |

Releasing a new version and putting the website online are described in [PUBLISHING.md](https://github.com/Prakash-code-k/glitch-ascii/blob/main/PUBLISHING.md).

## License

[MIT](https://github.com/Prakash-code-k/glitch-ascii/blob/main/LICENSE) © Prakash Kumar. Images are processed on your own device (in the terminal app or in your browser) and never uploaded.