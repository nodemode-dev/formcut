import copy
import itertools
import math
import shutil
import tempfile
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from . import agent_access, clip_sync, jobs, rates, store
from .catalogue import catalogue
from .media import ingest_path, list_media
from .orchestration import SessionInput, note_operation, open_session
from .read_methods import READ_METHODS
from .render_api import RenderInput, export
from .render_document import fits_track, track_kind, validate_document
from .timing import source_time, speed_at
from .trim_edits import fit_to_fill, trim

router = APIRouter(prefix="/api/rpc", tags=["automation"])
_lock = threading.RLock()
_history = {}
_redo = {}


def _stored(project: dict) -> dict:
    """The document as it is kept: checked, with the project's own frame format, not the open sequence's."""
    checked = validate_document(project)
    for field in ("width", "height", "fps"):
        if checked["timelines"][checked["activeTimeline"]].get(field):
            if field in project:
                checked[field] = project[field]
            else:
                checked.pop(field)
    return checked


def _partner(timeline: dict, clip: dict) -> tuple[dict, dict] | None:
    """A picture's detached sound or a sound's picture, while they are linked and the partner's track is not locked."""
    for track in timeline["tracks"]:
        for other in track["clips"]:
            if other is clip:
                continue
            linked = (clip.get("detachedFrom") and not clip.get("unlinked") and other["id"] == clip["detachedFrom"]) or (
                other.get("detachedFrom") == clip["id"] and not other.get("unlinked")
            )
            if linked:
                return None if track.get("locked") else (track, other)
    return None


TIMELINE_LIMIT = 13
MIXER_TRACK = {"gain", "pan", "inserts", "sends", "output"}
MIXER_BUS = {"name", "gain", "pan", "inserts", "muted"}
MIXER_MASTER = {"gain", "pan", "inserts"}


def _grid(seconds: float, clip: dict, timeline: dict, project: dict) -> float:
    """A time on the frame grid, or on the sample grid for sound: where the window puts cuts and moves."""
    step = 48000 if clip.get("kind") == "audio" else float(rates.exact(timeline.get("fps") or project.get("fps") or 30))
    return math.floor(seconds * step + 0.5) / step


def _drop_animation(clip: dict, slot: str) -> None:
    if clip.get("animations"):
        kept = {name: value for name, value in clip["animations"].items() if name != slot}
        if kept:
            clip["animations"] = kept
        else:
            clip.pop("animations")


def _cut_start(clip: dict) -> None:
    """What belonged to the old head does not follow a new one."""
    clip["fadeIn"] = 0
    clip.pop("transitionIn", None)
    _drop_animation(clip, "in")


def _cut_end(clip: dict) -> None:
    clip["fadeOut"] = 0
    _drop_animation(clip, "out")


def _tail(clip: dict, offset: float) -> dict:
    """The part of a clip from `offset` (clip seconds) on, as clip.split makes it, with a new id."""
    tail = copy.deepcopy(clip)
    tail.update(id=uuid.uuid4().hex, start=clip["start"] + offset, duration=clip["duration"] - offset, sourceIn=source_time(clip, offset))
    _cut_start(tail)
    if clip.get("speedCurve"):
        tail["speedCurve"] = [{"t": 0, "speed": speed_at(clip, offset)}] + [
            {"t": p["t"] - offset, "speed": p["speed"]} for p in clip["speedCurve"] if p["t"] > offset
        ]
    tail["keyframes"] = [{**k, "t": k["t"] - offset} for k in clip.get("keyframes", [])]
    return tail


def _carve(track: dict, start: float, end: float) -> None:
    """Empties [start, end) on one track, cutting the clips that cross either edge, as the window's overwrite does."""
    kept = []
    for clip in track["clips"]:
        clip_end = clip["start"] + clip["duration"]
        if clip_end <= start + 1e-6 or clip["start"] >= end - 1e-6:
            kept.append(clip)
        elif clip["start"] >= start - 1e-6 and clip_end <= end + 1e-6:
            continue
        elif clip["start"] < start - 1e-6:
            if clip_end > end + 1e-6:
                kept.append(_tail(clip, end - clip["start"]))
            clip["duration"] = start - clip["start"]
            _cut_end(clip)
            kept.append(clip)
        else:
            tail = _tail(clip, end - clip["start"])
            tail["id"] = clip["id"]
            kept.append(tail)
    track["clips"] = sorted(kept, key=lambda c: c["start"])


def _place(project: dict, timeline: dict, command: dict) -> dict:
    """edit.insert and edit.overwrite: a clip at its start on one track, and optionally its sound on another."""
    tracks = timeline["tracks"]
    clip = copy.deepcopy(command["clip"])
    clip.setdefault("id", uuid.uuid4().hex)
    index = int(command.get("track", 0))
    if not 0 <= index < len(tracks) or tracks[index].get("locked"):
        raise ValueError("The target track is missing or locked")
    if float(clip.get("duration", 0)) <= 0.01:
        raise ValueError("The source range is empty")
    if not fits_track(clip, tracks[index]):
        raise ValueError("Audio goes on an audio track and pictures on a video track")
    places = [(tracks[index], clip)]
    patch = command.get("sound")
    if isinstance(patch, dict):
        sound_index = int(patch.get("track", -1))
        if not 0 <= sound_index < len(tracks) or sound_index == index or tracks[sound_index].get("locked"):
            raise ValueError("The sound's track is missing, locked or the picture's own")
        sound = copy.deepcopy(patch.get("clip") or {**clip, "kind": "audio", "filmstrip": False})
        sound.update(id=uuid.uuid4().hex, detachedFrom=clip["id"], start=clip["start"], duration=clip["duration"])
        if not fits_track(sound, tracks[sound_index]):
            raise ValueError("Audio goes on an audio track and pictures on a video track")
        clip["muted"] = True
        places.append((tracks[sound_index], sound))
    at, length = float(clip["start"]), float(clip["duration"])
    if command["op"] == "edit.overwrite":
        for track, _placed in places:
            _carve(track, at, at + length)
    else:
        for track in tracks:
            if track.get("locked"):
                continue
            moved = []
            for each in track["clips"]:
                each_end = each["start"] + each["duration"]
                if each_end <= at + 1e-6:
                    moved.append(each)
                elif each["start"] >= at - 1e-6:
                    each["start"] = _grid(each["start"] + length, each, timeline, project)
                    moved.append(each)
                else:
                    tail = _tail(each, at - each["start"])
                    tail["start"] = _grid(at + length, each, timeline, project)
                    each["duration"] = at - each["start"]
                    _cut_end(each)
                    moved.extend([each, tail])
            track["clips"] = moved
    for track, placed in places:
        track["clips"].append(placed)
        track["clips"].sort(key=lambda c: c["start"])
    return {"clipId": clip["id"], "soundId": places[1][1]["id"] if len(places) > 1 else None}


def _nest(project: dict, timeline: dict, clip_ids: list, name, follow: bool) -> dict:
    """The clips become a new sequence, kept at their places relative to each other, and one clip plays it where they were."""
    if len(project["timelines"]) >= TIMELINE_LIMIT:
        raise ValueError("Thirteen timelines is the limit")
    tracks = timeline["tracks"]
    members = []
    for wanted in clip_ids:
        spot = next(((i, c) for i, t in enumerate(tracks) for c in t["clips"] if c["id"] == wanted), None)
        if spot and all(spot[1] is not other for _, other in members):
            members.append(spot)
    if follow:
        for _, clip in list(members):
            partner = _partner(timeline, clip)
            if partner and all(partner[1] is not other for _, other in members):
                members.append((tracks.index(partner[0]), partner[1]))
    if not members:
        raise ValueError("Name the clips to nest")
    if any(tracks[i].get("locked") for i, _ in members):
        raise ValueError("The track is locked")
    start = min(c["start"] for _, c in members)
    end = max(c["start"] + c["duration"] for _, c in members)
    used = sorted({i for i, _ in members})
    inner_tracks = []
    for i in used:
        made = {"id": uuid.uuid4().hex, "name": tracks[i].get("name", "Track"), "clips": []}
        for key in ("kind", "hidden", "muted"):
            if tracks[i].get(key):
                made[key] = tracks[i][key]
        inner_tracks.append(made)
    for i, clip in members:
        tracks[i]["clips"].remove(clip)
        clip["start"] = round((clip["start"] - start) * 100) / 100
        inner_tracks[used.index(i)]["clips"].append(clip)
    label = (str(name).strip()[:18] if isinstance(name, str) else "") or f"Nest {len(project['timelines']) + 1}"
    inner = {"id": uuid.uuid4().hex, "name": label, "tracks": inner_tracks}
    for key in ("width", "height", "fps", "folder"):
        if timeline.get(key):
            inner[key] = timeline[key]
    project["timelines"].append(inner)
    nested = {"id": uuid.uuid4().hex, "kind": "timeline", "timelineId": inner["id"], "label": label, "start": start}
    nested["duration"] = round((end - start) * 100) / 100
    tracks[used[0]]["clips"].append(nested)
    return {"clipId": nested["id"], "timelineId": inner["id"]}


def _imported(project: dict, incoming) -> dict:
    """timeline.import: a timeline read from an interchange file, added beside the others with fresh ids for it, its
    tracks, clips and markers (a sound's link to its picture kept), and opened, as the window's command does."""
    if not isinstance(incoming, dict) or not isinstance(incoming.get("tracks"), list) or not incoming["tracks"]:
        raise ValueError("The file holds no tracks")
    if len(project["timelines"]) >= TIMELINE_LIMIT:
        raise ValueError("Thirteen timelines is the limit")
    made = copy.deepcopy(incoming)
    made["id"] = uuid.uuid4().hex
    made["name"] = str(made.get("name") or f"Timeline {len(project['timelines']) + 1}")[:80]
    renamed = {}
    for track in made["tracks"]:
        track["id"] = uuid.uuid4().hex
        track["name"] = str(track.get("name") or "Track")
        track["clips"] = [dict(clip) for clip in track.get("clips") or [] if isinstance(clip, dict)]
        for clip in track["clips"]:
            renamed[clip.get("id")] = clip["id"] = uuid.uuid4().hex
    for track in made["tracks"]:
        for clip in track["clips"]:
            if clip.get("detachedFrom") in renamed:
                clip["detachedFrom"] = renamed[clip["detachedFrom"]]
    for marker in made.get("markers") or []:
        marker["id"] = uuid.uuid4().hex
    project["timelines"].append(made)
    project["activeTimeline"] = len(project["timelines"]) - 1
    return {"timelineId": made["id"], "index": project["activeTimeline"]}


def apply_edit(project: dict, command: dict):
    operation = command["op"]
    timeline = project["timelines"][int(command.get("timeline", project.get("activeTimeline", 0)))]
    track_index = int(command.get("track", 0))
    located = next(((t, c) for t in timeline["tracks"] for c in t["clips"] if c["id"] == command.get("clipId")), None)
    # a locked track keeps its clips, and takes none
    if operation.startswith("clip.") and (
        (located and located[0].get("locked")) or (operation in ("clip.add", "clip.move") and timeline["tracks"][track_index].get("locked"))
    ):
        raise ValueError("The clip's track is locked")
    if operation == "clip.add":
        clip = copy.deepcopy(command["clip"])
        clip.setdefault("id", uuid.uuid4().hex)
        if clip.get("kind") == "device":
            from .device_layer import normalised

            clip["device"] = normalised(clip.get("device") or {})
        if not fits_track(clip, timeline["tracks"][track_index]):
            raise ValueError("Audio goes on an audio track and pictures on a video track")
        timeline["tracks"][track_index]["clips"].append(clip)
    elif operation == "clip.remove":
        if not located:
            raise ValueError("Clip not found")
        partner = _partner(timeline, located[1]) if command.get("follow") else None
        if partner:
            partner[0]["clips"].remove(partner[1])
        located[0]["clips"].remove(located[1])
    elif operation == "clip.device":
        if not located or located[1].get("kind") != "device":
            raise ValueError("Device clip not found")
        from .device_layer import normalised

        merged = copy.deepcopy(located[1].get("device") or {})
        for key, value in (command.get("patch") or {}).items():
            if key in ("camera", "pose", "screens", "motion") and isinstance(value, dict):
                part = dict(merged.get(key) or {})
                for name, item in value.items():
                    if item is None:
                        part.pop(name, None)
                    else:
                        part[name] = item
                merged[key] = part
            elif value is None:
                merged.pop(key, None)
            else:
                merged[key] = value
        located[1]["device"] = normalised(merged)
    elif operation == "graphic.add":
        # 2.30.0: a graphic clip from a template (or a graphic given whole), its controls set, on a track or on a new
        # video track at the top
        from .graphics import check_graphic, from_template, set_values

        graphic = from_template(str(command["template"])) if command.get("template") else copy.deepcopy(command.get("graphic"))
        check_graphic(graphic)
        if command.get("values"):
            graphic = set_values(graphic, command["values"])
        if command.get("newTrack"):
            track = {"id": uuid.uuid4().hex, "name": str(command.get("trackName") or "Graphics")[:40], "clips": []}
            if any(t.get("kind") for t in timeline["tracks"]):
                track["kind"] = "video"
            timeline["tracks"].insert(0, track)
            track_index = 0
        clip = {
            "id": str(command.get("id") or uuid.uuid4().hex),
            "kind": "graphic",
            "label": str(graphic.get("name") or "Graphic")[:80],
            "start": float(command.get("start", 0)),
            "duration": float(command.get("duration", 5)),
            "graphic": graphic,
        }
        if not fits_track(clip, timeline["tracks"][track_index]):
            raise ValueError("A graphic goes on a video track")
        timeline["tracks"][track_index]["clips"].append(clip)
        return {"clipId": clip["id"], "track": track_index}
    elif operation == "graphic.set":
        if not located or located[1].get("kind") != "graphic":
            raise ValueError("Graphic clip not found")
        from .graphics import check_graphic, set_values

        graphic = copy.deepcopy(located[1].get("graphic") or {})
        layers = {layer["id"]: layer for layer in graphic.get("layers") or []}
        for layer_id, patch in (command.get("layers") or {}).items():
            if layer_id not in layers:
                raise ValueError(f"The graphic has no layer {layer_id}")
            for key, value in (patch or {}).items():
                if key in ("id", "type"):
                    raise ValueError("A layer's id and type stay as they are")
                if value is None:
                    layers[layer_id].pop(key, None)
                else:
                    layers[layer_id][key] = copy.deepcopy(value)
        if command.get("addLayer"):
            graphic["layers"].append(copy.deepcopy(command["addLayer"]))
        if command.get("removeLayer"):
            gone = command["removeLayer"]
            graphic["layers"] = [layer for layer in graphic["layers"] if layer["id"] != gone]
            graphic["controls"] = [c for c in graphic.get("controls") or [] if c.get("layer") != gone]
            for layer in graphic["layers"]:
                pin = layer.get("pin")
                if pin and gone in ([pin.get("to")] if isinstance(pin.get("to"), str) else pin.get("to") or []):
                    layer.pop("pin")
        if "controls" in command:
            graphic["controls"] = copy.deepcopy(command["controls"] or [])
        if command.get("values"):
            graphic = set_values(graphic, command["values"])
        check_graphic(graphic)
        located[1]["graphic"] = graphic
    elif operation == "clip.focus-motion":
        if not located:
            raise ValueError("Clip not found")
        from .focus_motion import CAMERA_PROPS, compose, compose_camera, merged_keyframes
        from .media import _find

        clip = located[1]
        canvas = (
            float(timeline.get("width") or project.get("width") or 1920),
            float(timeline.get("height") or project.get("height") or 1080),
        )
        if clip.get("kind") == "device":
            seed = command.get("seed")
            made = compose_camera(
                float(clip["duration"]),
                command["areas"],
                (clip.get("device") or {}).get("camera") or {},
                canvas[0] / canvas[1],
                str(command.get("speed") or "medium"),
                bool(command.get("loop")),
                int(seed) if seed is not None else None,
                float(command.get("margin", 0.08)),
                (clip.get("device") or {}).get("id"),
                (clip.get("device") or {}).get("pose") or {},
            )
            clip["keyframes"] = merged_keyframes(clip.get("keyframes") or [], made["keyframes"], CAMERA_PROPS)
            return
        record = _find(clip["mediaId"]) if clip.get("mediaId") else {}
        crop = clip.get("crop") or {}
        kept_w = 1 - float(crop.get("left") or 0) - float(crop.get("right") or 0)
        kept_h = 1 - float(crop.get("top") or 0) - float(crop.get("bottom") or 0)
        # the picture after the clip's crop, as the renderer places it (and the interface maps the areas)
        picture = (float(record.get("width") or canvas[0]) * kept_w, float(record.get("height") or canvas[1]) * kept_h)
        seed = command.get("seed")
        made = compose(
            float(clip["duration"]),
            canvas,
            picture,
            command["areas"],
            clip.get("transform") or {},
            str(command.get("speed") or "medium"),
            bool(command.get("loop")),
            int(seed) if seed is not None else None,
            float(command.get("margin", 0.08)),
        )
        clip["keyframes"] = merged_keyframes(clip.get("keyframes") or [], made["keyframes"])
    elif operation == "clip.update":
        if not located:
            raise ValueError("Clip not found")
        patch = command["patch"]
        if "id" in patch:
            raise ValueError("Clip identity cannot be changed")
        located[1].update(copy.deepcopy(patch))
    elif operation == "clip.move":
        if not located:
            raise ValueError("Clip not found")
        if not fits_track(located[1], timeline["tracks"][track_index]):
            raise ValueError("Audio goes on an audio track and pictures on a video track")
        partner = _partner(timeline, located[1]) if command.get("follow") else None
        start = _grid(float(command["start"]), located[1], timeline, project)
        if partner:
            moved = max(0.0, partner[1]["start"] + start - located[1]["start"])
            partner[1]["start"] = _grid(moved, partner[1], timeline, project)
        located[0]["clips"].remove(located[1])
        located[1]["start"] = start
        timeline["tracks"][track_index]["clips"].append(located[1])
    elif operation == "clip.split":
        if not located:
            raise ValueError("Clip not found")
        clip = located[1]
        at = _grid(float(command["time"]), clip, timeline, project)
        offset = at - clip["start"]
        if not 0 < offset < clip["duration"]:
            raise ValueError("Split must be inside the clip")
        tail = _tail(clip, offset)
        tail["start"] = at
        partner = _partner(timeline, clip) if command.get("follow") else None
        clip["duration"] = offset
        _cut_end(clip)
        located[0]["clips"].append(tail)
        if partner and 0 < _grid(float(command["time"]), partner[1], timeline, project) - partner[1]["start"] < partner[1]["duration"]:
            inner = {"op": "clip.split", "clipId": partner[1]["id"], "time": command["time"]}
            apply_edit(project, inner | ({"timeline": command["timeline"]} if "timeline" in command else {}))
            other = partner[0]["clips"][-1]
            if other.get("detachedFrom"):
                other["detachedFrom"] = tail["id"]
            else:
                tail["detachedFrom"] = other["id"]
    elif operation == "clips.move":
        tracks = timeline["tracks"]
        d_track = int(command.get("deltaTrack", 0))
        delta = float(command["deltaStart"])
        members = []
        for wanted in command["clipIds"]:
            spot = next(((i, t, c) for i, t in enumerate(tracks) for c in t["clips"] if c["id"] == wanted), None)
            if not spot:
                raise ValueError("Clip not found")
            members.append(spot)
        for index, track, clip in members:
            target = index + d_track
            if track.get("locked") or not 0 <= target < len(tracks) or tracks[target].get("locked") or clip["start"] + delta < 0:
                raise ValueError("Move lands on a locked track or before zero")
            if d_track and not fits_track(clip, tracks[target]):
                raise ValueError("Audio goes on an audio track and pictures on a video track")
        moving = [clip for _, _, clip in members]
        for _, _, clip in members if command.get("follow") else []:
            partner = _partner(timeline, clip)
            if partner and all(partner[1] is not other for other in moving) and partner[1]["start"] + delta >= 0:
                partner[1]["start"] = _grid(partner[1]["start"] + delta, partner[1], timeline, project)
                moving.append(partner[1])
        for index, track, clip in members:
            if d_track:
                track["clips"].remove(clip)
                tracks[index + d_track]["clips"].append(clip)
            clip["start"] = max(0.0, _grid(clip["start"] + delta, clip, timeline, project))
    elif operation == "clips.remove":
        tracks = timeline["tracks"]
        for wanted in command["clipIds"]:
            spot = next(((t, c) for t in tracks if not t.get("locked") for c in t["clips"] if c["id"] == wanted), None)
            if spot:
                partner = _partner(timeline, spot[1]) if command.get("follow") else None
                spot[0]["clips"].remove(spot[1])
                if partner and partner[1] in partner[0]["clips"]:
                    partner[0]["clips"].remove(partner[1])
    elif operation == "clips.duplicate":
        tracks = timeline["tracks"]
        made = []
        for wanted in command["clipIds"]:
            spot = next(((t, c) for t in tracks if not t.get("locked") for c in t["clips"] if c["id"] == wanted), None)
            if not spot:
                continue
            twin = copy.deepcopy(spot[1])
            twin["id"] = uuid.uuid4().hex
            twin["start"] = spot[1]["start"] + spot[1]["duration"]
            spot[0]["clips"].append(twin)
            made.append(twin["id"])
        return {"clipIds": made}
    elif operation == "clips.add":
        tracks = timeline["tracks"]
        made = []
        for entry in command["entries"]:
            index = int(entry["track"])
            if not 0 <= index < len(tracks) or tracks[index].get("locked") or not fits_track(entry["clip"], tracks[index]):
                continue
            clip = copy.deepcopy(entry["clip"])
            clip.setdefault("id", uuid.uuid4().hex)
            tracks[index]["clips"].append(clip)
            made.append(clip["id"])
        return {"clipIds": made}
    elif operation == "clips.split":
        tracks = timeline["tracks"]
        made = []
        for wanted in command["clipIds"]:
            spot = next(((t, c) for t in tracks if not t.get("locked") for c in t["clips"] if c["id"] == wanted), None)
            if not spot:
                continue
            track, clip = spot
            at = _grid(float(command["time"]), clip, timeline, project)
            offset = at - clip["start"]
            if not 0.1 - 1e-6 <= offset <= clip["duration"] - 0.1 + 1e-6:
                continue
            tail = _tail(clip, offset)
            tail["start"] = at
            clip["duration"] = offset
            _cut_end(clip)
            track["clips"].append(tail)
            made.append(tail["id"])
        return {"clipIds": made}
    elif operation == "clip.rejoin":
        tracks = timeline["tracks"]
        wanted = list(command["clipIds"])
        if len(wanted) < 2:
            raise ValueError("Select two or more pieces to rejoin")
        spots = []
        for cid in wanted:
            spot = next(((i, t, c) for i, t in enumerate(tracks) for c in t["clips"] if c["id"] == cid), None)
            if not spot:
                raise ValueError("Clip not found")
            spots.append(spot)
        track_index = spots[0][0]
        if any(s[0] != track_index for s in spots):
            raise ValueError("Pieces must sit on one track")
        if tracks[track_index].get("locked"):
            raise ValueError("The track is locked")
        ordered = sorted((s[2] for s in spots), key=lambda c: c["start"])
        media = ordered[0].get("mediaId")
        if any(c.get("mediaId") != media for c in ordered):
            raise ValueError("Pieces must share the same media")
        speed = ordered[0].get("speed", 1)
        if any(c.get("speedCurve") or c.get("speed", 1) != speed for c in ordered):
            raise ValueError("Pieces must play at the same constant speed")
        for prev, nxt in itertools.pairwise(ordered):
            if abs(prev["start"] + prev["duration"] - nxt["start"]) > 0.02:
                raise ValueError("Pieces must touch on the timeline")
            if abs(source_time(prev, prev["duration"]) - nxt.get("sourceIn", 0)) > 0.02:
                raise ValueError("Pieces must continue the same source range")
        first, last = ordered[0], ordered[-1]
        at = first["duration"]
        merged = list(first.get("keyframes") or [])
        for piece in ordered[1:]:
            merged.extend({**copy.deepcopy(k), "t": k["t"] + at} for k in piece.get("keyframes") or [])
            at += piece["duration"]
        first["duration"] = last["start"] + last["duration"] - first["start"]
        if merged:
            first["keyframes"] = sorted(merged, key=lambda k: k["t"])
        else:
            first.pop("keyframes", None)
        first["fadeOut"] = last.get("fadeOut", 0)
        gone = {c["id"] for c in ordered[1:]}
        tracks[track_index]["clips"] = [c for c in tracks[track_index]["clips"] if c["id"] not in gone]
    elif operation == "clip.freeze-insert":
        if not located:
            raise ValueError("Clip not found")
        track, clip = located
        hold = max(0.1, float(command.get("hold", 3)))
        cut = _grid(float(command["time"]), clip, timeline, project)
        offset = cut - clip["start"]
        if not 0.1 - 1e-6 <= offset <= clip["duration"] - 0.1 + 1e-6:
            raise ValueError("Place the time inside the clip")
        tail = _tail(clip, offset)
        tail["start"] = _grid(cut + hold, clip, timeline, project)
        hold = tail["start"] - cut
        clip["duration"] = offset
        _cut_end(clip)
        for other in track["clips"]:
            if other is not clip and other["start"] >= cut - 0.005:
                other["start"] = _grid(other["start"] + hold, other, timeline, project)
        still = {
            "id": uuid.uuid4().hex,
            "kind": "image",
            "label": str(command.get("label", "Freeze frame")),
            "mediaId": str(command["mediaId"]),
            "start": cut,
            "duration": hold,
        }
        if clip.get("transform"):
            still["transform"] = copy.deepcopy(clip["transform"])
        track["clips"].extend([still, tail])
        return {"stillId": still["id"], "tailId": tail["id"]}
    elif operation == "clip.detach":
        if not located:
            raise ValueError("Clip not found")
        _, clip = located
        audio = copy.deepcopy(clip)
        audio.update(
            id=uuid.uuid4().hex,
            kind="audio",
            mediaId=str(command["mediaId"]),
            label=str(command.get("label", clip.get("label", "Audio"))),
            muted=False,
            detachedFrom=clip["id"],
        )
        for key in ("effects", "effectId", "cutout", "shaderId", "lutId", "colour", "crop"):
            audio.pop(key, None)
        target = next((t for t in timeline["tracks"] if track_kind(t) == "audio" and not t.get("locked")), None)
        if target is None:
            target = {"id": uuid.uuid4().hex, "name": "Audio", "clips": []}
            if any(t.get("kind") for t in timeline["tracks"]):
                target["kind"] = "audio"
            timeline["tracks"].append(target)
        target["clips"].append(audio)
        clip["muted"] = True
        return {"audioId": audio["id"]}
    elif operation == "clip.ripple-delete":
        if not located:
            raise ValueError("Clip not found")
        track, clip = located
        span = clip["duration"]
        partner = _partner(timeline, clip) if command.get("follow") else None
        for held, gone in [(track, clip)] + ([partner] if partner else []):
            at = gone["start"]
            held["clips"].remove(gone)
            for other in held["clips"]:
                if other["start"] >= at:
                    other["start"] = _grid(max(0.0, other["start"] - span), other, timeline, project)
    elif operation in clip_sync.OPERATIONS:
        return clip_sync.run(project, command)
    elif operation == "timeline.cut-range":
        # Extract over RPC: a span leaves every track, clips inside
        # it go, clips straddling it are cut into a head and a tail, and what
        # follows moves back by the length, the interface's own command.
        start, end = (_grid(float(edge), {}, timeline, project) for edge in sorted((command["start"], command["end"]), key=float))
        length = end - start
        if length <= 0.01:
            raise ValueError("A cut range needs a length")
        for track in timeline["tracks"]:
            if track.get("locked"):
                continue
            kept = []
            for clip in track["clips"]:
                clip_end = clip["start"] + clip["duration"]
                if clip_end <= start + 1e-6:
                    kept.append(clip)
                elif clip["start"] >= end - 1e-6:
                    clip["start"] = _grid(clip["start"] - length, clip, timeline, project)
                    kept.append(clip)
                elif clip["start"] >= start - 1e-6 and clip_end <= end + 1e-6:
                    continue
                elif clip["start"] < start and clip_end > end:
                    tail = _tail(clip, end - clip["start"])
                    tail.update(start=start, duration=max(0.05, clip_end - end))
                    clip["duration"] = max(0.05, start - clip["start"])
                    _cut_end(clip)
                    kept += [clip, tail]
                elif clip["start"] < start:
                    clip["duration"] = max(0.05, start - clip["start"])
                    _cut_end(clip)
                    kept.append(clip)
                else:
                    offset = end - clip["start"]
                    clip["sourceIn"] = source_time(clip, offset)
                    clip["keyframes"] = [{**k, "t": k["t"] - offset} for k in clip.get("keyframes", [])]
                    if clip.get("speedCurve"):
                        clip["speedCurve"] = [{"t": 0, "speed": speed_at(clip, offset)}] + [
                            {"t": p["t"] - offset, "speed": p["speed"]} for p in clip["speedCurve"] if p["t"] > offset
                        ]
                    clip["duration"] = max(0.05, clip_end - end)
                    clip["start"] = start
                    _cut_start(clip)
                    kept.append(clip)
            track["clips"] = kept
    elif operation == "clip.speed-curve":
        if not located:
            raise ValueError("Clip not found")
        _, clip = located
        points = command.get("points")
        if points is None:
            clip.pop("speedCurve", None)
        else:
            if not isinstance(points, list) or not points:
                raise ValueError("A speed curve needs points")
            clip["speedCurve"] = [{"t": float(p["t"]), "speed": float(p["speed"])} for p in points]
    elif operation == "clip.pin-corner":
        # a hand edit of an applied corner pin: one corner on the frame at t (the clip's own seconds), or reset
        from .pin_edit import edit_corner, reset_corner

        pin = located[1].get("cornerPin") if located else None
        fps = float(timeline.get("fps") or project.get("fps") or 30)
        corner, t = command.get("corner"), float(command.get("t") or 0)
        if command.get("reset"):
            located[1]["cornerPin"] = reset_corner(pin, t, corner, fps)
        else:
            located[1]["cornerPin"] = edit_corner(pin, t, corner, command.get("x"), command.get("y"), fps)
    elif operation == "clip.animations":
        if not located:
            raise ValueError("Clip not found")
        _, clip = located
        slots = command.get("animations")
        if slots is None:
            clip.pop("animations", None)
        else:
            clip["animations"] = slots
    elif operation == "clip.reattach":
        if not located:
            raise ValueError("Clip not found")
        _, picked = located
        every = [(t, c) for t in timeline["tracks"] for c in t["clips"]]
        if picked.get("detachedFrom"):
            audio_spot = next(((t, c) for t, c in every if c is picked), None)
            video_spot = next(((t, c) for t, c in every if c["id"] == picked["detachedFrom"]), None)
        else:
            video_spot = next(((t, c) for t, c in every if c is picked), None)
            audio_spot = next(((t, c) for t, c in every if c.get("detachedFrom") == picked["id"]), None)
        if not audio_spot or not video_spot:
            raise ValueError("No detached sound belongs to this clip")
        audio_spot[0]["clips"].remove(audio_spot[1])
        video_spot[1].pop("muted", None)
    elif operation == "clips.mute":
        tracks = timeline["tracks"]
        muted = bool(command["muted"])
        for wanted in command["clipIds"]:
            spot = next((c for t in tracks if not t.get("locked") for c in t["clips"] if c["id"] == wanted), None)
            if spot is not None:
                if muted:
                    spot["muted"] = True
                else:
                    spot.pop("muted", None)
    elif operation == "track.add":
        made = {"id": uuid.uuid4().hex, "name": command.get("name", "Track"), "clips": []}
        kind = command.get("kind")
        if kind is None:
            timeline["tracks"].append(made)
        elif kind in ("video", "audio"):
            made["kind"] = kind
            timeline["tracks"].insert(len(timeline["tracks"]) if kind == "audio" else 0, made)
        else:
            raise ValueError("A track kind is video or audio")
        return {"trackIndex": timeline["tracks"].index(made)}
    elif operation == "track.update":
        if not 0 <= track_index < len(timeline["tracks"]):
            raise ValueError("Track not found")
        target = timeline["tracks"][track_index]
        patch = command.get("patch") or {}
        unknown = set(patch) - {"name", "locked", "hidden", "muted", "magnetic", "solo", "kind"}
        if unknown:
            raise ValueError(f"Unknown track setting: {', '.join(sorted(unknown))}")
        if "name" in patch:
            target["name"] = str(patch["name"]).strip()[:120] or "Track"
        for key in ("locked", "hidden", "muted", "magnetic", "solo"):
            if key in patch:
                target[key] = bool(patch[key])
        if "kind" in patch:
            if patch["kind"] is None:
                target.pop("kind", None)
            elif patch["kind"] not in ("video", "audio"):
                raise ValueError("A track kind is video or audio")
            elif any((clip.get("kind") == "audio") != (patch["kind"] == "audio") for clip in target["clips"]):
                raise ValueError("Audio goes on an audio track and pictures on a video track")
            else:
                target["kind"] = patch["kind"]
    elif operation in ("clip.link", "clip.unlink"):
        if not located:
            raise ValueError("Clip not found")
        clip = located[1]
        sound = (
            clip
            if clip.get("detachedFrom")
            else next((c for t in timeline["tracks"] for c in t["clips"] if c.get("detachedFrom") == clip["id"]), None)
        )
        if sound is None:
            raise ValueError("No detached sound belongs to this clip")
        if operation == "clip.unlink":
            sound["unlinked"] = True
        else:
            sound.pop("unlinked", None)
    elif operation == "marker.add":
        markers = timeline.setdefault("markers", [])
        if len(markers) >= 512:
            raise ValueError("Marker limit reached")
        marker = {"id": uuid.uuid4().hex, "t": round(max(0.0, float(command.get("t") or 0)), 3)}
        if isinstance(command.get("colour"), str):
            marker["colour"] = command["colour"][:16]
        if isinstance(command.get("note"), str):
            marker["note"] = command["note"][:400]
        markers.append(marker)
        markers.sort(key=lambda entry: entry["t"])
    elif operation == "marker.remove":
        timeline["markers"] = [entry for entry in timeline.get("markers", []) if entry.get("id") != command.get("id")]
    elif operation == "marker.update":
        marker = next((entry for entry in timeline.get("markers", []) if entry.get("id") == command.get("id")), None)
        if marker is None:
            raise ValueError("No such marker")
        if command.get("t") is not None:
            marker["t"] = round(max(0.0, float(command["t"])), 3)
        if isinstance(command.get("colour"), str):
            marker["colour"] = command["colour"][:16]
        if isinstance(command.get("note"), str):
            marker["note"] = command["note"][:400]
        timeline["markers"].sort(key=lambda entry: entry["t"])
    elif operation == "track.remove":
        if len(timeline["tracks"]) < 2:
            raise ValueError("Keep at least one track")
        timeline["tracks"].pop(track_index)
    elif operation == "timeline.add":
        project["timelines"].append(
            {
                "id": uuid.uuid4().hex,
                "name": command.get("name", "Timeline"),
                "tracks": [{"id": uuid.uuid4().hex, "name": "Video", "clips": []}],
            }
        )
    elif operation in ("edit.insert", "edit.overwrite"):
        return _place(project, timeline, command)
    elif operation in ("edit.roll", "edit.slip", "edit.slide", "edit.ripple"):
        # The Pro tab's trims (trim_edits.py, the window's trim-edits.ts twin), on the clip's own track.
        if not located:
            raise ValueError("Clip not found")
        if located[0].get("locked"):
            raise ValueError("The clip's track is locked")
        located[0]["clips"] = trim(
            located[0]["clips"], command["clipId"], operation[5:], command.get("delta", 0), str(command.get("edge", "out"))
        )
    elif operation == "edit.lift":
        # [start, end) taken out of every unlocked track (or the ones listed), leaving the gap: the window's lift.
        start, end = sorted((float(command["start"]), float(command["end"])))
        if end - start <= 0.01:
            raise ValueError("A lift range needs a length")
        listed = command.get("tracks")
        for index, track in enumerate(timeline["tracks"]):
            if not track.get("locked") and (not isinstance(listed, list) or index in listed):
                _carve(track, start, end)
    elif operation == "edit.fit":
        # A four-point edit: the clip's source [sourceIn, sourceOut) retimed to fill [clip.start, end), placed as an
        # overwrite (the default) or an insert.
        mode = str(command.get("mode", "overwrite"))
        if mode not in ("overwrite", "insert"):
            raise ValueError('A four-point edit\'s mode is "overwrite" or "insert"')
        fitted = fit_to_fill(command["clip"], float(command["sourceOut"]), float(command["end"]))
        sound = command.get("sound")
        if isinstance(sound, dict) and isinstance(sound.get("clip"), dict):
            sound = {**sound, "clip": {**sound["clip"], "speed": fitted["speed"]}}
        return _place(project, timeline, {**command, "op": f"edit.{mode}", "clip": fitted, "sound": sound})
    elif operation == "timeline.import":
        # The read timeline rides in "imported": "timeline" is every command's index of the timeline it edits.
        return _imported(project, command.get("imported"))
    elif operation == "bus.add":
        buses = timeline.setdefault("buses", [])
        if len(buses) >= 16:
            raise ValueError("A sequence has at most 16 buses")
        bus = {"id": uuid.uuid4().hex, "name": str(command.get("name") or f"Bus {len(buses) + 1}")[:40]}
        buses.append(bus)
        return {"busId": bus["id"]}
    elif operation == "bus.remove":
        wanted = command.get("bus")
        timeline["buses"] = [bus for bus in timeline.get("buses") or [] if bus.get("id") != wanted]
        for track in timeline["tracks"]:
            if track.get("output") == wanted:
                track.pop("output", None)
            if track.get("sends"):
                track["sends"] = [send for send in track["sends"] if send.get("bus") != wanted] or None
                if track["sends"] is None:
                    track.pop("sends")
        if not timeline["buses"]:
            timeline.pop("buses")
    elif operation == "mixer.set":
        target = command.get("target", "track")
        allowed = {"track": MIXER_TRACK, "bus": MIXER_BUS, "master": MIXER_MASTER}.get(target)
        if allowed is None:
            raise ValueError("The mixer target is track, bus or master")
        if target == "track":
            strip = timeline["tracks"][track_index] if 0 <= track_index < len(timeline["tracks"]) else None
        elif target == "bus":
            strip = next((bus for bus in timeline.get("buses") or [] if bus.get("id") == command.get("bus")), None)
        else:
            strip = timeline.setdefault("master", {})
        if strip is None:
            raise ValueError(f"No such {target}")
        patch = command.get("patch") or {}
        unknown = set(patch) - allowed
        if unknown:
            raise ValueError(f"Unknown {target} setting: {', '.join(sorted(unknown))}")
        for key, value in patch.items():
            if value is None or (key == "output" and value == "master"):
                strip.pop(key, None)
            else:
                strip[key] = copy.deepcopy(value)
        if target == "master" and not strip:
            timeline.pop("master", None)
    elif operation == "timeline.nest":
        return _nest(project, timeline, list(command.get("clipIds") or []), command.get("name"), bool(command.get("follow")))
    elif operation == "timeline.duplicate":
        index = int(command.get("index", project.get("activeTimeline", 0)))
        if not 0 <= index < len(project["timelines"]):
            raise ValueError("No such timeline")
        if len(project["timelines"]) >= TIMELINE_LIMIT:
            raise ValueError("Thirteen timelines is the limit")
        copy_of = copy.deepcopy(project["timelines"][index])
        copy_of["id"] = uuid.uuid4().hex
        copy_of["name"] = f"{str(copy_of.get('name', 'Timeline'))[:13]} copy"
        renamed = {}
        for track in copy_of["tracks"]:
            track["id"] = uuid.uuid4().hex
            for clip in track["clips"]:
                renamed[clip["id"]] = clip["id"] = uuid.uuid4().hex
        for track in copy_of["tracks"]:
            for clip in track["clips"]:
                if clip.get("detachedFrom") in renamed:
                    clip["detachedFrom"] = renamed[clip["detachedFrom"]]
        for marker in copy_of.get("markers") or []:
            marker["id"] = uuid.uuid4().hex
        project["timelines"].insert(index + 1, copy_of)
        if project.get("activeTimeline", 0) > index:
            project["activeTimeline"] = project.get("activeTimeline", 0) + 1
        return {"timelineId": copy_of["id"], "index": index + 1}
    elif operation == "timeline.update":
        index = int(command.get("index", project.get("activeTimeline", 0)))
        if not 0 <= index < len(project["timelines"]):
            raise ValueError("No such timeline")
        target = project["timelines"][index]
        patch = command.get("patch") or {}
        unknown = set(patch) - {"name", "folder"}
        if unknown:
            raise ValueError(f"Unknown timeline setting: {', '.join(sorted(unknown))}")
        if isinstance(patch.get("name"), str) and patch["name"].strip():
            target["name"] = patch["name"].strip()[:18]
        if "folder" in patch:
            folder = patch["folder"].strip()[:40] if isinstance(patch["folder"], str) else ""
            if folder:
                target["folder"] = folder
            else:
                target.pop("folder", None)
    elif operation == "project.settings":
        allowed = {"title", "width", "height", "fps", "activeTimeline"}
        if set(command["patch"]) - allowed:
            raise ValueError("Unknown project setting")
        patch = dict(command["patch"])
        if "fps" in patch:
            patch["fps"] = rates.number(rates.exact(patch["fps"]))
        if "activeTimeline" in patch:
            project["activeTimeline"] = patch["activeTimeline"]
            timeline = project["timelines"][int(command.get("timeline", patch["activeTimeline"]))]
        for field in ("width", "height", "fps"):
            # with several sequences the format is the open one's own, as in the window
            if field in patch and len(project["timelines"]) > 1:
                timeline[field] = patch.pop(field)
            elif field in patch:
                timeline.pop(field, None)
        project.update(patch)
    elif operation == "project.background":
        fill = command.get("background")
        if not fill:
            project.pop("background", None)
        elif isinstance(fill, dict) and fill.get("type") in ("colour", "gradient", "image", "blur"):
            project["background"] = copy.deepcopy(fill)
        else:
            raise ValueError("A background type is colour, gradient, image or blur")
    else:
        raise ValueError("Unknown editing command")


_cadence_jobs: dict[str, str] = {}


def _cadence_job(media_ids: list[str]) -> str | None:
    """The cadence job already measuring any of these media, so a repeated call waits on it rather than starting
    another; a job that failed raises its reason once (the next call measures again)."""
    with _lock:
        known = {media_id: _cadence_jobs.get(media_id) for media_id in media_ids}
    for media_id, job_id in known.items():
        if not job_id:
            continue
        try:
            state = jobs.status(job_id)
        except HTTPException:
            state = {"status": "gone"}
        if state["status"] in ("queued", "running"):
            return job_id
        with _lock:
            _cadence_jobs.pop(media_id, None)
        if state["status"] == "error":
            raise ValueError(f"measuring the cadence failed: {state.get('error') or 'unknown error'}")
    return None


def dispatch(method: str, params: dict):
    # An orchestrator identifies itself once and then passes its session id with
    # each call, so the person in front of the app can see who is driving and
    # what they are doing. An anonymous caller still works; it is just unnamed.
    session_id = params.get("session") if isinstance(params, dict) else None
    if method != "capabilities":
        note_operation(session_id, method, {"project": params.get("id")} if isinstance(params, dict) and params.get("id") else None)
    if method == "session.hello":
        return open_session(SessionInput(name=str(params.get("name") or "orchestrator"), agent=params.get("agent")))
    if method == "captions.import":
        from .subtitles import parse

        cues = parse(str(params.get("text") or ""))
        if not cues:
            raise ValueError("No cues found: expected SRT or WebVTT text")
        return {"cues": [cue.model_dump() for cue in cues]}
    if method == "timeline.export":
        from .interchange import export_document

        project = store.get_project(str(params.get("id") or ""))
        if not project:
            raise ValueError("Project not found")
        try:
            return export_document(str(params.get("format") or "otio"), project, params.get("timeline"), int(params.get("track") or 0))
        except LookupError as exc:
            raise ValueError(str(exc)) from None
    if method == "timeline.import":
        # A timeline read from an interchange file and added to the project as one edit (revision checked, undoable),
        # with the report of what the file held that formcut could not carry.
        from .interchange import import_document

        try:
            read, report = import_document(str(params.get("format") or ""), str(params.get("text") or ""), float(params.get("fps") or 30))
        except LookupError as exc:
            raise ValueError(str(exc)) from None
        edit = {key: params[key] for key in ("id", "revision", "session") if key in params}
        saved = dispatch("project.edit", {**edit, "commands": [{"op": "timeline.import", "imported": read}]})
        index = int(saved.get("activeTimeline", 0))
        added = saved["timelines"][index]
        clips = sum(len(track.get("clips") or []) for track in added["tracks"])
        return {
            "revision": saved.get("revision"),
            "timelineId": added["id"],
            "index": index,
            "name": added.get("name"),
            "clips": clips,
            "report": report,
        }
    if method == "captions.export":
        from .subtitles import Cue, write

        fmt = "vtt" if params.get("format") == "vtt" else "srt"
        with _lock:
            project = store.get_project(str(params.get("id") or ""))
        if not project:
            raise ValueError("Project not found")
        tracks = project["timelines"][project.get("activeTimeline", 0)]["tracks"]
        track = int(params.get("track") or 0)
        if not 0 <= track < len(tracks):
            raise ValueError("No such track")
        clips = [c for c in tracks[track]["clips"] if c.get("kind") == "text"]
        cues = [
            Cue(start=c["start"], end=c["start"] + c["duration"], text=c.get("textStyle", {}).get("content", ""))
            for c in clips
            if c.get("textStyle", {}).get("content")
        ]
        if not cues:
            raise ValueError("No captions on that track")
        return {"format": fmt, "text": write(cues, fmt), "count": len(cues)}
    if method == "timeline.cuts":
        import numpy as np

        from .media import MEDIA_DIR
        from .speech import CACHE as SPEECH_CACHE
        from .speech import check_cuts, voice_map

        project_id = str(params.get("id") or "")
        project = store.get_project(project_id)
        if not project:
            raise ValueError("Project not found")
        timeline = project["timelines"][int(project.get("activeTimeline", 0))]
        sounding = [
            c
            for track in timeline["tracks"]
            for c in track["clips"]
            if c.get("kind") in ("audio", "video") and c.get("mediaId") and not c.get("muted") and not track.get("muted")
        ]
        missing = sorted({c["mediaId"] for c in sounding if not (SPEECH_CACHE / f"{c['mediaId']}.npy").exists()})
        if missing:
            sources = {m: next(iter(MEDIA_DIR.glob(f"{m}.*")), None) for m in missing}
            if None in sources.values():
                raise ValueError("Media file is missing")

            def listen(job_id, report, cancelled):
                for media_id, path in sources.items():
                    voice_map(media_id, path, report, cancelled)
                return {"measured": list(sources)}

            job = jobs.submit("voice", listen)
            message = "measuring where the sources' speech is; call again once that job is done"
            return {"measuring": missing, "job_id": job["job_id"], "message": message}
        rows = []
        for clip in sounding:
            probabilities = np.load(SPEECH_CACHE / f"{clip['mediaId']}.npy")
            begin = float(clip.get("sourceIn", 0))
            end = begin + float(clip["duration"]) * float(clip.get("speed", 1))
            for edge, at, timeline_at in (("in", begin, clip["start"]), ("out", end, clip["start"] + clip["duration"])):
                (row,) = check_cuts(probabilities, [at])
                rows.append({"clip": clip["id"], "label": clip.get("label"), "edge": edge, "timeline_time": round(timeline_at, 3), **row})
        return {"cuts": rows, "unsafe": sum(not r["safe"] for r in rows)}
    if method == "timeline.frames":
        from .cadence import cached, cadence_map, solve_clip
        from .media import MEDIA_DIR, _find

        project_id = str(params.get("id") or "")
        project = store.get_project(project_id)
        if not project:
            raise ValueError("Project not found")
        timeline = project["timelines"][int(project.get("activeTimeline", 0))]
        rate = float(params.get("rate") or timeline.get("fps") or project["fps"])
        clips = [c for track in timeline["tracks"] for c in track["clips"] if c.get("kind") == "video" and c.get("mediaId")]
        maps = {m: cached(m) for m in {c["mediaId"] for c in clips}}  # a map that does not read back whole is measured again
        missing = sorted(m for m, found in maps.items() if found is None)
        if missing:
            sources = {m: next(iter(MEDIA_DIR.glob(f"{m}.*")), None) for m in missing}
            if None in sources.values():
                raise ValueError("Media file is missing")

            def measure(job_id, report, cancelled):
                for media_id, path in sources.items():
                    cadence_map(media_id, path, report, cancelled)
                return {"measured": list(sources)}

            # The lookup, the submit and the record are one step under the engine's lock (taken before jobs' own,
            # which never calls back here), so two calls at once start one job between them.
            with _lock:
                running = _cadence_job(missing)
                if running:
                    message = "still measuring the sources' cadence; call again once that job is done"
                    return {"measuring": missing, "job_id": running, "message": message}
                job = jobs.submit("cadence", measure)
                for media_id in missing:
                    _cadence_jobs[media_id] = job["job_id"]
            message = "measuring the sources' cadence; call again once that job is done"
            return {"measuring": missing, "job_id": job["job_id"], "message": message}
        rows, commands = [], []
        for clip in clips:
            solved = solve_clip(clip, rate, float(_find(clip["mediaId"]).get("fps") or rate), maps[clip["mediaId"]])
            rows.append({"clip": clip["id"], "label": clip.get("label"), "start": clip["start"], **solved})
            if params.get("fix") and solved["change"]:
                commands.append({"op": "clip.update", "clipId": clip["id"], "patch": solved["change"]})
        result = {"rate": rate, "repeats": sum(r["repeats"] for r in rows), "clips": rows}
        if commands:
            dispatch("project.edit", {"id": project_id, "commands": commands, "revision": project.get("revision")})
            result["fixed"] = len(commands)
        return result
    if method == "media.cutdowns":
        import json as json_module

        import numpy as np

        from .cutdown import plan
        from .media import MEDIA_DIR, _find
        from .music import CACHE as MUSIC_CACHE
        from .music import music_map, safe_zones
        from .paths import DATA_DIR
        from .speech import CACHE as SPEECH_CACHE
        from .speech import STEP, voice_map

        media_id = str(params.get("id") or "")
        record = _find(media_id)
        source = next(iter(MEDIA_DIR.glob(f"{media_id}.*")), None)
        if source is None:
            raise ValueError("Media file is missing")
        said = DATA_DIR / "transcripts" / f"{media_id}.json"
        needed = [p for p in (said, SPEECH_CACHE / f"{media_id}.npy", MUSIC_CACHE / f"{media_id}.json") if not p.exists()]
        if needed:

            def measure(job_id, report, cancelled):
                from .transcribe import decode_audio, load, model_for, transcribe

                if not said.exists():
                    model = load(model_for("en", "small"))
                    audio = decode_audio(source, 0.0, float(record.get("duration") or 0), None)
                    found = transcribe(model, audio, "en", lambda f: report(0.6 * f, "transcribing"), cancelled)
                    said.parent.mkdir(parents=True, exist_ok=True)
                    said.write_text(json_module.dumps([{"start": s["start"], "end": s["end"], "text": s["text"].strip()} for s in found]))
                voice_map(media_id, source, lambda f, *_: report(0.6 + 0.3 * f, "listening for speech"), cancelled)
                music_map(media_id, source)
                return {"measured": [p.name for p in needed]}

            job = jobs.submit("cutdown-measure", measure)
            message = "measuring the master (sentences, speech, music); call again once that job is done"
            return {"measuring": [p.parent.name for p in needed], "job_id": job["job_id"], "message": message}
        sentences = json_module.loads(said.read_text())
        zones = safe_zones(np.load(SPEECH_CACHE / f"{media_id}.npy"), STEP)
        grid = music_map(media_id, source)
        scripts = plan(sentences, zones, grid, float(params.get("length") or 15), top=int(params.get("top") or 10))
        return {"length": float(params.get("length") or 15), "bar": grid["bar"], "final_hit": grid["final_hit"], "scripts": scripts}
    if method == "media.transcribe":
        from .media import _find
        from .transcribe import TranscribeInput
        from .transcribe import start as start_transcription

        record = _find(str(params.get("id") or ""))
        size = str(params.get("size") or "small")
        language = str(params.get("language") or "en")
        body = TranscribeInput(mediaId=record["id"], duration=float(record.get("duration") or 1), size=size, language=language)
        return start_transcription(body)
    if method == "speech.range":
        from .media import MEDIA_DIR, _find
        from .speech import speech_range

        media_id = str(params.get("mediaId") or "")
        _find(media_id)
        source = next(iter(MEDIA_DIR.glob(f"{media_id}.*")), None)
        if source is None:
            raise ValueError("Media file is missing")
        start, end = float(params.get("start") or 0), float(params.get("end") or 0)
        found = speech_range(media_id, source, max(0.0, min(start, end)), max(0.0, start, end))
        if found is None:
            raise ValueError("No speech found here")
        return found
    if method == "media.qc":
        from .media import MEDIA_DIR, _find
        from .qc import quality_report

        if params.get("job"):
            result = jobs.status(str(params["job"])).get("result") or {}
            target = Path(str(result.get("file") or ""))
        else:
            media_id = str(params.get("id") or "")
            _find(media_id)
            matches = list(MEDIA_DIR.glob(f"{media_id}.*"))
            target = matches[0] if matches else Path("")
        if not target.is_file():
            raise ValueError("Give a finished render's job id or a media id to check")
        edits = [float(t) for t in params.get("edits") or []]
        target_lufs = float(params["loudness"]) if params.get("loudness") is not None else None
        return quality_report(target, edits or None, target_lufs, float(params.get("truePeak", -1.0)))
    if method == "devices.list":
        from .devices import catalogue as device_library
        from .devices import device

        return device(str(params["id"])) if params.get("id") else device_library()
    if method in ("media.beats", "media.music"):
        from .media import MEDIA_DIR, _find
        from .music import music_map

        media_id = str(params.get("id") or "")
        _find(media_id)
        source = next(iter(MEDIA_DIR.glob(f"{media_id}.*")), None)
        if source is None:
            raise ValueError("Media file is missing")
        grid = music_map(media_id, source)
        if method == "media.beats":
            from .media import _samples
            from .rhythm import beats

            # the onsets as before; the tempo from the grid (the commonest onset gap read 125 BPM eighth notes as 250)
            found = beats(_samples(media_id), 48000, float(params.get("sensitivity") or 0.5))
            return found | {k: grid[k] for k in ("bpm", "bar", "first_beat", "final_hit")}
        if params.get("outFrom") is None:
            return grid
        from .music import joins, safe_zones
        from .speech import STEP, voice_map

        zones = safe_zones(voice_map(media_id, source), STEP)
        out_from, out_to = float(params["outFrom"]), float(params.get("outTo", params["outFrom"]))
        return grid | {"joins": joins(zones, grid["bar"], out_from, out_to)[:60]}
    if method == "media.ducking":
        from .media import _samples
        from .rhythm import ducking

        return ducking(_samples(str(params.get("id") or "")), 48000, depth=float(params.get("depth") or 0.25))
    if method == "media.scenes":
        from . import scenes as scene_module
        from .media import MEDIA_DIR, _find

        media_id = str(params.get("id") or "")
        _find(media_id)
        matches = list(MEDIA_DIR.glob(f"{media_id}.*"))
        if not matches:
            raise ValueError("Media file is missing")
        return scene_module.scenes(matches[0], float(params.get("sensitivity") or 0.5))
    if method == "media.proxy":
        from . import proxies as proxy_module
        from .media import MEDIA_DIR, _find

        media_id = str(params.get("id") or "")
        _find(media_id)
        matches = list(MEDIA_DIR.glob(f"{media_id}.*"))
        source = matches[0] if matches else None
        action = str(params.get("action") or ("build" if params.get("build") is True else "status"))
        if action == "build":
            if not source:
                raise ValueError("Media file is missing")
            size = params.get("size") or proxy_module.chosen_size()
            if isinstance(size, bool) or not isinstance(size, int) or size not in proxy_module.ALLOWED_SIZES:
                raise ValueError("unknown proxy size")
            return proxy_module.enqueue(media_id, source, size)
        if action == "delete":
            return {"removed": proxy_module.remove(media_id)}
        return proxy_module.status(media_id, source)
    if method == "media.list":
        return list_media()
    if method == "extensions.list":
        from .extensions import agent_list

        return agent_list()
    if method == "extensions.command":
        from .extensions import agent_command

        return agent_command(str(params.get("id") or ""), str(params.get("command") or ""), params.get("args"))
    if method == "media.import":
        source = Path(str(params.get("path") or ""))
        if not source.is_file():
            raise ValueError("path does not name a readable file")
        # ingest_path moves what it is given, which is right for a temporary
        # render but destructive for a caller's own file: an orchestrator asking
        # the engine to import an asset must not lose it. Copy into a temporary
        # first, so the move consumes the copy.
        with tempfile.TemporaryDirectory() as folder:
            staged = Path(folder) / source.name
            shutil.copy2(source, staged)
            return ingest_path(staged, source.name, extra={"source": "orchestrator"})
    if method == "job.result":
        job_id = params.get("id") or params.get("job_id")
        if not job_id:
            raise ValueError("Supply a job id as id or job_id")
        state = jobs.status(str(job_id))
        if state.get("status") != "done":
            pending = {"ready": False, "status": state.get("status"), "progress": state.get("progress")}
            return pending | ({"error": state["error"]} if state.get("error") else {})
        result = state.get("result") or {}
        if not result.get("file"):  # a result that is not a file (a transcription, a measurement) comes back whole
            return {"ready": True, "status": "done", "result": result}
        return {
            "ready": True,
            "status": "done",
            "file": result.get("file"),
            "name": result.get("name"),
            "media_type": result.get("media_type"),
            "url": f"/api/jobs/{job_id}/file",
        }
    if method == "capabilities":
        return {
            "methods": [
                "capabilities",
                "catalogue",
                "graphics.templates",
                "plugins.list",
                "plugins.describe",
                "session.hello",
                "media.list",
                "media.import",
                "media.proxy",
                "media.scenes",
                "media.beats",
                "media.qc",
                "media.music",
                "devices.list",
                "media.cutdowns",
                "media.transcribe",
                "speech.range",
                "timeline.frames",
                "timeline.cuts",
                "media.ducking",
                "captions.import",
                "captions.export",
                "timeline.export",
                "timeline.import",
                "project.list",
                "project.create",
                "project.get",
                "project.edit",
                "project.undo",
                "project.redo",
                "project.export",
                "project.export_audio",
                "project.meter",
                "job.result",
                "job.status",
                "job.cancel",
                "sync.start",
                "sync.status",
                "sync.cancel",
                "extensions.list",
                "extensions.command",
            ],
            "clip_properties": [
                "transform",
                "effects",
                "audioEffects",
                "speedCurve",
                "sourceIn",
                "keyframes",
                "expressions",
                "cutout",
                "lutId",
                "shaderId",
                "transitionIn",
                "textStyle",
                "volume",
                "pan",
                "muted",
                "reversed",
                "crop",
                "colour",
                "animations",
                "volumeKeys",
                "lutIntensity",
                "lutInterpolation",
                "inputColour",
                "pitchFollowsSpeed",
                "audioStream",
                "angle",
                "audioAngle",
                "key",
                "mask",
                "fadeIn",
                "fadeOut",
                "label",
                "stabilise",
                "smoothSlow",
                "graphic",
            ],
            "edit_commands": [
                "clip.add",
                "clip.remove",
                "clip.update",
                "clip.focus-motion",
                "clip.device",
                "clip.move",
                "clip.split",
                "clips.move",
                "clips.remove",
                "clips.duplicate",
                "clips.add",
                "clips.mute",
                "clips.split",
                "clip.rejoin",
                "clip.freeze-insert",
                "clip.reattach",
                "clip.detach",
                "clip.ripple-delete",
                "timeline.cut-range",
                "timeline.sync-clips",
                "timeline.sync-angles",
                "clip.speed-curve",
                "clip.animations",
                "clip.pin-corner",
                "track.add",
                "track.update",
                "track.remove",
                "clip.link",
                "clip.unlink",
                "timeline.add",
                "timeline.nest",
                "timeline.duplicate",
                "timeline.update",
                "edit.insert",
                "edit.overwrite",
                "edit.fit",
                "edit.lift",
                "edit.roll",
                "edit.slip",
                "edit.slide",
                "edit.ripple",
                "timeline.import",
                "bus.add",
                "bus.remove",
                "mixer.set",
                "graphic.add",
                "graphic.set",
                "project.settings",
                "project.background",
                "marker.add",
                "marker.remove",
                "marker.update",
            ],
        }
    if method == "catalogue":
        return catalogue()
    if method == "graphics.templates":
        from .graphics import templates

        return templates()
    if method == "plugins.list":
        from . import plugin_host

        if params.get("rescan") or not plugin_host.CACHE.exists():
            return plugin_host.scan(force=bool(params.get("rescan")))
        return plugin_host.listing()
    if method == "plugins.describe":
        from . import plugin_host

        try:
            plugin_host.check_entry(params)
            return plugin_host.describe(params)
        except plugin_host.PluginOffline as error:
            raise ValueError(str(error)) from error
    if method == "project.list":
        return store.list_projects()
    if method == "project.create":
        project = params.get("project") or {
            "title": params.get("title", "Untitled project"),
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "activeTimeline": 0,
            "timelines": [
                {"id": uuid.uuid4().hex, "name": "Timeline 1", "tracks": [{"id": uuid.uuid4().hex, "name": "Video", "clips": []}]}
            ],
        }
        project = _stored(project)
        project.update(id=uuid.uuid4().hex, revision=1)
        return store.save_project(project)
    if method in ("job.status", "job.cancel"):
        job_id = params.get("id") or params.get("job_id")
        if not job_id:
            raise ValueError("Supply a job id as id or job_id")
        return jobs.status(job_id) if method == "job.status" else jobs.cancel(job_id)
    if method == "sync.start":
        return _sync_start(params)
    if method in ("sync.status", "sync.cancel"):
        job_id = str(params.get("id") or params.get("job_id") or "")
        state = jobs.status(job_id)
        if state["kind"] != "sync":
            raise ValueError("That job is not a sync")
        return state if method == "sync.status" else jobs.cancel(job_id)
    if method == "project.edit" and _syncs(params):
        return _sync_edit(params)
    if method not in (
        "project.get",
        "project.export",
        "project.export_audio",
        "project.meter",
        "project.edit",
        "project.undo",
        "project.redo",
    ):
        raise ValueError("Unknown API method")
    with _lock:
        project_id = params.get("id")
        if not project_id:
            raise ValueError("Supply a project id")
        project = store.get_project(project_id)
        if not project:
            raise ValueError("Project not found")
        if method == "project.get":
            return project
        if method == "project.meter":
            from .render_api import mix_meters

            measured = validate_document(project)
            return jobs.submit("mixer-meter", lambda job_id, report, cancelled: mix_meters(measured, cancelled))
        if method in ("project.export", "project.export_audio"):
            keys = ("codec", "tenBit", "exact", "size", "rate", "audioBitrate", "loudness", "truePeak", "transparent")
            options = {k: params[k] for k in keys if params.get(k) is not None}
            body = RenderInput(project=project, format=params.get("format", "mp4"), quality=params.get("quality", "high"), **options)
            if method == "project.export_audio":
                from .render_api import audio as render_audio_only

                return render_audio_only(body)
            return export(body)
        version = int(project.get("revision", 0))
        if "revision" in params and params["revision"] != version:
            raise ValueError("Project changed; read the current revision before editing")
        before = copy.deepcopy(project)
        if method == "project.edit":
            project, _answers = _edited(project, params["commands"])
            _history.setdefault(project_id, []).append((version + 1, before))
            _history[project_id] = _history[project_id][-50:]
            _redo[project_id] = []
        elif method in ("project.undo", "project.redo"):
            source, target = (_history, _redo) if method == "project.undo" else (_redo, _history)
            if not source.get(project_id):
                raise ValueError("No history in this engine session")
            made, project = source[project_id][-1]
            if made != version:
                raise ValueError("The project changed after that edit; read it and edit again")
            source[project_id].pop()
            target.setdefault(project_id, []).append((version + 1, before))
            # the step below made the document just restored: it now stands at the new revision
            if source[project_id] and source[project_id][-1][0] == int(project.get("revision", 0)):
                source[project_id][-1] = (version + 1, source[project_id][-1][1])
        else:
            raise ValueError("Unknown API method")
        project["revision"] = version + 1
        return store.save_project(project, expected_revision=version)


def _edited(project: dict, commands) -> tuple[dict, list]:
    """The document after the commands, checked, and what each command answered."""
    if not isinstance(commands, list) or not 1 <= len(commands) <= 1000:
        raise ValueError("Supply between 1 and 1000 commands")
    answers = [apply_edit(project, command) for command in commands]
    for timeline in project.get("timelines", []):
        for track in timeline.get("tracks", []):
            if not track.get("magnetic"):
                continue
            track["clips"].sort(key=lambda c: c["start"])
            cursor = 0.0
            for spot in track["clips"]:
                if spot["start"] != cursor:
                    spot["start"] = _grid(cursor, spot, timeline, project)
                cursor = spot["start"] + spot["duration"]
    return _stored(project), answers


def _syncs(params: dict) -> bool:
    commands = params.get("commands")
    return isinstance(commands, list) and any(isinstance(c, dict) and c.get("op") in clip_sync.OPERATIONS for c in commands)


def _current(params: dict) -> dict:
    project_id = params.get("id")
    if not project_id:
        raise ValueError("Supply a project id")
    project = store.get_project(project_id)
    if not project:
        raise ValueError("Project not found")
    if "revision" in params and params["revision"] != int(project.get("revision", 0)):
        raise ValueError("Project changed; read the current revision before editing")
    return project


def _keep(before: dict, project: dict) -> dict:
    """Saves the edited document as one undo step, unless it changed since `before` was read."""
    project_id, version = before["id"], int(before.get("revision", 0))
    with _lock:
        saved = store.save_project({**project, "revision": version + 1}, expected_revision=version)
        _history[project_id] = [*_history.get(project_id, []), (version + 1, before)][-50:]
        _redo[project_id] = []
    return saved


def _sync_edit(params: dict) -> dict:
    """project.edit with a sync in it: listening takes a while, so the document is not locked meanwhile, and the
    edit is refused when it changed. `answers` holds what each command answered."""
    before = _current(params)
    project, answers = _edited(copy.deepcopy(before), params.get("commands"))
    return {**_keep(before, project), "answers": answers}


def _sync_start(params: dict) -> dict:
    """timeline.sync-clips as a job. An edit made while it listens does no harm unless it touched the clips heard."""
    project = _current(params)
    command = {key: params[key] for key in ("clipIds", "reference", "reach", "drift", "unmatched") if params.get(key) is not None}
    command["op"] = "timeline.sync-clips"
    where = {key: params[key] for key in ("timelineId", "timeline") if params.get(key) is not None}
    command["timelineId"] = clip_sync.checked(project, command | where)

    def work(job_id, report, cancelled):
        found = clip_sync.find(project, command, report, cancelled)
        for last in (False, False, True):
            if cancelled():
                raise InterruptedError("Cancelled")
            with _lock:
                before = _current({"id": project["id"]})
                changed = copy.deepcopy(before)
                answer = clip_sync.place(changed, command, found)
                if changed == before:
                    return {**answer, "revision": before.get("revision")}
                try:
                    return {**answer, "revision": _keep(before, _stored(changed))["revision"]}
                except ValueError:
                    if last:
                        raise
        return {}

    started = jobs.submit("sync", work)
    return {**started, "jobId": started["job_id"]}


# A pass kept past its fifteen minutes only by jobs it started reaches those jobs and nothing else.
JOBS_ONLY_REFUSAL = "This pass now covers only the status and cancel of the jobs it started; ask again for anything else"


def rpc(message):
    if isinstance(message, list):
        return [reply for item in message for reply in [rpc(item)] if reply is not None]
    request_id = message.get("id") if isinstance(message, dict) else None
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32600, "message": "Invalid JSON-RPC request"}}
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return (
            {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": "params must be an object"}}
            if "id" in message
            else None
        )
    only = agent_access.JOBS_ONLY.get()
    asked = params.get("id") or params.get("job_id")
    if only is not None and not (message["method"] in agent_access.JOB_METHODS and isinstance(asked, str) and asked in only):
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": JOBS_ONLY_REFUSAL}} if "id" in message else None
    try:
        result = dispatch(message["method"], params)
        return {"jsonrpc": "2.0", "id": request_id, "result": result} if "id" in message else None
    except (ValueError, KeyError, IndexError, TypeError, HTTPException) as exc:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": str(exc)}} if "id" in message else None


OFF_LOOP = ("extensions.", "media.qc", "media.import", "media.scenes", "media.music", "media.beats", "media.ducking", "speech.range")


def _off_loop(message) -> bool:
    if not isinstance(message, dict):
        return isinstance(message, list) and any(_off_loop(item) for item in message)
    params = message.get("params")
    slow_edit = message.get("method") == "project.edit" and isinstance(params, dict) and _syncs(params)
    return slow_edit or str(message.get("method", "")).startswith(OFF_LOOP)


@router.post("")
async def http_rpc(request: Request):
    try:
        message = await request.json()
        if _off_loop(message):
            return await run_in_threadpool(rpc, message)
        return rpc(message)
    except (ValueError, UnicodeError):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}}


@router.post("/read")
async def http_rpc_read(request: Request):
    """The JSON-RPC methods that change nothing, for callers without the window key."""
    try:
        message = await request.json()
    except (ValueError, UnicodeError):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}}
    if not isinstance(message, dict) or message.get("method") not in READ_METHODS:
        request_id = message.get("id") if isinstance(message, dict) else None
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": "not a read method: ask with POST /api/agent-access/request first and use POST /api/rpc"},
        }
    if str(message.get("method", "")).startswith(OFF_LOOP):
        return await run_in_threadpool(rpc, message)
    return rpc(message)


@router.websocket("/ws")
async def websocket_rpc(socket: WebSocket):
    from . import security

    if not socket.client or not security.loopback(socket.client.host):
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        while True:
            try:
                message = await socket.receive_json()
            except (ValueError, KeyError):
                await socket.send_json({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}})
                continue
            if _off_loop(message):
                response = await run_in_threadpool(rpc, message)
            else:
                response = rpc(message)
            if response is not None:
                await socket.send_json(response)
    except WebSocketDisconnect:
        return
