"""A home folder and a data folder of their own for a check script that runs the engine in process.

Call use() before the first engine module is imported: app.paths reads the data folder once, at import. The home
folder, the per-user folders of macOS, Windows and Linux and FORMCUT_DATA_DIR all point inside one temporary folder,
which is removed and the variables put back when the script ends, so a check never adds renders, jobs or downloads to
the person's own formcut folder.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

HOME_VARIABLES = ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME")


def use(prefix: str) -> Path:
    """Points the home folders and the data folder inside a new temporary folder and returns it."""
    home = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    places = {
        "HOME": home,
        "USERPROFILE": home,
        "LOCALAPPDATA": home / "AppData" / "Local",
        "APPDATA": home / "AppData" / "Roaming",
        "XDG_DATA_HOME": home / ".local" / "share",
        "XDG_CONFIG_HOME": home / ".config",
        "XDG_CACHE_HOME": home / ".cache",
        "XDG_STATE_HOME": home / ".local" / "state",
        "FORMCUT_DATA_DIR": home / "formcut-data",
    }
    before = {name: os.environ.get(name) for name in places}
    os.environ.update({name: str(place) for name, place in places.items()})
    os.environ.setdefault("FORMCUT_NO_WARM", "1")
    atexit.register(_put_back, home, before)
    return home


def _put_back(home: Path, before: dict) -> None:
    for name, value in before.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    shutil.rmtree(home, ignore_errors=True)
