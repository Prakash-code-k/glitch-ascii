"""gascii:// links: let the glitch-ascii website hand an image to the terminal app.

    gascii --install-link     register the link handler for this user (no admin rights)
    gascii --uninstall-link   remove it

Links look like
    gascii://open?url=https%3A%2F%2Fexample.com%2Fcat.jpg&style=photo
    gascii://open?src=clipboard&style=colour&charset=detailed

Any website can make such a link, so it is parsed strictly: it may only name a web
image (or the clipboard) and display settings. It can never make gascii read local
files or write anything, and every other command-line argument is ignored.
"""
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

SCHEME = "gascii"
STYLES = ("mono", "colour", "color", "photo")
DESKTOP_FILE = "glitch-ascii-link.desktop"
MAC_APP_NAME = "glitch-ascii Link.app"
MAC_BUNDLE_ID = "io.github.prakash-code-k.glitch-ascii-link"
LSREGISTER = ("/System/Library/Frameworks/CoreServices.framework/Frameworks/"
              "LaunchServices.framework/Support/lsregister")


# ------------------------------------------------------------------ parsing
def parse_link(link: str) -> dict:
    """Validate a gascii:// link and return safe options. Raises ValueError."""
    link = (link or "").strip().strip("\"'")
    parts = urllib.parse.urlsplit(link)
    if parts.scheme.lower() != SCHEME:
        raise ValueError("That isn't a gascii:// link")
    try:
        q = urllib.parse.parse_qs(parts.query, max_num_fields=20)
    except ValueError as e:
        raise ValueError("That link has too many settings") from e

    def get(key):
        v = q.get(key)
        return v[0] if v else None

    opts = {"clipboard": False, "image": None}
    url, src = get("url"), get("src")
    if url:
        if not url.lower().startswith(("http://", "https://", "data:image/")):
            raise ValueError("Links can only open web images (http/https)")
        opts["image"] = url
    elif src == "clipboard":
        opts["clipboard"] = True
    else:
        raise ValueError("The link doesn't say which image to open")

    style = (get("style") or "colour").lower()
    if style not in STYLES:
        raise ValueError(f"Unknown style in link: {style!r}")
    opts["photo"], opts["mono"] = style == "photo", style == "mono"

    from .converter import CHARSETS, DEFAULT_GAMMA
    charset = get("charset") or "classic"
    if charset not in CHARSETS:
        raise ValueError(f"Unknown character set in link: {charset!r}")
    opts["charset"] = charset
    try:
        gamma = float(get("gamma") or DEFAULT_GAMMA)
    except ValueError as e:
        raise ValueError("Bad brightness value in link") from e
    if not 0.3 <= gamma <= 4.0:
        raise ValueError("Brightness value in link is out of range")
    opts["gamma"] = gamma
    opts["dither"] = get("dither") != "0"
    opts["invert"] = get("invert") == "1"
    return opts


# ------------------------------------------------------------ installation
def handler_argv():
    """How the operating system should start gascii for a link."""
    if getattr(sys, "frozen", False):                    # standalone executable
        return [sys.executable]
    return [sys.executable, "-m", "glitch_ascii"]


def install() -> str:
    if os.name == "nt":
        return _install_windows()
    if sys.platform == "darwin":
        return _install_mac()
    return _install_linux()


def uninstall() -> str:
    if os.name == "nt":
        return _uninstall_windows()
    if sys.platform == "darwin":
        return _uninstall_mac()
    return _uninstall_linux()


DONE = ("Links from the glitch-ascii website will now open here. Your browser asks "
        "\"Open glitch-ascii?\" the first time; tick \"always allow\" to skip it.")


# Windows: a per-user URL protocol in the registry (HKEY_CURRENT_USER, no admin)
_WIN_KEY = r"Software\Classes\gascii"


def windows_command() -> str:
    return subprocess.list2cmdline(handler_argv() + ["--from-link"]) + ' "%1"'


def _install_windows():
    if "WindowsApps" in sys.executable:
        raise OSError("Python from the Microsoft Store keeps registry changes private, so browsers "
                      "wouldn't see the link. Install Python from python.org (then pipx install "
                      "glitch-ascii again), or use gascii.exe from the GitHub Releases page.")
    import winreg
    root = winreg.HKEY_CURRENT_USER
    with winreg.CreateKey(root, _WIN_KEY) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:glitch-ascii")
        winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(root, _WIN_KEY + r"\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, windows_command())
    return DONE


def _uninstall_windows():
    import winreg
    removed = False
    for sub in (r"\shell\open\command", r"\shell\open", r"\shell", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _WIN_KEY + sub)
            removed = True
        except FileNotFoundError:
            pass
    return "Removed the gascii:// link handler." if removed else "The link handler wasn't installed."


# Linux: a hidden .desktop entry that runs gascii in your terminal
def _desktop_quote(arg: str) -> str:
    """Quote one Exec= argument as the Desktop Entry spec requires."""
    if arg and not any(c in arg for c in " \t\n\"'\\><~|&;$*?#()`="):
        return arg.replace("%", "%%")
    q = "".join("\\" + c if c in '"`$\\' else c for c in arg)    # quoting rule
    q = q.replace("\\", "\\\\")                                   # string escape rule
    return '"' + q.replace("%", "%%") + '"'


def desktop_entry() -> str:
    exec_line = " ".join(_desktop_quote(a) for a in handler_argv()) + " --from-link %u"
    return ("[Desktop Entry]\n"
            "Type=Application\n"
            "Name=glitch-ascii\n"
            "Comment=Opens gascii:// links from the glitch-ascii website in a terminal\n"
            f"Exec={exec_line}\n"
            "Terminal=true\n"
            "NoDisplay=true\n"
            f"MimeType=x-scheme-handler/{SCHEME};\n")


def _xdg_dirs():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return data / "applications", config / "mimeapps.list"


def _set_default(mimeapps: Path, value):
    """Set (or with value=None remove) our entry in mimeapps.list."""
    key = f"x-scheme-handler/{SCHEME}"
    lines = mimeapps.read_text(encoding="utf-8").splitlines() if mimeapps.exists() else []
    lines = [l for l in lines if not l.startswith(key + "=")]
    if value:
        if "[Default Applications]" not in lines:
            lines += ["[Default Applications]"]
        lines.insert(lines.index("[Default Applications]") + 1, f"{key}={value}")
    mimeapps.parent.mkdir(parents=True, exist_ok=True)
    mimeapps.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _install_linux():
    apps, mimeapps = _xdg_dirs()
    apps.mkdir(parents=True, exist_ok=True)
    (apps / DESKTOP_FILE).write_text(desktop_entry(), encoding="utf-8")
    if shutil.which("xdg-mime"):
        subprocess.run(["xdg-mime", "default", DESKTOP_FILE, f"x-scheme-handler/{SCHEME}"],
                       check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _set_default(mimeapps, DESKTOP_FILE)          # make sure, even without xdg-utils
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(apps)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return DONE


def _uninstall_linux():
    apps, mimeapps = _xdg_dirs()
    entry = apps / DESKTOP_FILE
    existed = entry.exists()
    entry.unlink(missing_ok=True)
    if mimeapps.exists():
        _set_default(mimeapps, None)
    return "Removed the gascii:// link handler." if existed else "The link handler wasn't installed."


# macOS: a tiny AppleScript app that receives the link and opens Terminal
def _applescript_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def mac_script() -> str:
    cmd = " ".join(shlex.quote(a) for a in handler_argv()) + " --from-link "
    return ("on open location theURL\n"
            f"\tset theCommand to {_applescript_str(cmd)} & quoted form of theURL\n"
            "\ttell application \"Terminal\"\n"
            "\t\tactivate\n"
            "\t\tdo script theCommand\n"
            "\tend tell\n"
            "end open location\n")


def _mac_app() -> Path:
    return Path.home() / "Applications" / MAC_APP_NAME


def _install_mac():
    app = _mac_app()
    app.parent.mkdir(parents=True, exist_ok=True)
    if app.exists():
        shutil.rmtree(app)
    with tempfile.NamedTemporaryFile("w", suffix=".applescript", delete=False, encoding="utf-8") as f:
        f.write(mac_script())
        script_path = f.name
    try:
        subprocess.run(["osacompile", "-o", str(app), script_path], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    finally:
        os.unlink(script_path)
    plist_path = app / "Contents" / "Info.plist"
    with open(plist_path, "rb") as f:
        info = plistlib.load(f)
    info.update({"CFBundleIdentifier": MAC_BUNDLE_ID, "CFBundleName": "glitch-ascii Link",
                 "CFBundleURLTypes": [{"CFBundleURLName": "glitch-ascii link",
                                       "CFBundleURLSchemes": [SCHEME]}]})
    with open(plist_path, "wb") as f:
        plistlib.dump(info, f)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)      # re-seal after editing
    subprocess.run([LSREGISTER, "-f", str(app)], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return DONE + " The first time, macOS also asks to let it control Terminal: click OK."


def _uninstall_mac():
    app = _mac_app()
    if not app.exists():
        return "The link handler wasn't installed."
    subprocess.run([LSREGISTER, "-u", str(app)], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    shutil.rmtree(app)
    return "Removed the gascii:// link handler."
