# Changelog

## 1.3.0
- Website kept to the essentials: header and terminal fill one screen, the menu is grouped
  (image / style / tuning / more); install, keys and how-it-works moved to an organised README.
- `tools/set_default_image.py` sets the image the website opens with (file or web address).
- Website (`docs/index.html`, free on GitHub Pages): drag, upload or paste an image and get the art in a
  terminal-style window. Runs entirely in the browser with a JavaScript port of the converter that gives
  identical output (checked by `tools/check_web.py` in CI).
- "Open in terminal" from the website: `gascii --install-link` registers a `gascii://` link handler
  (Windows, macOS, Linux; no admin rights). Links are parsed strictly and can't read local files or write anything.
- `v` pastes an image from the clipboard in the terminal app.
- Fix: the website no longer breaks (showing its code as text) when opened through tools that inject
  a script, such as VS Code Live Server; `tools/check_web.py` now tests for this.

## 1.2.0
- Pictures always fit in the window (no scrolling); the screen is redrawn in place.
- Colour is on automatically when the terminal supports it; `-m` for black and white.
- Colour now works in Windows cmd (virtual terminal mode switched on properly).
- 256-colour fallback for terminals without true colour (e.g. macOS Terminal).
- Load images from web addresses and pasted `data:` image links.
- Drag or paste an image straight at the menu prompt.
- `file://` paths on Windows, PowerShell's `& '...'` drag-and-drop format, HEIC support via `pillow-heif`.
- Compact one-line menu that adapts to the window width; `h` for help.
- PyPI publishing and standalone Windows/macOS/Linux programs via GitHub Actions.

## 1.1.0
- Shape-matching converter: each character is chosen by its measured ink layout.
- Floyd–Steinberg dithering; full-brightness colour (fixes dark mid-tones).
- Photo style (`-p`): per-cell background + ink colours by least squares.
- Never shrinks a picture to a few columns in short terminals.
- Quality scoring tool (`tools/evaluate.py`).

## 1.0.0
- First version: brightness → character ramp, colour mode, menu, save to txt/png/html.
