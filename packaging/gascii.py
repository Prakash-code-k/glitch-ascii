"""Entry point for the standalone executables built by PyInstaller (see .github/workflows/binaries.yml).

Double-clicking the program opens a console that asks for an image (drag one in), and
dropping an image file onto the program's icon opens it straight away.
"""
import sys

from glitch_ascii.cli import main

if __name__ == "__main__":
    sys.exit(main())
