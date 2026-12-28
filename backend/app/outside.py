"""Programs of the computer's own: the browser, the file manager, Form Portal. On Windows the desktop shell holds the
engine in a job that ends with the app, so these are started outside it and stay open after a quit."""

from __future__ import annotations

import subprocess
import sys
import webbrowser

BREAKAWAY = 0x01000000
WINDOWS = sys.platform == "win32"


def start(command: list[str]) -> None:
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if not WINDOWS:
        subprocess.Popen(command, **quiet)
        return
    try:
        subprocess.Popen(command, creationflags=BREAKAWAY, **quiet)
    except OSError:
        subprocess.Popen(command, **quiet)


def open_url(url: str) -> bool:
    """The address in the program the computer has for it. Explorer opens a folder instead of some addresses with a
    query, a sign-in's among them, so Windows is asked through its own handler for addresses."""
    try:
        if WINDOWS:
            start(["rundll32", "url.dll,FileProtocolHandler", url])
            return True
        return bool(webbrowser.open(url))
    except (OSError, webbrowser.Error):
        return False
