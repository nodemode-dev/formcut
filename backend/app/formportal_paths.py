"""FormPortal's data root, apps folder and install records, read the way FormPortal reads them (CONTRACTS.md C1,
formportal/core/src/portal.rs apps_dir, app_dir and app_base).

formcut uses it to say whether the running formcut is FormPortal's install, wherever the person moved FormPortal's
apps folder (GET /api/agents/connect, which Settings, Connections reads).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PREFS_FILE = "preferences.json"
STATE_FILE = "installed.json"
CHANNELS = ("stable", "beta", "nightly")
PRODUCT = "formcut"


def portal_root() -> Path:
    own = os.environ.get("FORMPORTAL_ROOT", "").strip()
    if own:
        return Path(own)
    home = Path.home()
    if sys.platform == "darwin":
        support = home / "Library" / "Application Support"
        now, old = support / "studio.formai.portal", support / "dev.formai.portal"
        return old if old.is_dir() and not now.exists() else now
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA", "")
        return (Path(base) if base else home / "AppData" / "Local") / "FormPortal"
    base = os.environ.get("XDG_DATA_HOME", "")
    return (Path(base) if base else home / ".local" / "share") / "formportal"


def _record(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _chosen(value) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def apps_folder(product: str = PRODUCT, root: Path | None = None) -> Path:
    root = root or portal_root()
    prefs = _record(root / PREFS_FILE)
    folders = prefs.get("app_folders")
    own = _chosen(folders.get(product)) if isinstance(folders, dict) else None
    return Path(own or _chosen(prefs.get("apps_folder")) or root / "apps")


def install_path(product: str = PRODUCT, channel: str = "stable", root: Path | None = None) -> Path | None:
    installs = _record((root or portal_root()) / STATE_FILE).get("installs")
    if not isinstance(installs, list):
        return None
    for install in installs:
        if not isinstance(install, dict) or install.get("product") != product or install.get("channel") != channel:
            continue
        current = install.get("current")
        found = current.get("path") if isinstance(current, dict) else None
        return Path(found) if isinstance(found, str) and found else None
    return None


def is_portal_install(path: str | os.PathLike, product: str = PRODUCT, root: Path | None = None) -> bool:
    folder = (apps_folder(product, root) / product).resolve()
    return Path(path).resolve().is_relative_to(folder)


def running_from_portal(product: str = PRODUCT, root: Path | None = None) -> dict:
    """Whether this process is FormPortal's install of the product, with the folder FormPortal installs it in."""
    here = Path(sys.executable)
    for channel in CHANNELS:
        found = install_path(product, channel, root)
        if found and is_portal_install(found, product, root) and here.resolve().is_relative_to(found.resolve()):
            return {"portal": True, "channel": channel, "folder": str(apps_folder(product, root) / product)}
    return {"portal": False, "channel": "", "folder": str(apps_folder(product, root) / product)}
