"""Settings, About: THIRD-PARTY-NOTICES.txt, the licence text of every third-party component formcut ships.

setup/notices.py writes the file at the root of a clone; backend/freeze.py puts it beside the frozen engine.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse

NAME = "THIRD-PARTY-NOTICES.txt"
CAP = 16 * 1024 * 1024

router = APIRouter(prefix="/api/notices", tags=["notices"])


def notices_path() -> Path:
    """The notices file inside the frozen engine, the one the Android app carries (FORMCUT_NOTICES), or at the root of a clone."""
    if os.environ.get("FORMCUT_NOTICES"):
        return Path(os.environ["FORMCUT_NOTICES"])
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", "")) / NAME
    return Path(__file__).resolve().parents[2] / NAME


@router.get("", response_class=PlainTextResponse)
def notices() -> PlainTextResponse:
    try:
        with notices_path().open(encoding="utf-8") as handle:
            text = handle.read(CAP + 1)
    except OSError:
        raise HTTPException(404, "The third-party notices are not in this build.") from None
    if len(text) > CAP:
        raise HTTPException(500, "The third-party notices file is larger than expected.")
    return PlainTextResponse(text, headers={"Cache-Control": "no-store"})
