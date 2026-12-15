"""Files waiting for Android's save sheet (C5: every Android save goes through ACTION_CREATE_DOCUMENT).

On Android the window never downloads: a save is a file the engine serves, which the shell fetches from loopback with
the window key and writes where the person chose in the system's save sheet. A file the window made itself (a blob)
is held here first (POST /api/save-sheet/hold); a file the engine writes for a save (a project file) gets its place
from POST /api/save-sheet/place. Either is served once from GET /api/save-sheet/held/<id>/<name> and kept for an hour.
"""

from __future__ import annotations

import re
import shutil
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .paths import DATA_DIR

router = APIRouter(prefix="/api/save-sheet", tags=["save-sheet"])

FOLDER = DATA_DIR / "save-sheet"
MOST_BYTES = 2 * 1024**3
KEEP_SECONDS = 3600
_NAME = re.compile(r"[^A-Za-z0-9 ._()-]")
_ID = re.compile(r"[0-9a-f]{32}")


def _clean() -> None:
    if not FOLDER.is_dir():
        return
    for old in FOLDER.iterdir():
        if old.is_dir() and time.time() - old.stat().st_mtime > KEEP_SECONDS:
            shutil.rmtree(old, ignore_errors=True)


def _place(name: str) -> tuple[str, Path]:
    safe = _NAME.sub("_", Path(name).name).strip(". ")[:120] or "formcut-file"
    held = uuid.uuid4().hex
    folder = FOLDER / held
    folder.mkdir(parents=True, exist_ok=True)
    return held, folder / safe


class Place(BaseModel):
    name: str


@router.post("/place")
def place(body: Place) -> dict:
    _clean()
    held, path = _place(body.name)
    return {"id": held, "path": str(path), "url": f"/api/save-sheet/held/{held}/{path.name}"}


@router.post("/hold")
async def hold(request: Request, name: str) -> dict:
    _clean()
    held, path = _place(name)
    size = 0
    with path.open("wb") as out:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MOST_BYTES:
                out.close()
                shutil.rmtree(path.parent, ignore_errors=True)
                raise HTTPException(413, "the file is larger than formcut saves this way")
            out.write(chunk)
    return {"id": held, "url": f"/api/save-sheet/held/{held}/{path.name}"}


@router.get("/held/{held}/{name}")
def held_file(held: str, name: str) -> FileResponse:
    path = FOLDER / held / name
    if not _ID.fullmatch(held) or not path.is_file() or path.parent.parent != FOLDER:
        raise HTTPException(404, "nothing is waiting under that name")
    return FileResponse(path, filename=name)
