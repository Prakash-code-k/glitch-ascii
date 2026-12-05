"""What can this terminal do? Colour support, Windows console setup."""
import os
import sys

TRUECOLOR = 1 << 24
NO_COLOR, COLOR_256 = 0, 256

# Terminals known to support 24-bit colour even when they don't say so.
_TRUECOLOR_PROGRAMS = {"vscode", "iTerm.app", "WezTerm", "Hyper", "Tabby", "ghostty", "rio", "WarpTerminal"}


def enable_windows_ansi() -> bool:
    """Switch on ANSI escape-code handling in the Windows console (cmd.exe, PowerShell).

    Windows 10+ consoles understand colour codes, but only after a program asks for
    "virtual terminal processing". Returns False if this console can't do it (very old
    Windows, or the legacy console option). Always True on macOS/Linux.
    """
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetStdHandle.restype = wintypes.HANDLE
        kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
        kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        handle = kernel32.GetStdHandle(-11)                      # STD_OUTPUT_HANDLE
        mode = wintypes.DWORD()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return True       # not a console: redirected, or mintty/Git Bash (handles ANSI itself)
        if mode.value & ENABLE_VIRTUAL_TERMINAL_PROCESSING:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING))
    except Exception:
        try:
            os.system("")     # old trick: running cmd once leaves VT mode switched on
            return True
        except Exception:
            return False


def color_depth(stream=None, environ=None, ansi_ok=True) -> int:
    """How many colours can we use? 0, 256 or TRUECOLOR."""
    env = os.environ if environ is None else environ
    stream = sys.stdout if stream is None else stream
    if not ansi_ok or "NO_COLOR" in env or env.get("TERM") == "dumb":
        return NO_COLOR
    try:
        if not stream.isatty():
            return NO_COLOR                    # piped or redirected: plain text
    except (AttributeError, ValueError):
        return NO_COLOR
    if os.name == "nt" or env.get("WT_SESSION"):
        return TRUECOLOR                       # Windows 10+ console and Windows Terminal
    if env.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        return TRUECOLOR
    program = env.get("TERM_PROGRAM", "")
    if program == "Apple_Terminal":
        return COLOR_256                       # macOS Terminal: 256 colours only
    if program in _TRUECOLOR_PROGRAMS:
        return TRUECOLOR
    term = env.get("TERM", "")
    if any(t in term for t in ("truecolor", "24bit", "direct")):
        return TRUECOLOR
    return COLOR_256                           # safe choice for anything else


def setup_streams():
    """Make sure printing never crashes on characters the console encoding lacks."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
