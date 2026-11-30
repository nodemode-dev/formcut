import json
import os
import sys
from pathlib import Path


def data_root() -> Path:
    configured = os.environ.get("FORMCUT_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    portable = Path(sys.executable).resolve().parent / "portable"
    if getattr(sys, "frozen", False) and portable.is_dir():
        return portable
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "formcut"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "formcut"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "formcut"


DATA_DIR = data_root()


MODELS_CHOICE = DATA_DIR / "models-folder.json"


def default_models_root() -> Path:
    if getattr(sys, "frozen", False):
        return DATA_DIR / "models"
    return Path(__file__).resolve().parents[2] / "models"


def chosen_models_folder() -> Path | None:
    try:
        folder = json.loads(MODELS_CHOICE.read_text(encoding="utf-8"))["folder"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(folder, str) or not Path(folder).is_absolute():
        return None
    return Path(folder)


def models_place() -> tuple[Path, str]:
    configured = os.environ.get("FORMCUT_MODELS_DIR")
    if configured:
        return Path(configured).expanduser().resolve(), "environment"
    chosen = chosen_models_folder()
    if chosen is None:
        return default_models_root(), "default"
    try:
        chosen.mkdir(parents=True, exist_ok=True)
    except OSError:
        return default_models_root(), "unreachable"
    return chosen, "chosen"


def models_root() -> Path:
    return models_place()[0]


MODELS_DIR, MODELS_SOURCE = models_place()
VOICE_CACHE_DIR = MODELS_DIR if MODELS_SOURCE == "chosen" else DATA_DIR / "models"
SPEECH_RUNTIME_DIR = MODELS_DIR / "ai-runtime" if MODELS_SOURCE == "chosen" else DATA_DIR / "ai-runtime"
