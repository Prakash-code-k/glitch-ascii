"""Command-line interface: show an image as ASCII art, then an interactive menu."""
import argparse
import os
import shutil
import subprocess
import sys

from . import __version__
from . import link
from .converter import (CHARSET_ALIASES, CHARSETS, DEFAULT_ASPECT, DEFAULT_GAMMA,
                        SAVE_FORMATS, fit_width, image_to_ascii, is_url, load_clipboard_image,
                        load_image, save)
from .term import NO_COLOR, TRUECOLOR, color_depth, enable_windows_ansi, setup_streams

IMAGE_TYPES = [("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff *.heic"),
               ("All files", "*.*")]
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic", ".heif", ".ico")

MIN_AUTO_WIDTH = 24      # below this a picture is unrecognisable, so we'd rather scroll
CLEAR = "\x1b[H\x1b[2J"  # cursor home + clear screen

START_PROMPT = "Drag an image here, paste its path or web address, or press Enter to browse: "


def pick_file_dialog():
    """Open the system's file picker. Returns a path, '' if cancelled, None if unavailable."""
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            path = filedialog.askopenfilename(title="Choose an image", filetypes=IMAGE_TYPES)
        finally:
            root.destroy()
        return path or ""
    except Exception:  # no tkinter, or no display (e.g. over SSH)
        return None


def auto_width(img_w, img_h, term_cols, term_rows, aspect=DEFAULT_ASPECT, reserve=3):
    """Width that fits the whole picture in the window, leaving `reserve` lines for
    the status line and menu, but never below MIN_AUTO_WIDTH."""
    usable_cols = max(10, term_cols - 1)
    usable_rows = max(3, term_rows - reserve)
    fit = fit_width(img_w, img_h, usable_cols, usable_rows, aspect)
    return max(fit, min(MIN_AUTO_WIDTH, usable_cols))


def looks_like_image_input(text):
    """Is this menu input a dragged/pasted path or web address rather than a command?"""
    t = text.strip().strip("\"'")
    if len(t) < 3:
        return False
    return (is_url(text) or t.lower().startswith("file:") or t.startswith(("~", "/", "\\", "& "))
            or (len(t) > 2 and t[1] == ":") or "/" in t or "\\" in t
            or t.lower().endswith(IMAGE_EXTS))


class Style:
    """Menu colours; off when the terminal can't show colour."""

    def __init__(self, enabled):
        on = lambda code: code if enabled else ""
        self.cyan, self.green, self.red = on("\x1b[36m"), on("\x1b[32m"), on("\x1b[31m")
        self.yellow, self.dim, self.bold, self.reset = (on("\x1b[33m"), on("\x1b[2m"),
                                                         on("\x1b[1m"), on("\x1b[0m"))


MENU_ITEMS = [("s", "save"), ("n", "new"), ("u", "upload"), ("v", "paste"), ("w", "width"), ("f", "fit"),
              ("c", "colour"), ("p", "photo"), ("t", "chars"), ("+/-", "light"),
              ("h", "help"), ("q", "quit")]

HELP = """\
  Load an image: drag a file into this window, paste a path or a web address (https://...),
  or type n (type a path) / u (open a file picker) / v (paste an image you copied).
  s  save as .txt, .ans (colour text), .png or .html      w  set width (or 'auto')
  f  fit the picture to the window again (after resizing or zooming the terminal)
  c  colour on/off     p  photo style (coloured backgrounds, looks most like the photo)
  t  character set     +  brighter     -  more contrast     d  dithering on/off
  i  light-theme terminal      h  this help      q  quit
  Want more detail? Make the window bigger or zoom out (Ctrl and -), then press f.
  Open images from the glitch-ascii website here: run  gascii --install-link  once."""


class App:
    def __init__(self, args, depth, ansi_ok, interactive):
        self.depth = depth
        self.ansi_ok = ansi_ok
        self.interactive = interactive
        self.s = Style(ansi_ok and depth > 0)
        self.auto = args.width is None
        self.width = args.width
        self.charset = CHARSET_ALIASES.get(args.charset, args.charset)
        self.photo = args.photo
        self.color = (depth > 0 and not args.mono) or args.color or args.photo
        self.invert = args.invert
        self.gamma = args.gamma
        self.aspect = args.aspect
        self.dither = not args.no_dither
        self.img = None
        self.art = None

    # ------------------------------------------------------------ helpers
    def ask(self, prompt):
        try:
            return input(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            return None

    def ok(self, msg):
        print(f"{self.s.green}OK  {msg}{self.s.reset}")

    def err(self, msg):
        print(f"{self.s.red}!   {msg}{self.s.reset}")

    def tip(self, msg):
        print(f"{self.s.dim}{msg}{self.s.reset}")

    @staticmethod
    def _term():
        size = shutil.get_terminal_size((120, 40))
        return size.columns, size.lines

    def _fit(self):
        reserve = 3 if self.interactive else 2
        self.width = auto_width(*self.img.size, *self._term(), self.aspect, reserve)

    # ------------------------------------------------------------ actions
    def open(self, raw_path):
        if is_url(raw_path):
            print("  Downloading..." if not raw_path.strip().lower().startswith("data:") else "  Reading pasted image...")
        try:
            img = load_image(raw_path)
        except (OSError, ValueError) as e:
            self.err(e)
            return False
        return self._show(img)

    def open_clipboard(self):
        try:
            img = load_clipboard_image()
        except (OSError, ValueError) as e:
            self.err(e)
            return False
        return self._show(img)

    def _show(self, img):
        self.img = img
        if self.auto:
            self._fit()
        self.render()
        return True

    def render(self):
        self.art = image_to_ascii(self.img, self.width, self.charset, self.color,
                                  self.invert, self.photo, self.gamma, self.aspect, self.dither)
        cols, lines = self._term()
        if self.interactive and self.ansi_ok:
            sys.stdout.write(CLEAR)
        print(self.art.to_text(color=self.color, depth=self.depth or TRUECOLOR))

        name = os.path.basename(self.img.filename)
        if len(name) > 28:
            name = name[:12] + "..." + name[-13:]
        mode = "photo" if self.photo else ("colour" if self.color else "mono")
        bits = [name, f"{self.art.cols}x{self.art.rows}", mode]
        if not self.photo and self.gamma != DEFAULT_GAMMA:
            bits.append(f"brightness {self.gamma:.2f}")
        if self.charset != "classic":
            bits.append(self.charset)
        if not self.dither:
            bits.append("no dither")
        if self.invert and not self.photo:
            bits.append("light theme")
        status = " · ".join(bits)
        reserve = 3 if self.interactive else 2
        if self.art.rows + reserve > lines:
            status += " · window too small: maximise or zoom out (Ctrl -), then press f"
        elif self.art.cols > cols - 1:
            status += " · wider than window: press f"
        elif self.auto and self.art.cols < 0.6 * cols and self.art.rows + reserve >= lines - 1:
            status += " · more detail: zoom out (Ctrl -) or maximise, then f"
        print(f"{self.s.cyan}{status[:max(20, cols - 1)]}{self.s.reset}")

    def save_to(self, path, confirm_overwrite=True):
        if not os.path.splitext(path)[1]:
            path += ".txt"
        if confirm_overwrite and os.path.exists(path):
            ans = self.ask(f"  {path} exists. Overwrite? [y/N]: ")
            if (ans or "").strip().lower() != "y":
                print("  Not saved.")
                return False
        try:
            self.ok(f"Saved to {save(self.art, path)}")
            return True
        except (OSError, ValueError) as e:
            self.err(e)
            return False

    def save_interactive(self):
        base = os.path.splitext(os.path.basename(self.img.filename))[0] or "image"
        base = "".join(c if c.isalnum() or c in "-_ ." else "_" for c in base)[:60] + "_ascii"
        choice = self.ask("  Save as  1 txt   2 ans (colour text)   3 png   4 html  [3]: ")
        if choice is None:
            return
        fmts = {"": ".png", "1": ".txt", "2": ".ans", "3": ".png", "4": ".html",
                "txt": ".txt", "ans": ".ans", "png": ".png", "html": ".html"}
        ext = fmts.get(choice.strip().lower().lstrip("."))
        if not ext:
            self.err(f"Pick 1, 2, 3 or 4 (got '{choice.strip()}')")
            return
        path = self.ask(f"  File name [{base}{ext}]: ")
        if path is None:
            return
        path = path.strip().strip("\"'") or base + ext
        if not os.path.splitext(path)[1]:
            path += ext
        self.save_to(path)

    def new_image_typed(self):
        p = self.ask("  Drag an image here, or paste its path or web address: ")
        if p and p.strip():
            self.open(p)

    def upload(self):
        path = pick_file_dialog()
        if path is None:
            self.tip("  No file picker available here, so drag the file in or paste its path instead.")
            self.new_image_typed()
        elif path:
            self.open(path)
        else:
            print("  Cancelled.")

    def change_width(self):
        v = self.ask(f"  Width in characters (now {self.width}; 'auto' fits the window): ")
        if v is None:
            return
        v = v.strip().lower()
        if v in ("auto", "a", ""):
            self.auto = True
            self._fit()
        elif v.isdigit() and 10 <= int(v) <= 1000:
            self.auto = False
            self.width = int(v)
        else:
            self.err("Enter a number from 10 to 1000, or 'auto'")
            return
        self.render()

    def change_charset(self):
        names = list(CHARSETS)
        print("  " + "   ".join(f"{i} {n}" for i, n in enumerate(names, 1)))
        v = self.ask(f"  Character set [{self.charset}]: ")
        if not v or not v.strip():
            return
        v = v.strip().lower()
        if v.isdigit() and 1 <= int(v) <= len(names):
            v = names[int(v) - 1]
        v = CHARSET_ALIASES.get(v, v)
        if v not in CHARSETS:
            self.err(f"Unknown character set '{v}'")
            return
        self.charset = v
        self.render()

    def _need_colour(self):
        if not self.ansi_ok:
            self.err("This console can't show colours. Try Windows Terminal or PowerShell.")
            return False
        if not self.depth:
            self.depth = TRUECOLOR
        return True

    def toggle_color(self):
        if not self.color and not self._need_colour():
            return
        self.color = not self.color
        if not self.color:
            self.photo = False
        self.render()

    def toggle_photo(self):
        if not self.photo and not self._need_colour():
            return
        self.photo = not self.photo
        if self.photo:
            self.color = True
        self.render()

    def brightness(self, brighter):
        if self.photo:
            self.tip("  Brightness is for the ASCII styles; photo style uses the photo's own colours.")
            return
        g = self.gamma / 1.25 if brighter else self.gamma * 1.25
        self.gamma = min(4.0, max(0.3, round(g, 3)))
        self.render()

    def toggle(self, attr):
        setattr(self, attr, not getattr(self, attr))
        self.render()

    def refit(self):
        self.auto = True
        self._fit()
        self.render()

    # --------------------------------------------------------------- menu
    def menu_line(self):
        cols, _ = self._term()
        full = "  ".join(f"{self.s.yellow}{k}{self.s.reset} {label}" for k, label in MENU_ITEMS)
        plain_len = sum(len(k) + 1 + len(label) for k, label in MENU_ITEMS) + 2 * (len(MENU_ITEMS) - 1)
        if plain_len < cols - 2:
            return full
        return " ".join(f"{self.s.yellow}{k}{self.s.reset}" for k, _ in MENU_ITEMS) + "  (h = help)"

    def menu(self):
        actions = {
            "s": self.save_interactive, "n": self.new_image_typed, "u": self.upload, "v": self.open_clipboard,
            "w": self.change_width, "t": self.change_charset, "c": self.toggle_color,
            "p": self.toggle_photo, "f": self.refit,
            "+": lambda: self.brightness(True), "=": lambda: self.brightness(True),
            "-": lambda: self.brightness(False), "_": lambda: self.brightness(False),
            "d": lambda: self.toggle("dither"), "i": lambda: self.toggle("invert"),
            "h": lambda: print(HELP), "?": lambda: print(HELP), "help": lambda: print(HELP),
        }
        while True:
            print(self.menu_line())
            choice = self.ask("> ")
            if choice is None:
                return
            if looks_like_image_input(choice):      # dragged or pasted straight in
                self.open(choice)
                continue
            key = choice.strip().lower()
            if key in ("q", "quit", "exit"):
                return
            if key in actions:
                actions[key]()
            elif key:
                self.err(f"Unknown option '{key}' (h = help)")


def build_parser():
    p = argparse.ArgumentParser(
        prog="glitch-ascii",
        description="Show an image as ASCII art in your terminal, then save it or load another.",
        epilog="examples:\n"
               "  gascii                        then drag in an image, paste a path or a web address\n"
               "  gascii photo.jpg              colour ASCII art, sized to fit the window\n"
               "  gascii photo.jpg -p           photo style (looks most like the photo)\n"
               "  gascii photo.jpg -m           black and white\n"
               "  gascii https://.../cat.jpg    straight from the web\n"
               "  gascii photo.jpg -w 160 -o art.png\n"
               "  gascii --install-link         let the website's 'open in terminal' button use this app",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("image", nargs="?", help="image file, web address (https://...) or data: URI")
    p.add_argument("-w", "--width", type=int, metavar="N",
                   help="width in characters (default: fit the whole picture in the window)")
    p.add_argument("-c", "--color", action="store_true",
                   help="force colour on (it's on automatically when the terminal supports it)")
    p.add_argument("-m", "--mono", action="store_true", help="black and white")
    p.add_argument("-p", "--photo", action="store_true",
                   help="photo style: coloured backgrounds too, looks almost like the photo")
    p.add_argument("-t", "--charset", default="classic",
                   choices=list(CHARSETS) + list(CHARSET_ALIASES), help="character set (default: classic)")
    p.add_argument("-g", "--gamma", type=float, default=DEFAULT_GAMMA, metavar="G",
                   help=f"contrast curve: lower = brighter (default {DEFAULT_GAMMA})")
    p.add_argument("-i", "--invert", action="store_true", help="for light-background terminals")
    p.add_argument("--no-dither", action="store_true", help="crisper but blotchier tones")
    p.add_argument("--aspect", type=float, default=DEFAULT_ASPECT, metavar="A",
                   help="character width/height of your font (default 0.5); "
                        "lower it if pictures look too tall, raise it if too wide")
    p.add_argument("-o", "--output", metavar="FILE",
                   help=f"save to a file ({', '.join(SAVE_FORMATS)}) and exit")
    p.add_argument("--no-menu", action="store_true", help="print the art and exit")
    p.add_argument("--install-link", action="store_true",
                   help="let the glitch-ascii website open images in this app (gascii:// links)")
    p.add_argument("--uninstall-link", action="store_true", help="remove the gascii:// link handler")
    p.add_argument("--from-link", metavar="LINK", help=argparse.SUPPRESS)
    p.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    return p


def _hold():
    """Keep a window the browser opened from vanishing before the message can be read."""
    try:
        if sys.stdin.isatty():
            input("Press Enter to close...")
    except (EOFError, KeyboardInterrupt):
        pass


def run_from_link(raw_link):
    """Started by the operating system for a gascii:// link from the website."""
    setup_streams()
    ansi_ok = enable_windows_ansi()
    try:
        opts = link.parse_link(raw_link)
    except ValueError as e:
        print(f"glitch-ascii: {e}", file=sys.stderr)
        _hold()
        return 2
    args = build_parser().parse_args([])
    args.photo, args.mono, args.charset = opts["photo"], opts["mono"], opts["charset"]
    args.gamma, args.no_dither, args.invert = opts["gamma"], not opts["dither"], opts["invert"]
    depth = color_depth(ansi_ok=ansi_ok)
    app = App(args, depth, ansi_ok, interactive=sys.stdout.isatty())
    if ansi_ok and sys.stdout.isatty():
        sys.stdout.write("\x1b]0;glitch-ascii\x07")             # window title
    try:
        shown = app.open_clipboard() if opts["clipboard"] else app.open(opts["image"])
        while not shown:
            path = app.ask("Try another image, or press v to paste one (q to quit): ")
            if path is None or path.strip().lower() == "q":
                return 1
            shown = app.open_clipboard() if path.strip().lower() == "v" else app.open(path)
        app.menu()
        return 0
    except KeyboardInterrupt:
        print()
        return 130


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if "--from-link" in argv:
        # Only the link itself is used: any other argument (which a web page could try to
        # smuggle into the link) is ignored, so a link can never make gascii write files.
        i = argv.index("--from-link")
        return run_from_link(argv[i + 1] if i + 1 < len(argv) else "")
    setup_streams()
    ansi_ok = enable_windows_ansi()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.install_link or args.uninstall_link:
        try:
            print(link.install() if args.install_link else link.uninstall())
            return 0
        except (OSError, subprocess.SubprocessError) as e:
            print(f"glitch-ascii: couldn't change the link handler: {e}", file=sys.stderr)
            return 1
    if args.width is not None and not 10 <= args.width <= 1000:
        parser.error("--width must be between 10 and 1000")
    if not 0.1 <= args.gamma <= 5:
        parser.error("--gamma must be between 0.1 and 5")
    if not 0.2 <= args.aspect <= 1.5:
        parser.error("--aspect must be between 0.2 and 1.5")
    if args.mono and (args.color or args.photo):
        parser.error("--mono can't be combined with --color or --photo")

    depth = color_depth(ansi_ok=ansi_ok)
    if (args.color or args.photo) and depth == NO_COLOR:
        if not ansi_ok:
            print("This console can't show colours, so showing black and white.", file=sys.stderr)
            args.color = args.photo = False
        else:
            depth = TRUECOLOR                       # forced on (e.g. saving to a file)
    one_shot = args.no_menu or bool(args.output)
    app = App(args, depth, ansi_ok, interactive=not one_shot and sys.stdout.isatty())

    path = args.image
    if not path:
        if one_shot:
            parser.error("an image is required with --no-menu / --output")
        path = app.ask(START_PROMPT)
        if path is None:
            return 1
        if not path.strip():
            path = pick_file_dialog()
            if path is None:
                path = app.ask("No file picker available here. Image path or web address: ")
            if not path:
                return 1

    try:
        while not app.open(path):
            if one_shot:
                return 1
            path = app.ask("Try another image (or q to quit): ")
            if path is None or path.strip().lower() == "q":
                return 1

        if args.output:
            return 0 if app.save_to(args.output, confirm_overwrite=False) else 1
        if not args.no_menu:
            app.menu()
        return 0
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
