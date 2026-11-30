"""Where the disk went.

The home screen shows what the app has accumulated, so a person can see why a
data directory is large and clear the parts that are derived. Everything here is
measured, never estimated: caches can be rebuilt, media and projects cannot, so
they are reported separately rather than as one number.
"""

import contextlib
import json
import os
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import jobs
from .paths import DATA_DIR, MODELS_CHOICE, MODELS_DIR, MODELS_SOURCE, VOICE_CACHE_DIR, chosen_models_folder, default_models_root

router = APIRouter(prefix="/api/storage", tags=["storage"])

# name, folder, whether deleting it only costs time to rebuild
AREAS = [
    ("media", "media", False),
    ("projects", "projects", False),
    ("templates", "templates", False),
    ("proxies", "proxies", True),
    ("renders", "renders", True),
    ("thumbnails", "thumbs", True),
    ("waveforms", "peaks", True),
    ("filmstrips", "filmstrips", True),
    ("effect previews", "catalogue-previews", True),
    ("models", "models", True),
    ("speech runtime", "ai-runtime", True),
]


def _size(path: Path) -> tuple[int, int]:
    if not path.exists():
        return 0, 0
    total = 0
    count = 0
    for entry in path.rglob("*"):
        if entry.is_file():
            try:
                total += entry.stat().st_size
            except OSError:
                continue
            count += 1
    return total, count


@router.get("")
def usage() -> dict:
    areas = []
    for label, folder, derived in AREAS:
        size, count = _size(DATA_DIR / folder)
        if size or count:
            areas.append({"label": label, "folder": folder, "bytes": size, "files": count, "derived": derived})
    if MODELS_DIR.resolve() != (DATA_DIR / "models").resolve():
        size, count = _size(MODELS_DIR)
        if size or count:
            areas.append({"label": "models folder", "folder": str(MODELS_DIR), "bytes": size, "files": count, "derived": True})
    free = 0
    with contextlib.suppress(OSError):
        free = shutil.disk_usage(DATA_DIR).free
    return {
        "root": str(DATA_DIR),
        "total": sum(area["bytes"] for area in areas),
        "reclaimable": sum(area["bytes"] for area in areas if area["derived"]),
        "free": free,
        "areas": sorted(areas, key=lambda area: -area["bytes"]),
        "models": models_folder(),
    }


def _after_restart() -> Path:
    if MODELS_SOURCE == "environment":
        return MODELS_DIR
    return chosen_models_folder() or default_models_root()


def _free(path: Path) -> int:
    for place in (path, *path.parents):
        if place.exists():
            with contextlib.suppress(OSError):
                return shutil.disk_usage(place).free
            return 0
    return 0


def _copy_plan(target: Path) -> list[tuple[Path, Path]]:
    plan: list[tuple[Path, Path]] = []
    roots = [(MODELS_DIR, target)]
    if VOICE_CACHE_DIR.resolve() != MODELS_DIR.resolve():
        roots += [(VOICE_CACHE_DIR / name, target / name) for name in ("huggingface", "torch")]
    for source, into in roots:
        if not source.is_dir() or source.resolve() == into.resolve():
            continue
        for entry in source.rglob("*"):
            relative = entry.relative_to(source)
            if relative.parts[0] == "ai-runtime" or entry.name.endswith(".part"):
                continue
            if entry.is_symlink() or entry.is_file():
                plan.append((entry, into / relative))
    return plan


def models_folder() -> dict:
    after = _after_restart()
    restart = after.resolve() != MODELS_DIR.resolve()
    return {
        "folder": str(MODELS_DIR),
        "source": MODELS_SOURCE,
        "default": str(default_models_root()),
        "next": str(after),
        "restart": restart,
        "free": _free(after),
        "copyable": restart and bool(_copy_plan(after)),
    }


class FolderBody(BaseModel):
    folder: str | None = None


def _settle(folder: str) -> Path:
    path = Path(folder.strip()).expanduser()
    if not path.is_absolute():
        raise HTTPException(422, "Give the full path of a folder on this computer")
    path = path.resolve()
    if path.is_file():
        raise HTTPException(422, "That is a file. Choose a folder")
    data = DATA_DIR.resolve()
    if path == data or data in path.parents:
        raise HTTPException(422, "Choose a folder outside formcut's data folder, or use the default folder")
    try:
        if path.is_dir() and any(path.iterdir()) and not path.name.lower().startswith("formcut"):
            path = path / "formcut-models"
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".formcut-write-check"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as exc:
        raise HTTPException(422, f"formcut cannot write to {path}") from exc
    return path


@router.put("/models-folder")
def set_models_folder(body: FolderBody) -> dict:
    """Where models are kept from the next start on: a folder the person chose, or the default again with none."""
    if MODELS_SOURCE == "environment":
        raise HTTPException(409, "The models folder is set by FORMCUT_MODELS_DIR. Remove that setting to choose a folder here")
    if body.folder is None or not body.folder.strip():
        MODELS_CHOICE.unlink(missing_ok=True)
        return models_folder()
    path = _settle(body.folder)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    draft = MODELS_CHOICE.with_name(MODELS_CHOICE.name + ".part")
    draft.write_text(json.dumps({"folder": str(path)}), encoding="utf-8")
    os.replace(draft, MODELS_CHOICE)
    return models_folder()


def _copy(target: Path, report, cancelled) -> dict:
    plan = _copy_plan(target)
    waiting = [
        (source, into) for source, into in plan if source.is_symlink() or not into.is_file() or into.stat().st_size != source.stat().st_size
    ]
    total = sum(source.stat().st_size for source, _into in waiting if not source.is_symlink())
    if total > _free(target):
        raise ValueError(f"{target} has too little free space for the models already downloaded")
    done = 0
    copied = 0
    for source, into in waiting:
        if cancelled():
            raise InterruptedError("Cancelled")
        into.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            if not into.is_symlink() and not into.exists():
                os.symlink(os.readlink(source), into)
            continue
        draft = into.with_name(into.name + ".part")
        shutil.copy2(source, draft)
        os.replace(draft, into)
        copied += 1
        done += source.stat().st_size
        report(done / total if total else 1.0)
    return {"folder": str(target), "copied": copied, "kept": len(plan) - len(waiting), "bytes": done}


@router.post("/models-folder/copy", status_code=202)
def copy_models() -> dict:
    """Copy the models already downloaded into the folder used after the next start. Nothing is removed from the folder in use."""
    target = _after_restart()
    if target.resolve() == MODELS_DIR.resolve():
        raise HTTPException(409, "The models are already in the folder formcut uses")
    return jobs.submit("models-copy", lambda _id, report, cancelled: _copy(target, report, cancelled))
