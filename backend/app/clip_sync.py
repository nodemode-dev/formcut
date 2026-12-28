"""Clips of separately recorded cameras and recorders lined up by their sound.

formsync (backend/vendor/formsync, pinned by backend/formsync.json) listens and measures; this module says which clips
it hears, reads their sound as the renderer plays it, and turns what it found into places on the timeline. `find` is
the long part and changes nothing; `place` writes its result into a document and is quick.
"""

from __future__ import annotations

import copy
import itertools
import json
import math
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import rates
from .media import MEDIA_DIR, _ffprobe, _find
from .processes import communicate
from .timing import source_delta, source_time

VENDOR = Path(__file__).resolve().parent.parent / "vendor"
OPERATIONS = ("timeline.sync-clips", "timeline.sync-angles")
SAMPLES = 48000
STILL = 5e-5
DRIFT_HEARD = 0.002
SURE = 0.65
UNSURE = ("loudness-only", "repeats", "through")
CHANGED = "The clips changed while they were being compared; start again"
REASONS = {
    "no-sound": "Its media has no sound",
    "missing": "Its media file is missing",
    "reversed": "It plays backwards",
    "live": "It is a live link to another app",
    "locked": "It, or the clip linked to it, is on a locked track",
    "magnetic": "It, or the clip linked to it, is on a track that closes its own gaps",
    "before-start": "It belongs before the start, and a locked or gapless track keeps the rest from moving later",
    "repeats": "The sound repeats, and that is the nearest of several equal places",
}


def engine():
    """formsync, from the frozen engine or from backend/vendor."""
    if VENDOR.is_dir() and str(VENDOR) not in sys.path:
        sys.path.insert(0, str(VENDOR))
    try:
        import formsync
    except ImportError as error:
        raise ValueError("The sync engine is not installed. Run python3 setup/formsync.py, then start formcut again") from error
    return formsync


def reason_text(reason: str) -> str:
    return REASONS.get(reason) or engine().REASONS.get(reason, reason)


def _doubtful(match) -> bool:
    """A match that may be another playing of the same sound: it moves nothing and is left to be checked by ear."""
    return match.matched and (match.confidence < SURE or match.reason in UNSURE)


@dataclass
class Unit:
    """A clip and the picture or sound linked to it, which move as one. `heard` is the one that is listened to."""

    heard: dict
    members: list[tuple[dict, dict]]
    group: str = ""

    @property
    def ids(self) -> list[str]:
        return [clip["id"] for _track, clip in self.members]

    def held(self) -> str:
        for track, _clip in self.members:
            if track.get("locked"):
                return "locked"
            if track.get("magnetic"):
                return "magnetic"
        return ""


@dataclass
class Plan:
    timeline: dict
    fps: float
    units: list[Unit]
    reference: list[Unit]
    wanted: list[str]
    deaf: dict[str, str] = field(default_factory=dict)


@dataclass
class Found:
    matches: dict
    deaf: dict[str, str]
    seen: str


def _timeline(project: dict, command: dict) -> dict:
    timelines = project.get("timelines") or []
    if command.get("timelineId"):
        found = next((tl for tl in timelines if tl.get("id") == command["timelineId"]), None)
        if found is None:
            raise ValueError("No timeline by that id")
        return found
    return timelines[int(command.get("timeline", project.get("activeTimeline", 0)))]


def _sounds(clip: dict) -> bool:
    return clip.get("kind") in ("video", "audio") and bool(clip.get("mediaId"))


def _units(timeline: dict) -> list[Unit]:
    spots = [(track, clip) for track in timeline["tracks"] for clip in track["clips"]]
    by_id = {clip["id"]: (track, clip) for track, clip in spots}
    taken: set[str] = set()
    units = []
    for _track, clip in spots:
        parent = clip.get("detachedFrom")
        if parent not in by_id or clip.get("unlinked") or parent in taken:
            continue
        units.append(Unit(clip if _sounds(clip) else by_id[parent][1], [by_id[parent], by_id[clip["id"]]]))
        taken.update((parent, clip["id"]))
    units += [Unit(clip, [(track, clip)]) for track, clip in spots if clip["id"] not in taken and _sounds(clip)]
    return sorted(units, key=lambda unit: unit.heard["start"])


def _deaf(clip: dict) -> str:
    """Why a clip cannot be listened to, or an empty string."""
    from fastapi import HTTPException

    from .vfx_link import link_of

    if clip.get("reversed"):
        return "reversed"
    try:
        if link_of(_find(str(clip["mediaId"]))) is not None:
            return "live"
    except HTTPException:
        return "missing"
    path = _path(clip)
    if path is None:
        return "missing"
    return "" if any(s.get("codec_type") == "audio" for s in _ffprobe(path).get("streams", [])) else "no-sound"


def _path(clip: dict) -> Path | None:
    return next(iter(MEDIA_DIR.glob(f"{clip['mediaId']}.*")), None)


def _plan(project: dict, command: dict) -> Plan:
    timeline = _timeline(project, command)
    fps = float(rates.exact(timeline.get("fps") or project.get("fps") or 30))
    units = _units(timeline)
    if command["op"] == "timeline.sync-angles":
        tracks = [track["id"] for track in timeline["tracks"]]
        first = set(tracks[:1])
        for unit in units:
            unit.group = next(track["id"] for track, clip in unit.members if clip is unit.heard)
            unit.members = [(track, clip) for track, clip in unit.members if clip is unit.heard]
        loud = [unit for unit in units if not unit.heard.get("muted")]
        reference = [unit for unit in loud if unit.group in first]
        return Plan(timeline, fps, [unit for unit in loud if unit.group not in first], reference, [])
    named = command.get("reference")
    if not isinstance(named, list) or not named or not all(isinstance(name, str) for name in named):
        raise ValueError("Give the clips or tracks to line up against as reference")
    tracks = {track["id"] for track in timeline["tracks"]}
    known = tracks | {clip["id"] for track in timeline["tracks"] for clip in track["clips"]}
    names = set(named)
    if names - known:
        raise ValueError("No clip or track by the reference's id: " + ", ".join(sorted(names - known)))
    reference = [
        unit for unit in units if names & set(unit.ids) or any(track["id"] in names for track, clip in unit.members if clip is unit.heard)
    ]
    if not reference:
        raise ValueError("The reference has no clip with sound")
    rest = [unit for unit in units if not any(unit is other for other in reference)]
    asked = command.get("clipIds")
    if asked is None:
        wanted = [unit.ids[0] for unit in rest if not unit.held()]
    else:
        if not isinstance(asked, list) or not asked:
            raise ValueError("clipIds is a list of clip ids")
        if set(asked) - known:
            raise ValueError("Clip not found")
        fixed = {name for unit in reference for name in unit.ids}
        wanted = [name for name in dict.fromkeys(asked) if name not in fixed]
    chosen = [unit for unit in rest if set(wanted) & set(unit.ids)]
    if not chosen:
        raise ValueError("There is no other clip with sound to line up")
    heard = {name for unit in chosen for name in unit.ids}
    wanted = [name for name in wanted if name in heard]
    _pieces(chosen)
    return Plan(timeline, fps, chosen, reference, wanted)


def _drift(command: dict) -> bool:
    return command["op"] == "timeline.sync-clips" and command.get("drift", True) is not False


def checked(project: dict, command: dict) -> str:
    """Refuses a command that names nothing to do before a job starts for it; answers the timeline's id."""
    engine()
    reach = command.get("reach")
    if reach is not None and (isinstance(reach, bool) or not isinstance(reach, (int, float)) or not 0 < reach <= 86400):
        raise ValueError("reach is a number of seconds above 0")
    if command.get("unmatched") not in (None, "leave", "track"):
        raise ValueError("unmatched is leave or track")
    return _plan(project, command).timeline["id"]


def _pieces(units: list[Unit]) -> None:
    """Pieces of one recording that still sit where the recording had them are one group, so a short one is not
    judged on its own."""
    alike: dict[tuple, list[Unit]] = {}
    for unit in units:
        clip = unit.heard
        if clip.get("speedCurve") or clip.get("reversed"):
            continue
        speed = float(clip.get("speed") or 1)
        origin = float(clip["start"]) - float(clip.get("sourceIn") or 0) / speed
        alike.setdefault((clip["mediaId"], int(clip.get("audioStream") or 0), speed, round(origin, 3)), []).append(unit)
    for key, members in alike.items():
        if len(members) > 1:
            for unit in members:
                unit.group = "|".join(str(part) for part in key)


def _seen(plan: Plan) -> str:
    kept = ("start", "duration", "sourceIn", "mediaId", "speed", "speedCurve", "reversed", "audioStream")
    rows = [
        [role, unit.group, [[track["id"], clip["id"], *(clip.get(key) for key in kept)] for track, clip in unit.members]]
        for role, units in (("reference", plan.reference), ("clip", plan.units))
        for unit in units
    ]
    return json.dumps(rows)


def _decoder(clips: dict[str, dict], cancelled):
    """decode(id, at, seconds, rate): the clip's sound from `at` seconds into it as it plays at its own speed."""

    def source(clip: dict, start: float, seconds: float, rate: int) -> np.ndarray:
        command = ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.9f}", "-i", str(_path(clip))]
        command += ["-map", f"0:a:{int(clip.get('audioStream') or 0)}", "-t", f"{seconds:.9f}", "-vn", "-ac", "1"]
        command += ["-ar", str(rate), "-f", "f32le", "pipe:1"]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        output, error = communicate(process, cancelled=cancelled)
        if process.returncode:
            raise ValueError(error.decode(errors="replace")[-300:] or "ffmpeg could not read it")
        return np.frombuffer(output, "<f4")

    def decode(clip_id: str, at: float, seconds: float, rate: int) -> np.ndarray:
        clip = clips[clip_id]
        count = round(seconds * rate)
        begin = source_time(clip, at)
        if not clip.get("speedCurve") and float(clip.get("speed") or 1) == 1:
            return source(clip, begin, seconds, rate)[:count]
        span = source_time(clip, at + seconds) - begin
        samples = source(clip, begin, span + 2 / rate, rate)
        if not len(samples):
            return np.zeros(count, np.float32)
        marks = np.linspace(at, at + seconds, max(2, math.ceil(seconds * 100)))
        places = np.array([source_time(clip, t) - begin for t in marks]) * rate
        wanted = np.interp(at + np.arange(count) / rate, marks, places)
        return np.interp(wanted, np.arange(len(samples)), samples, right=0.0).astype(np.float32)

    return decode


def find(project: dict, command: dict, report=None, cancelled=lambda: False) -> Found:
    """Listens to the clips a command names and finds where each belongs. Raises InterruptedError when cancelled."""
    formsync = engine()
    checked(project, command)
    reach = command.get("reach")
    plan = _plan(project, command)
    deaf, units, ears = {}, [], []
    for unit in plan.reference + plan.units:
        why = _deaf(unit.heard)
        if why:
            deaf[unit.heard["id"]] = why
        else:
            units.append(unit)
            ears.append(formsync.Clip(unit.heard["id"], float(unit.heard["start"]), float(unit.heard["duration"]), 0.0, unit.group))
    reference = [unit.heard["id"] for unit in plan.reference if unit.heard["id"] not in deaf]
    if not reference:
        raise ValueError("The reference has no sound to line up against")
    names = {unit.heard["id"]: str(unit.heard.get("label") or "") for unit in units}

    def tell(done, name=""):
        if report:
            report(done, names.get(name) or None)

    options = formsync.Options(reach=float(reach) if reach else None, drift=_drift(command))
    try:
        heard = formsync.analyse(ears, reference, _decoder({u.heard["id"]: u.heard for u in units}, cancelled), options, tell, cancelled)
    except formsync.Cancelled as error:
        raise InterruptedError("Cancelled") from error
    return Found({item.id: item for item in heard.items}, deaf, _seen(plan))


def _retime(clip: dict, rate: float) -> None:
    """The clip plays `rate` times as fast and still shows the same source; what is timed inside it stays on its picture."""
    clip["speed"] = float(clip.get("speed") or 1) * rate
    clip["duration"] = float(clip["duration"]) / rate
    if clip.get("pitchFollowsSpeed") and abs(clip["speed"] - rate) < 1e-9:
        clip.pop("pitchFollowsSpeed")
    timed = [clip.get("keyframes"), clip.get("volumeKeys"), clip.get("words")]
    for effect in (clip.get("effects") or []) + (clip.get("audioEffects") or []):
        timed += list((effect.get("keys") or {}).values())
    for points in timed:
        for point in points or []:
            if isinstance(point, dict) and "t" in point:
                point["t"] = float(point["t"]) / rate


def _put(clip: dict, start: float, fps: float) -> None:
    """The clip at `start`: a sound to the sample; a picture on a frame, its source in moved by what the frame took,
    so that what it shows and says stays at the exact time."""
    if clip.get("kind") == "audio":
        clip["start"] = max(0.0, round(start * SAMPLES) / SAMPLES)
        return
    frame = round(start * fps)
    if clip.get("kind") != "video":
        clip["start"] = max(0, frame) / fps
        return
    source_in = float(clip.get("sourceIn") or 0)
    if frame < 0 or source_in + source_delta(clip, frame / fps - start) < 0:
        frame = max(0, math.ceil(start * fps - 1e-6))
    early = frame / fps - start
    clip["start"] = frame / fps
    clip["sourceIn"] = max(0.0, source_in + source_delta(clip, early))
    if early > 0:
        _within(clip, fps)


def _within(clip: dict, fps: float) -> None:
    """A picture whose source in moved on ends a frame sooner when its media would run out."""
    from fastapi import HTTPException

    try:
        length = float(_find(str(clip["mediaId"])).get("duration") or 0)
    except HTTPException:
        return
    if length and source_time(clip, clip["duration"]) > length + 1e-6 and clip["duration"] > 2 / fps:
        clip["duration"] = float(clip["duration"]) - 1 / fps


def _room(timeline: dict) -> bool:
    return not any((track.get("locked") or track.get("magnetic")) and track["clips"] for track in timeline["tracks"])


def _later(timeline: dict, seconds: float) -> None:
    for track in timeline["tracks"]:
        for clip in track["clips"]:
            clip["start"] = float(clip["start"]) + seconds
    for marker in timeline.get("markers") or []:
        marker["t"] = float(marker["t"]) + seconds


def _clear(track: dict, clip: dict, slack: float) -> bool:
    start, end = clip["start"], clip["start"] + clip["duration"]
    return all(
        other is clip or min(end, other["start"] + other["duration"]) - max(start, other["start"]) <= slack for other in track["clips"]
    )


def _own_track(timeline: dict, made: dict, home: dict, clip: dict, name: str, slack: float) -> dict:
    """Moves a clip to a track made by this edit with room for it: a picture's under its own track, a sound's last."""
    kind = "audio" if clip.get("kind") == "audio" else "video"
    options = made.setdefault((name, kind), [])
    track = next((track for track in options if _clear(track, clip, slack)), None)
    if track is None:
        track = {"id": uuid.uuid4().hex, "name": name if not options else f"{name} {len(options) + 1}", "clips": []}
        if any(other.get("kind") for other in timeline["tracks"]):
            track["kind"] = kind
        at = next(i for i, other in enumerate(timeline["tracks"]) if other is home)
        timeline["tracks"].insert(at + 1 if kind == "video" else len(timeline["tracks"]), track)
        options.append(track)
    home["clips"].remove(clip)
    track["clips"].append(clip)
    track["clips"].sort(key=lambda c: c["start"])
    return track


def _starts(unit: Unit, match, correct: bool) -> tuple[list[float], float, float]:
    """Where the unit's members go, how far its sound moves, and the speed they take."""
    heard, offset = unit.heard, float(match.offset)
    ppm = match.drift_ppm if correct else None
    rate = match.speed if ppm is not None else 1.0
    length = float(heard["duration"])
    if ppm is not None and (any(clip.get("speedCurve") for _t, clip in unit.members) or abs(1 / rate - 1) * length < DRIFT_HEARD):
        offset += (1 / rate - 1) * length / 2
        rate = 1.0
    if abs(offset) < STILL and rate == 1.0:
        return [float(clip["start"]) for _t, clip in unit.members], 0.0, 1.0
    first = float(heard["start"])
    return [first + offset + (float(clip["start"]) - first) / rate for _t, clip in unit.members], offset, rate


def place(project: dict, command: dict, found: Found) -> dict:
    """Puts what `find` found into the document, which must still hold the clips it heard."""
    plan = _plan(project, command)
    if _seen(plan) != found.seen:
        raise ValueError(CHANGED)
    joins = _joins(plan.timeline)
    answer = _place_angles(plan, found) if command["op"] == "timeline.sync-angles" else _place_clips(plan, found, command)
    for track, first, second in joins:
        gap = second["start"] - first["start"] - first["duration"]
        if first in track["clips"] and second in track["clips"] and 1e-9 < abs(gap) <= 2 / plan.fps:
            first["duration"] += gap
    return answer


def _joins(timeline: dict) -> list[tuple[dict, dict, dict]]:
    """The cuts, each with its track: frames must not open a gap there or lay one clip over the next."""
    found = []
    for track in timeline["tracks"]:
        clips = sorted(track["clips"], key=lambda c: c["start"])
        for first, second in itertools.pairwise(clips):
            if abs(first["start"] + first["duration"] - second["start"]) < 1e-3:
                found.append((track, first, second))
    return found


def _place_clips(plan: Plan, found: Found, command: dict) -> dict:
    timeline, fps, frame = plan.timeline, plan.fps, 1 / plan.fps
    rows: dict[str, dict] = {}
    moves = []
    for unit in plan.units:
        match = found.matches.get(unit.heard["id"])
        reason = found.deaf.get(unit.heard["id"]) or (match.reason if match else "no-match")
        row = {"matched": bool(match and match.matched), "offset": 0.0, "confidence": 0.0, "driftPpm": None, "corrected": False}
        row |= {"reason": reason, "doubtful": bool(match and _doubtful(match)), "suggested": None}
        if match:
            row["confidence"], row["driftPpm"] = match.confidence, match.drift_ppm
        for name in unit.ids:
            rows[name] = row
        if row["matched"] and unit.held():
            row["reason"] = unit.held()
        elif row["matched"]:
            starts, offset, rate = _starts(unit, match, _drift(command))
            if not row["doubtful"]:
                moves.append((unit, row, starts, offset, rate))
            elif abs(offset) >= STILL:
                row["suggested"] = offset
    earliest = min((min(starts) for _u, _r, starts, _o, _s in moves), default=0.0)
    shift = 0.0
    if earliest < -1e-6:
        if _room(timeline):
            shift = math.ceil(-earliest * fps - 1e-6) / fps
            _later(timeline, shift)
        else:
            for move in [m for m in moves if min(m[2]) < -1e-6]:
                move[1]["reason"] = "before-start"
                moves.remove(move)
    moved = []
    for unit, row, starts, offset, rate in moves:
        row["offset"], row["corrected"] = offset, rate != 1.0
        if offset == 0.0 and rate == 1.0:
            continue
        for (track, clip), start in zip(unit.members, starts, strict=True):
            if rate != 1.0:
                _retime(clip, rate)
                if clip.get("kind") != "audio":
                    clip["duration"] = max(1, math.floor(clip["duration"] * fps + 1e-6)) / fps
            _put(clip, start + shift, fps)
            moved.append((track, clip))
    made: dict = {}
    for track, clip in sorted(moved, key=lambda spot: spot[1]["start"]):
        track["clips"].sort(key=lambda c: c["start"])
        if not _clear(track, clip, frame + 1e-6):
            _own_track(timeline, made, track, clip, "Synced", frame + 1e-6)
    if command.get("unmatched") == "track":
        for unit in plan.units:
            if not rows[unit.heard["id"]]["matched"] and not unit.held():
                for track, clip in unit.members:
                    _own_track(timeline, made, track, clip, "Unmatched", frame + 1e-6)
    items = [{"clipId": name, **rows[name]} for name in plan.wanted]
    return {"items": items, "shift": shift, "tracks": [track["id"] for tracks in made.values() for track in tracks]}


def _place_angles(plan: Plan, found: Found) -> dict:
    """Each angle is moved as one, by the offset its sound gave; every track goes later when one would start before zero."""
    fps, tracks = plan.fps, plan.timeline["tracks"]
    offsets, report = {0: 0.0}, []
    for index, track in enumerate(tracks[1:], start=1):
        heard = [unit.heard["id"] for unit in plan.units if unit.group == track["id"]]
        matches = [found.matches[name] for name in heard if name in found.matches]
        best = max(matches, key=lambda item: item.confidence, default=None)
        apart = bool(best and best.matched and abs(best.offset) >= STILL)
        applied = apart and not _doubtful(best)
        if applied:
            offsets[index] = float(best.offset)
        reason = None
        if not applied:
            silent = best is None or best.reason in ("silent", "unreadable")
            reason = "no sound" if silent else "check by ear" if apart else "already aligned" if best.matched else "weak match"
        report.append(
            {
                "track": index,
                "name": track.get("name", ""),
                "offset": round(best.offset, 6) if best and best.matched else 0.0,
                "match": round(best.confidence, 3) if best else 0.0,
                "applied": applied,
                "reason": reason,
            }
        )
    earliest = min((float(clip["start"]) + offsets.get(i, 0.0) for i, track in enumerate(tracks) for clip in track["clips"]), default=0.0)
    lift = math.ceil(-earliest * fps - 1e-6) / fps if earliest < -1e-6 else 0.0
    for index, track in enumerate(tracks):
        shift = offsets.get(index, 0.0) + lift
        for clip in track["clips"] if shift else []:
            _put(clip, float(clip["start"]) + shift, fps)
    return {"angles": report}


def run(project: dict, command: dict, report=None, cancelled=lambda: False) -> dict:
    """Both parts at once, for a caller that holds the document."""
    return place(project, command, find(copy.deepcopy(project), command, report, cancelled))
