"""Hand edits of an applied corner pin: one corner moved on one frame.

A pin is four fixed corners or a track of samples (renderer.pin_at reads both). Moving a corner on a frame writes it
into the pin itself: into the sample on that frame, or a new sample there when the track has none within half a
frame, so the frames either side keep their tracked corners. The pin keeps, per moved corner and frame, the value it
replaced (`edits`: t, corner, was), so the edit can be reset and the interface can show what was moved by hand.

Pure functions over the pin's dict: the pin given is never changed. The window's twin is
frontend/src/engine/pin-edit.ts; tests/test_pin_edit.py runs both and compares them.
"""

from __future__ import annotations

import bisect
import copy
import math

REACH = 4.0  # how far off the canvas a corner may go, in canvas widths and heights
FOLDED = "the four corners would fold or cross there; move this corner less far"


def _check(pin: object, corner: int) -> dict:
    if not isinstance(pin, dict) or not isinstance(pin.get("points"), list):
        raise ValueError("that clip has no corner pin: apply a track as a corner pin first")
    if pin.get("mesh"):
        raise ValueError("a mesh pin is shaped in the Track workspace, not by its four corners")
    if not isinstance(corner, int) or isinstance(corner, bool) or not 0 <= corner <= 3:
        raise ValueError("corner is 0 (top left), 1 (top right), 2 (bottom right) or 3 (bottom left)")
    return pin


def _point(x: float, y: float) -> tuple[float, float]:
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        raise ValueError("a corner's x and y are finite numbers") from None
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("a corner's x and y are finite numbers")
    if not (-REACH <= x <= 1 + REACH and -REACH <= y <= 1 + REACH):
        raise ValueError(f"a corner stays within {REACH:g} canvas widths of the canvas")
    return round(x, 6), round(y, 6)


def _convex(flat: list[float]) -> bool:
    """Whether four corners (eight numbers, in order around) make a convex quadrilateral, the only kind a corner pin
    can draw: a folded or crossed one sends part of the picture through infinity, and the warp floods the canvas."""
    signs = set()
    for k in range(4):
        ax, ay = flat[2 * k], flat[2 * k + 1]
        bx, by = flat[(2 * k + 2) % 8], flat[(2 * k + 3) % 8]
        cx, cy = flat[(2 * k + 4) % 8], flat[(2 * k + 5) % 8]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cross) < 1e-9:
            return False
        signs.add(cross > 0)
    return len(signs) == 1


def _sample(pin: dict, local: float, fps: float, insert: bool) -> tuple[dict, int | None]:
    """The pin (a copy) and the index of its sample on the frame at local seconds; with insert, one is made there
    (the corners interpolated as the renderer would draw them) when the track has none within half a frame."""
    from .renderer import pin_at

    out = copy.deepcopy(pin)
    times = out["times"]
    reach = 0.5 / max(1e-6, float(fps)) + 1e-9
    nearest = min(range(len(times)), key=lambda i: abs(float(times[i]) - local), default=None)
    if nearest is not None and abs(float(times[nearest]) - local) <= reach:
        return out, nearest
    if not insert:
        return out, None
    corners = pin_at({"cornerPin": pin}, local)
    if corners is None:
        raise ValueError("that clip's corner pin cannot be read at that time")
    at = bisect.bisect_left([float(t) for t in times], local)
    out["times"] = [*times[:at], round(local, 6), *times[at:]]
    out["points"] = [*out["points"][:at], [round(v, 6) for xy in corners for v in xy], *out["points"][at:]]
    return out, at


def edit_corner(pin: object, local: float, corner: int, x: float, y: float, fps: float) -> dict:
    """The pin with one corner at (x, y), canvas fractions, on the frame at local seconds (the clip's own time)."""
    pin = _check(pin, corner)
    x, y = _point(x, y)
    edits = list(pin.get("edits") or [])
    if not pin.get("times"):
        out = copy.deepcopy(pin)
        was = list(out["points"][corner])
        out["points"][corner] = [x, y]
        if not _convex([float(v) for xy in out["points"] for v in xy]):
            raise ValueError(FOLDED)
        if not any(e.get("corner") == corner and "t" not in e for e in edits):
            edits.append({"corner": corner, "was": was})
        return {**out, "edits": edits}
    out, index = _sample(pin, float(local), fps, insert=True)
    flat = list(out["points"][index])
    was = [flat[2 * corner], flat[2 * corner + 1]]
    flat[2 * corner], flat[2 * corner + 1] = x, y
    if not _convex([float(v) for v in flat]):
        raise ValueError(FOLDED)
    out["points"][index] = flat
    t = round(float(out["times"][index]), 6)
    if not any(e.get("t") == t and e.get("corner") == corner for e in edits):
        edits.append({"t": t, "corner": corner, "was": was})
    return {**out, "edits": sorted(edits, key=lambda e: (e.get("t", -1.0), e["corner"]))}


def reset_corner(pin: object, local: float, corner: int, fps: float) -> dict:
    """The pin with a hand-moved corner on the frame at local seconds put back where the track had it."""
    pin = _check(pin, corner)
    edits = list(pin.get("edits") or [])
    if not pin.get("times"):
        record = next((e for e in edits if e.get("corner") == corner and "t" not in e), None)
        out = copy.deepcopy(pin)
        if record is not None:
            out["points"][corner] = list(record["was"])
    else:
        out, index = _sample(pin, float(local), fps, insert=False)
        t = round(float(out["times"][index]), 6) if index is not None else None
        record = next((e for e in edits if t is not None and e.get("t") == t and e.get("corner") == corner), None)
        if record is not None:
            flat = list(out["points"][index])
            flat[2 * corner], flat[2 * corner + 1] = record["was"]
            out["points"][index] = flat
    rest = [e for e in edits if e is not record]
    out.pop("edits", None)
    return {**out, "edits": rest} if rest else out
