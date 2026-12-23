"""What the window has already shown the person, kept in the data folder so it outlives the window's own storage."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, StrictBool

from .durable import read_json, write_json
from .paths import DATA_DIR

router = APIRouter(prefix="/api/window", tags=["window"])
STORE = DATA_DIR / "window-notes.json"


class DockTour(BaseModel):
    seen: StrictBool


def _notes() -> dict:
    kept = read_json(STORE, {})
    return kept if isinstance(kept, dict) else {}


@router.get("/dock-tour")
def dock_tour() -> dict:
    return {"seen": _notes().get("dockTourSeen") is True}


@router.put("/dock-tour")
def set_dock_tour(body: DockTour) -> dict:
    write_json(STORE, {**_notes(), "dockTourSeen": body.seen}, keep_backup=False)
    return {"seen": body.seen}
