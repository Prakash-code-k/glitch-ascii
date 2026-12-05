import base64
import sys
import io
import os
import re
from collections import Counter

import numpy as np
import pytest
from PIL import Image, ImageDraw

from glitch_ascii import cli, term
from glitch_ascii import converter as conv
from glitch_ascii.converter import (CHARSETS, _glyph_matrix, clean_path, fit_width,
                                    image_to_ascii, load_image, resolve_charset,
                                    rgb_to_256, rows_for, save)


@pytest.fixture
def scene(tmp_path):
    """White canvas, red circle, dark-blue box: bright, mid and dark areas."""
    img = Image.new("RGB", (400, 300), "white")
    d = ImageDraw.Draw(img)
    d.ellipse((100, 50, 300, 250), fill=(200, 40, 40))
    d.rectangle((0, 200, 120, 299), fill=(0, 0, 150))
    path = tmp_path / "scene.png"
    img.save(path)
    return str(path)


def ink(ch, charset="classic"):
    chars = resolve_charset(charset)
    return _glyph_matrix(chars).mean(1)[chars.index(ch)]


# ------------------------------------------------------------- sizing
def test_output_size_keeps_proportions(scene):
    art = image_to_ascii(load_image(scene), width=80)
    assert (art.cols, art.rows) == (80, 30)      # 300/400 * 80 * 0.5
    assert rows_for(400, 300, 80, aspect=0.45) == 27


def test_fit_width():
    assert fit_width(1000, 1000, max_cols=200, max_rows=20) == 40
    assert fit_width(1000, 100, max_cols=80, max_rows=50) == 80


@pytest.mark.parametrize("term, expected", [
    ((120, 30), 36),     # default Windows cmd window: whole portrait fits, no scrolling
    ((80, 24), 28),
    ((300, 120), 156),   # big window: bigger picture
    ((120, 11), 24),     # tiny panel: never shrink below 24 columns (status line explains)
])
def test_auto_width_fits_window(term, expected):
    w = cli.auto_width(365, 547, *term)
    assert w == expected
    if w > cli.MIN_AUTO_WIDTH:                       # fits: picture + status + menu + prompt
        assert rows_for(365, 547, w) + 3 <= term[1]


def test_auto_width_landscape_uses_full_width():
    assert cli.auto_width(1920, 1080, 120, 30) == 96   # limited by height (27 rows)
    assert cli.auto_width(1920, 1080, 100, 60) == 99   # limited by width


# ------------------------------------------------------- tone + shape
def test_bright_areas_get_more_ink_and_invert_flips(scene):
    img = load_image(scene)
    normal, light = image_to_ascii(img, 40), image_to_ascii(img, 40, invert=True)
    white, blue = (0, 39), (normal.rows - 1, 1)
    assert ink(normal.lines[white[0]][white[1]]) > ink(normal.lines[blue[0]][blue[1]])
    assert ink(light.lines[white[0]][white[1]]) < ink(light.lines[blue[0]][blue[1]])


@pytest.mark.parametrize("line, want, avoid", [
    ((0, 800, 400, 0), "/", "\\"),       # same slope as "/" inside a 1:2 cell
    ((0, 0, 400, 800), "\\", "/"),
    ((205, 0, 205, 800), "|", "-"),     # (a line exactly ON a cell boundary shows as faint marks)
])
def test_characters_follow_edge_direction(line, want, avoid):
    """Shape matching: a thin bright line is drawn with the character of the same slope."""
    img = Image.new("RGB", (400, 800), "black")
    ImageDraw.Draw(img).line(line, fill="white", width=3)
    art = image_to_ascii(img, 40, dither=False)
    used = Counter(ch for row in art.lines for ch in row if ch != " ")
    assert used.most_common(1)[0][0] == want
    assert used[avoid] == 0


def test_shallow_diagonal_uses_low_then_high_marks():
    """A 45-degree line is shallow in a tall cell: drawn as a low mark then a high one."""
    img = Image.new("RGB", (400, 400), "black")
    ImageDraw.Draw(img).line((0, 400, 400, 0), fill="white", width=2)
    art = image_to_ascii(img, 60, dither=False)
    assert sum(row.count(",'") for row in art.lines) > 20


def test_flat_image_is_uniform(tmp_path):
    art = image_to_ascii(Image.new("RGB", (100, 100), (255, 255, 255)), 20)
    assert len({ch for line in art.lines for ch in line}) == 1


# --------------------------------------------------------------- colour
def test_colour_keeps_dark_saturated_colours_visible(scene):
    art = image_to_ascii(load_image(scene), 40, color=True)
    y, x = art.rows - 1, 2                          # inside the dark-blue box
    assert art.lines[y][x] != " "
    r, g, b = art.fg[y, x]
    assert b > 200 and r < 60 and g < 60            # shown at full brightness, still blue


def test_colour_is_full_brightness(scene):
    art = image_to_ascii(load_image(scene), 40, color=True)
    visible = [art.fg[y, x].max() for y in range(art.rows) for x in range(art.cols)
               if art.lines[y][x] != " "]
    assert min(visible) >= 250


def test_photo_style_reproduces_flat_colour():
    art = image_to_ascii(Image.new("RGB", (80, 80), (200, 30, 90)), 10, photo=True)
    assert art.bg is not None and art.fg is not None
    assert set("".join(art.lines)) == {" "}
    assert np.abs(art.bg.astype(int) - (200, 30, 90)).max() <= 1


def _decode(text):
    """Minimal ANSI decoder: returns plain lines and per-character colours."""
    lines, colours = [], []
    for row in text.split("\n"):
        fg, chars, cols, pos = None, [], [], 0
        for m in re.finditer(r"\x1b\[([0-9;]*)m", row + "\x1b[m"):
            for ch in row[pos:m.start()]:
                chars.append(ch)
                cols.append(fg)
            c = [int(v) for v in m.group(1).split(";") if v]
            fg = tuple(c[2:5]) if c[:1] == [38] else None
            pos = m.end()
        lines.append("".join(chars))
        colours.append(cols)
    return lines, colours


def test_ansi_output_decodes_to_the_same_art(scene):
    art = image_to_ascii(load_image(scene), 40, color=True)
    lines, colours = _decode(art.to_text())
    assert lines == art.lines
    for y, line in enumerate(art.lines):
        for x, ch in enumerate(line):
            if ch != " ":
                assert colours[y][x] == tuple(int(v) for v in art.fg[y, x])
    assert "\x1b[" not in art.to_text(color=False)


# ---------------------------------------------------------------- input
def test_transparent_png_becomes_black(tmp_path):
    p = tmp_path / "clear.png"
    Image.new("RGBA", (10, 10), (255, 255, 255, 0)).save(p)
    art = image_to_ascii(load_image(str(p)), 10)
    assert set("".join(art.lines)) == {" "}


@pytest.mark.parametrize("raw, expected", [
    ('"/tmp/my pic.png"', "/tmp/my pic.png"),
    ("'/tmp/a.png'", "/tmp/a.png"),
])
def test_clean_path_handles_quotes_and_drag_drop(raw, expected):
    assert clean_path(raw) == expected


@pytest.mark.skipif(os.name == "nt", reason="backslash is a path separator on Windows")
def test_clean_path_handles_escaped_spaces():
    assert clean_path(r"/tmp/my\ pic.png") == "/tmp/my pic.png"


def test_load_image_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_image(str(tmp_path / "missing.png"))
    with pytest.raises(IsADirectoryError):
        load_image(str(tmp_path))
    bad = tmp_path / "notes.png"
    bad.write_text("not an image")
    with pytest.raises(ValueError):
        load_image(str(bad))


def test_charsets():
    for name in CHARSETS:
        assert resolve_charset(name)[0] == " " or " " in resolve_charset(name)
    assert resolve_charset("standard") == CHARSETS["classic"]
    assert resolve_charset("#.") .startswith(" ")    # custom sets get a space added
    with pytest.raises(ValueError):
        resolve_charset("€")


# --------------------------------------------------------------- saving
@pytest.mark.parametrize("ext", [".txt", ".ans", ".png", ".html"])
@pytest.mark.parametrize("mode", [{}, {"color": True}, {"photo": True}])
def test_save_formats(scene, tmp_path, ext, mode):
    art = image_to_ascii(load_image(scene), 30, **mode)
    out = save(art, str(tmp_path / f"art{ext}"))
    assert os.path.getsize(out) > 0
    text = open(out, encoding="utf-8").read() if ext != ".png" else ""
    if ext == ".txt":
        assert "\x1b[" not in text
    if ext == ".ans" and mode:
        assert "\x1b[38;2;" in text
    if ext == ".png":
        assert Image.open(out).size[0] > 300


def test_save_rejects_unknown_format(scene, tmp_path):
    with pytest.raises(ValueError):
        save(image_to_ascii(load_image(scene), 30), str(tmp_path / "art.pdf"))


# ------------------------------------------------------------------ CLI
def feed(monkeypatch, *answers):
    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda _="": next(it))


def test_cli_print_only(scene, capsys):
    assert cli.main([scene, "-w", "40", "--no-menu"]) == 0
    out = capsys.readouterr().out
    assert "scene.png · 40x15 · mono" in out      # output isn't a terminal: plain text
    assert "\x1b[" not in out


def test_cli_colour_forced_when_piped(scene, capsys):
    assert cli.main([scene, "-w", "40", "-c", "--no-menu"]) == 0
    assert "\x1b[38;2;" in capsys.readouterr().out


def test_cli_mono_conflicts():
    with pytest.raises(SystemExit):
        cli.main(["x.png", "-m", "-p", "--no-menu"])


def test_cli_fits_the_window(scene, monkeypatch, capsys):
    monkeypatch.setattr(cli.shutil, "get_terminal_size", lambda fallback=None: os.terminal_size((120, 30)))
    assert cli.main([scene, "--no-menu"]) == 0
    out = capsys.readouterr().out
    art_lines = [l for l in out.splitlines() if "·" not in l]
    assert len(art_lines) <= 28 and "too small" not in out


def test_cli_tiny_window_explains(scene, monkeypatch, capsys):
    monkeypatch.setattr(cli.shutil, "get_terminal_size", lambda fallback=None: os.terminal_size((120, 8)))
    assert cli.main([scene, "--no-menu"]) == 0
    assert "window too small" in capsys.readouterr().out


def test_cli_output_flag(scene, tmp_path):
    out = tmp_path / "art.png"
    assert cli.main([scene, "-w", "40", "-p", "-o", str(out)]) == 0
    assert out.exists()


def test_cli_missing_file_fails(tmp_path):
    assert cli.main([str(tmp_path / "nope.jpg"), "--no-menu"]) == 1


@pytest.mark.parametrize("bad", [["-w", "0"], ["-g", "0"], ["--aspect", "9"]])
def test_cli_rejects_bad_numbers(scene, bad):
    with pytest.raises(SystemExit):
        cli.main([scene, "--no-menu", *bad])


def test_menu_everything(scene, tmp_path, monkeypatch, capsys):
    out = tmp_path / "saved"
    feed(monkeypatch,
         "s", "3", str(out),             # save as png (extension added)
         "n", str(tmp_path / "x.jpg"),   # bad path: error, keep going
         "c", "p", "+", "p", "-", "-", "d", "i",
         "w", "50", "t", "3", "f",
         "q")
    assert cli.main([scene, "-w", "40"]) == 0
    assert (tmp_path / "saved.png").exists()
    text = capsys.readouterr().out
    assert "No file found" in text
    assert "· photo" in text and "brightness is for the ascii styles" in text.lower()
    assert "50x" in text and "simple" in text and "no dither" in text and "light theme" in text


def test_menu_upload_falls_back_to_typed_path(scene, monkeypatch, capsys):
    monkeypatch.setattr(cli, "pick_file_dialog", lambda: None)
    feed(monkeypatch, "u", scene, "q")
    assert cli.main([scene, "-w", "40"]) == 0
    assert "paste its path instead" in capsys.readouterr().out


def test_drag_and_drop_straight_into_menu(scene, tmp_path, monkeypatch, capsys):
    other = tmp_path / "other pic.png"
    Image.new("RGB", (50, 50), "white").save(other)
    feed(monkeypatch, f'"{other}"', "q")            # what dragging a file into cmd types
    assert cli.main([scene, "-w", "40"]) == 0
    assert "other pic.png · 40x20" in capsys.readouterr().out


def test_start_without_image_asks(scene, monkeypatch, capsys):
    feed(monkeypatch, scene, "q")
    assert cli.main([]) == 0
    assert "scene.png" in capsys.readouterr().out


@pytest.mark.parametrize("text, expected", [
    ("s", False), ("+", False), ("q", False), ("help", False),
    ('"C:\\Users\\me\\cat.jpg"', True), ("/home/me/cat.png", True), ("cat.jpeg", True),
    ("https://example.com/a.png", True), ("& 'C:\\a b.png'", True), ("~/Pictures/x.webp", True),
])
def test_menu_input_detection(text, expected):
    assert cli.looks_like_image_input(text) is expected


def test_menu_overwrite_needs_confirmation(scene, tmp_path, monkeypatch):
    out = tmp_path / "art.txt"
    out.write_text("keep me")
    feed(monkeypatch, "s", "1", str(out), "n", "q")
    cli.main([scene, "-w", "40"])
    assert out.read_text() == "keep me"


# ------------------------------------------------------ terminal colours
class FakeTTY:
    def __init__(self, tty=True):
        self.tty = tty

    def isatty(self):
        return self.tty


@pytest.mark.skipif(os.name == "nt", reason="Windows consoles are always true colour")
@pytest.mark.parametrize("env, expected", [
    ({"COLORTERM": "truecolor", "TERM": "xterm-256color"}, term.TRUECOLOR),
    ({"TERM_PROGRAM": "vscode"}, term.TRUECOLOR),
    ({"TERM_PROGRAM": "Apple_Terminal", "TERM": "xterm-256color"}, term.COLOR_256),
    ({"TERM": "xterm-256color"}, term.COLOR_256),
    ({"TERM": "dumb"}, term.NO_COLOR),
    ({"NO_COLOR": "1", "COLORTERM": "truecolor"}, term.NO_COLOR),
])
def test_color_depth_detection(env, expected):
    assert term.color_depth(FakeTTY(), env) == expected


def test_no_colour_when_piped_or_console_cant():
    assert term.color_depth(FakeTTY(False), {"COLORTERM": "truecolor"}) == term.NO_COLOR
    assert term.color_depth(FakeTTY(), {"COLORTERM": "truecolor"}, ansi_ok=False) == term.NO_COLOR


def test_rgb_to_256_palette():
    cube = [0, 95, 135, 175, 215, 255]
    assert rgb_to_256(np.array([cube[2], cube[4], cube[1]])) == 16 + 36 * 2 + 6 * 4 + 1
    assert rgb_to_256(np.array([128, 128, 128])) == 244         # grey ramp
    assert rgb_to_256(np.array([0, 0, 0])) == 16


def test_256_colour_output(scene):
    art = image_to_ascii(load_image(scene), 30, photo=True)
    text = art.to_text(depth=term.COLOR_256)
    assert "\x1b[38;5;" in text and "48;5;" in text and "38;2;" not in text


# ------------------------------------------------------------ web images
def _png_bytes(color=(255, 0, 0)):
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(buf, "PNG")
    return buf.getvalue()


def test_load_image_from_web_address(monkeypatch):
    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    seen = {}

    def fake_urlopen(req, timeout):
        seen["ua"] = req.get_header("User-agent")
        return Resp(_png_bytes())

    monkeypatch.setattr(conv.urllib.request, "urlopen", fake_urlopen)
    img = load_image("https://example.com/pics/red%20dot.png?size=large")
    assert img.size == (40, 30) and img.filename == "red dot.png"
    assert seen["ua"].startswith("glitch-ascii/")


def test_web_errors_are_friendly(monkeypatch):
    def boom(req, timeout):
        raise conv.urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(conv.urllib.request, "urlopen", boom)
    with pytest.raises(ValueError, match="404"):
        load_image("https://example.com/missing.png")


def test_load_image_from_data_uri():
    uri = "data:image/png;base64," + base64.b64encode(_png_bytes((0, 0, 255))).decode()
    img = load_image(uri)
    assert img.getpixel((5, 5)) == (0, 0, 255)


@pytest.mark.skipif(os.name == "nt", reason="POSIX file URL")
def test_file_url():
    assert clean_path("file:///tmp/my%20pic.png") == "/tmp/my pic.png"


@pytest.mark.skipif(os.name != "nt", reason="Windows file URL")
def test_file_url_windows():
    assert clean_path("file:///C:/Users/me/my%20pic.png") == "C:\\Users\\me\\my pic.png"


# ------------------------------------------------------ gascii:// links
from glitch_ascii import link as L


def _data_link(style="photo", **extra):
    from urllib.parse import urlencode
    uri = "data:image/png;base64," + base64.b64encode(_png_bytes((200, 120, 40))).decode()
    return "gascii://open?" + urlencode({"url": uri, "style": style, **extra})


def test_parse_link_reads_settings():
    o = L.parse_link("gascii://open?url=https%3A%2F%2Fexample.com%2Fa.jpg&style=photo&charset=detailed&gamma=1.2&dither=0&invert=1")
    assert o["image"] == "https://example.com/a.jpg" and o["photo"] and not o["mono"]
    assert o["charset"] == "detailed" and o["gamma"] == 1.2 and o["dither"] is False and o["invert"] is True
    c = L.parse_link('"gascii://open?src=clipboard"')            # quotes as Windows passes "%1"
    assert c["clipboard"] and c["image"] is None and c["charset"] == "classic" and c["dither"]


@pytest.mark.parametrize("bad", [
    "gascii://open?url=file:///etc/passwd", "gascii://open?url=C:%5CWindows%5Cwin.ini",
    "gascii://open?style=photo", "https://example.com/?url=https://x.png", "",
    "gascii://open?url=https://x.png&style=evil", "gascii://open?url=https://x.png&charset=nope",
    "gascii://open?url=https://x.png&gamma=99", "gascii://open?url=https://x.png&gamma=abc",
    "gascii://open?url=https://x.png&" + "&".join(f"k{i}=1" for i in range(30)),
])
def test_parse_link_rejects_anything_unsafe(bad):
    with pytest.raises(ValueError):
        L.parse_link(bad)


def test_desktop_quoting_follows_the_spec():
    assert L._desktop_quote("/usr/bin/python3") == "/usr/bin/python3"
    assert L._desktop_quote("/home/a b/py") == '"/home/a b/py"'
    assert L._desktop_quote('/x/$HOME"q') == '"/x/\\\\$HOME\\\\"q"'
    assert L._desktop_quote("/x/a\\b c") == '"/x/a\\\\\\\\b c"'
    assert L._desktop_quote("/x/100%") == "/x/100%%"


def test_linux_install_and_uninstall(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(L.shutil, "which", lambda name: None)      # no xdg-utils: we still work
    monkeypatch.setattr(L, "handler_argv", lambda: ["/opt/my env/bin/python", "-m", "glitch_ascii"])
    assert "will now open here" in L._install_linux()
    entry = (tmp_path / "data/applications" / L.DESKTOP_FILE).read_text()
    assert 'Exec="/opt/my env/bin/python" -m glitch_ascii --from-link %u' in entry
    assert "Terminal=true" in entry and "MimeType=x-scheme-handler/gascii;" in entry
    mime = (tmp_path / "config/mimeapps.list").read_text()
    assert "x-scheme-handler/gascii=glitch-ascii-link.desktop" in mime
    L._install_linux()                                               # twice: still one entry
    assert (tmp_path / "config/mimeapps.list").read_text().count("x-scheme-handler/gascii=") == 1
    assert "Removed" in L._uninstall_linux()
    assert not (tmp_path / "data/applications" / L.DESKTOP_FILE).exists()
    assert "gascii" not in (tmp_path / "config/mimeapps.list").read_text()
    assert "wasn't installed" in L._uninstall_linux()


class FakeWinreg:
    """Just enough of the winreg module to see what would be written."""
    HKEY_CURRENT_USER, REG_SZ = "HKCU", 1

    def __init__(self):
        self.keys = {}

    def CreateKey(self, root, path):
        self.keys.setdefault(path, {})
        reg = self

        class K:
            def __enter__(s):
                return path

            def __exit__(s, *a):
                return False
        return K()

    def SetValueEx(self, key, name, reserved, kind, value):
        self.keys[key][name] = value

    def DeleteKey(self, root, path):
        if path not in self.keys:
            raise FileNotFoundError(path)
        del self.keys[path]


def test_windows_registry_entries(monkeypatch):
    fake = FakeWinreg()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(L.sys, "executable", r"C:\Users\Me\pipx\venvs\glitch-ascii\Scripts\python.exe")
    monkeypatch.setattr(L, "handler_argv", lambda: [r"C:\Program Files\Py\python.exe", "-m", "glitch_ascii"])
    L._install_windows()
    assert fake.keys[r"Software\Classes\gascii"] == {"": "URL:glitch-ascii", "URL Protocol": ""}
    assert fake.keys[r"Software\Classes\gascii\shell\open\command"][""] == \
        '"C:\\Program Files\\Py\\python.exe" -m glitch_ascii --from-link "%1"'
    assert "Removed" in L._uninstall_windows()
    assert fake.keys == {}


def test_windows_store_python_is_refused(monkeypatch):
    monkeypatch.setitem(sys.modules, "winreg", FakeWinreg())
    monkeypatch.setattr(L.sys, "executable", r"C:\Users\Me\AppData\Local\Microsoft\WindowsApps\python.exe")
    with pytest.raises(OSError, match="Microsoft Store"):
        L._install_windows()


def test_mac_app_is_built_and_registered(tmp_path, monkeypatch):
    import plistlib
    monkeypatch.setattr(L.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(L, "handler_argv", lambda: ["/Users/me/.local/pipx/venvs/glitch ascii/bin/python", "-m", "glitch_ascii"])
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "osacompile":                  # what osacompile would create
            contents = L.Path(cmd[2]) / "Contents"
            contents.mkdir(parents=True)
            with open(contents / "Info.plist", "wb") as f:
                plistlib.dump({"CFBundleExecutable": "applet"}, f)
            calls.append(("script", open(cmd[3]).read()))
    monkeypatch.setattr(L.subprocess, "run", fake_run)
    assert "control Terminal" in L._install_mac()
    app = tmp_path / "Applications" / L.MAC_APP_NAME
    with open(app / "Contents" / "Info.plist", "rb") as f:
        info = plistlib.load(f)
    assert info["CFBundleURLTypes"][0]["CFBundleURLSchemes"] == ["gascii"]
    assert info["CFBundleIdentifier"] == L.MAC_BUNDLE_ID and info["CFBundleExecutable"] == "applet"
    script = next(c[1] for c in calls if c[0] == "script")
    assert "on open location theURL" in script and "quoted form of theURL" in script
    assert "'/Users/me/.local/pipx/venvs/glitch ascii/bin/python' -m glitch_ascii --from-link " in script
    assert any(c[0] == "codesign" for c in calls) and any(c[0] == L.LSREGISTER for c in calls)
    assert "Removed" in L._uninstall_mac() and not app.exists()


def test_cli_from_link_shows_the_image(monkeypatch, capsys):
    feed(monkeypatch, "q")
    assert cli.main(["--from-link", _data_link("photo")]) == 0
    assert "pasted-image" in capsys.readouterr().out


def test_cli_from_link_rejects_and_ignores_smuggled_args(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_hold", lambda: None)
    assert cli.main(["--from-link", "gascii://open?url=file:///etc/passwd"]) == 2
    out = tmp_path / "pwned.png"
    feed(monkeypatch, "q")
    cli.main(["--from-link", _data_link(), "-o", str(out), "--no-menu"])
    assert not out.exists()


def test_cli_install_link_flag(monkeypatch, capsys):
    monkeypatch.setattr(L, "install", lambda: "installed!")
    assert cli.main(["--install-link"]) == 0
    assert "installed!" in capsys.readouterr().out


# ------------------------------------------------------------- clipboard
def test_paste_key_loads_clipboard_image(scene, monkeypatch, capsys):
    img = Image.new("RGB", (60, 40), "white")
    monkeypatch.setattr(cli, "load_clipboard_image", lambda: conv._finish(img, "clipboard image"))
    feed(monkeypatch, "v", "q")
    assert cli.main([scene, "-w", "40"]) == 0
    assert "clipboard image · 40x13" in capsys.readouterr().out


def test_load_clipboard_image_variants(tmp_path, monkeypatch):
    from PIL import ImageGrab
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: Image.new("RGBA", (8, 8), (255, 0, 0, 255)))
    assert conv.load_clipboard_image().getpixel((1, 1)) == (255, 0, 0)
    f = tmp_path / "copied.png"
    Image.new("RGB", (9, 9), "blue").save(f)
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: [str(f)])    # files copied in Explorer
    assert conv.load_clipboard_image().size == (9, 9)
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: None)
    with pytest.raises(ValueError, match="no image on the clipboard"):
        conv.load_clipboard_image()

    def broken():
        raise NotImplementedError
    monkeypatch.setattr(ImageGrab, "grabclipboard", broken)
    with pytest.raises(ValueError, match="Couldn't read the clipboard"):
        conv.load_clipboard_image()
