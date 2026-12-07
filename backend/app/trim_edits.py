"""Trims on one clip of one track: roll, slip, slide and ripple, by a delta in seconds.

- Roll moves the edit point after the clip: it lengthens by delta, and the clip touching its end starts later and
  plays on from further into its source. Nothing else moves.
- Slip moves which part of its source the clip plays: same place, same length, its source In moved by delta.
- Slide moves the clip between its neighbours: the clip touching its start meets it (lengthens by delta), the clip
  touching its end starts with it (its head trimmed by delta), so the track's length is unchanged.
- Ripple moves one edge of the clip and everything after it on the track by the same amount, so no gap opens and
  nothing is overwritten. edge "out" moves the end; edge "in" moves which frame the clip starts on while the clip
  keeps its place, so a positive delta trims the head and pulls what follows earlier.

A trim that would leave a clip under MIN seconds, read a source from before its start, or push a clip into another
is refused with a sentence saying why, and nothing changes.

Times land on a grid: an audio clip's on the 48 kHz sample grid (the mix places a clip at round(start * 48000), so a
trim by one sample moves the sound by one sample), every other clip's on the millisecond grid the rest of the
engine uses.

Pure functions over the track's clips: the list and the clips given are never changed. The window's twin is
frontend/src/engine/trim-edits.ts; tests/test_trim_edits.py runs both and compares them.
"""

from __future__ import annotations

import copy
import math

from .timing import source_delta, speed_at

MIN = 0.05
SAMPLE_RATE = 48000
NEAR = 0.01  # two clips closer than this touch
EPSILON = 1e-6
OPERATIONS = ("roll", "slip", "slide", "ripple")


def _grid(value: float, clip: dict) -> float:
    step = SAMPLE_RATE if clip.get("kind") == "audio" else 1000
    return math.floor(value * step + 0.5) / step


def _has_source(clip: dict) -> bool:
    """Whether the clip plays from a source (media or a sequence); a text, graphic or device clip has none to run out of."""
    return "sourceIn" in clip or bool(clip.get("mediaId")) or bool(clip.get("timelineId"))


def _head_moved(clip: dict, offset: float) -> dict:
    """The clip with its first `offset` clip seconds taken off (or, when negative, that much more source before its
    start), its speed curve and keyframes moved with it. Start and duration are the caller's to set."""
    moved = copy.deepcopy(clip)
    if _has_source(clip):
        moved["sourceIn"] = float(clip.get("sourceIn") or 0) + source_delta(clip, offset)
    if clip.get("speedCurve"):
        moved["speedCurve"] = [{"t": 0, "speed": speed_at(clip, offset)}] + [
            {"t": p["t"] - offset, "speed": p["speed"]} for p in clip["speedCurve"] if p["t"] > offset
        ]
    if clip.get("keyframes"):
        moved["keyframes"] = [{**k, "t": k["t"] - offset} for k in clip["keyframes"]]
    return moved


def _touching(a: dict | None, b: dict | None) -> bool:
    return a is not None and b is not None and abs(a["start"] + a["duration"] - b["start"]) < NEAR


def _source_ok(clip: dict) -> bool:
    return float(clip.get("sourceIn") or 0) >= -EPSILON


def _snapped(clip: dict) -> dict:
    # the start and the end are snapped and the length taken between them, so two clips that touched still touch
    start = _grid(clip["start"], clip)
    out = {**clip, "start": start, "duration": _grid(clip["start"] + clip["duration"], clip) - start}
    if "sourceIn" in clip:
        out["sourceIn"] = max(0.0, _grid(float(clip["sourceIn"]), clip))
    return out


def _roll(ordered: list[dict], at: int, delta: float) -> dict[int, dict]:
    clip = ordered[at]
    after = ordered[at + 1] if at + 1 < len(ordered) and _touching(clip, ordered[at + 1]) else None
    if after is None:
        raise ValueError("a roll needs a clip touching this one's end")
    if clip["duration"] + delta < MIN or after["duration"] - delta < MIN:
        raise ValueError("a clip would fall under 0.05 s")
    moved = _head_moved(after, delta)
    if not _source_ok(moved):
        raise ValueError("the next clip would read from before its source starts")
    return {
        at: {**clip, "duration": clip["duration"] + delta},
        at + 1: {**moved, "start": after["start"] + delta, "duration": after["duration"] - delta},
    }


def _slip(ordered: list[dict], at: int, delta: float) -> dict[int, dict]:
    clip = ordered[at]
    if not _has_source(clip):
        raise ValueError("the clip plays no source to slip")
    source_in = float(clip.get("sourceIn") or 0) + delta
    if source_in < -EPSILON:
        raise ValueError("the clip would read from before its source starts")
    return {at: {**clip, "sourceIn": source_in}}


def _slide(ordered: list[dict], at: int, delta: float) -> dict[int, dict]:
    clip = ordered[at]
    previous = ordered[at - 1] if at > 0 else None
    following = ordered[at + 1] if at + 1 < len(ordered) else None
    before = previous if _touching(previous, clip) else None
    after = following if _touching(clip, following) else None
    room_start = previous["start"] + previous["duration"] if previous is not None and before is None else 0.0
    room_end = following["start"] if following is not None and after is None else math.inf
    if clip["start"] + delta < room_start - EPSILON or clip["start"] + clip["duration"] + delta > room_end + EPSILON:
        raise ValueError("the clip would run into its neighbour")
    if (before is not None and before["duration"] + delta < MIN) or (after is not None and after["duration"] - delta < MIN):
        raise ValueError("a neighbour would fall under 0.05 s")
    changed = {at: {**clip, "start": clip["start"] + delta}}
    if before is not None:
        changed[at - 1] = {**before, "duration": before["duration"] + delta}
    if after is not None:
        moved = _head_moved(after, delta)
        if not _source_ok(moved):
            raise ValueError("the next clip would read from before its source starts")
        changed[at + 1] = {**moved, "start": after["start"] + delta, "duration": after["duration"] - delta}
    return changed


def _ripple(ordered: list[dict], at: int, delta: float, edge: str) -> dict[int, dict]:
    clip = ordered[at]
    if clip["duration"] + (delta if edge == "out" else -delta) < MIN:
        raise ValueError("the clip would fall under 0.05 s")
    end = clip["start"] + clip["duration"]
    if edge == "out":
        trimmed = {**clip, "duration": clip["duration"] + delta}
        shift = delta
    else:
        trimmed = {**_head_moved(clip, delta), "start": clip["start"], "duration": clip["duration"] - delta}
        if not _source_ok(trimmed):
            raise ValueError("the clip would read from before its source starts")
        shift = -delta
    changed = {at: trimmed}
    for index, other in enumerate(ordered):
        if index != at and other["start"] >= end - NEAR:
            changed[index] = {**other, "start": other["start"] + shift}
    return changed


def trim(clips: list[dict], clip_id: str, operation: str, delta: float, edge: str = "out") -> list[dict]:
    """The track's clips after one trim, sorted by start; ValueError (nothing changed) when it is refused."""
    if operation not in OPERATIONS:
        raise ValueError(f"the trim is one of {', '.join(OPERATIONS)}")
    if edge not in ("in", "out"):
        raise ValueError('a ripple edge is "in" or "out"')
    if isinstance(delta, bool) or not isinstance(delta, (int, float)):
        raise ValueError("the delta is a non-zero number of seconds")
    delta = float(delta)
    if not math.isfinite(delta) or abs(delta) < EPSILON:
        raise ValueError("the delta is a non-zero number of seconds")
    ordered = sorted(clips, key=lambda c: c["start"])
    at = next((i for i, c in enumerate(ordered) if c.get("id") == clip_id), -1)
    if at < 0:
        raise ValueError("no clip by that id on this track")
    if operation == "roll":
        changed = _roll(ordered, at, delta)
    elif operation == "slip":
        changed = _slip(ordered, at, delta)
    elif operation == "slide":
        changed = _slide(ordered, at, delta)
    else:
        changed = _ripple(ordered, at, delta, edge)
    result = [_snapped(changed[i]) if i in changed else ordered[i] for i in range(len(ordered))]
    return sorted(result, key=lambda c: c["start"])


def fit_to_fill(clip: dict, source_out: float, end: float) -> dict:
    """A four-point edit's clip: source [sourceIn, source_out) retimed to fill timeline [start, end), the speed it
    takes to do so set on the clip. ValueError when either range is empty or the speed is outside 0.05 to 16."""
    if not isinstance(clip, dict) or not isinstance(clip.get("start"), (int, float)) or isinstance(clip.get("start"), bool):
        raise ValueError("a four-point edit's clip needs its start: the timeline In")
    start = float(clip["start"])
    source_in = float(clip.get("sourceIn") or 0)
    length = float(end) - start
    span = float(source_out) - source_in
    if not (math.isfinite(length) and math.isfinite(span)) or length < MIN or span <= EPSILON or source_in < 0:
        raise ValueError("a four-point edit needs a source In before its Out and a timeline In before its Out")
    speed = span / length
    if not 0.05 <= speed <= 16:
        raise ValueError(f"filling {length:.3f} s with {span:.3f} s of source needs speed {speed:.3f}, outside 0.05 to 16")
    fitted = {**copy.deepcopy(clip), "start": start, "duration": length, "speed": round(speed, 6)}
    fitted.pop("speedCurve", None)
    return _snapped(fitted)
