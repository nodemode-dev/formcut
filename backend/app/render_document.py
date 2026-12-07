import copy
import math

from . import rates
from .catalogue import TRANSITIONS
from .validation import clip_values


def validate_document(project: dict) -> dict:
    result = copy.deepcopy(project)
    try:
        result["fps"] = rates.number(rates.exact(result.get("fps", 30)))
    except ValueError as exc:
        raise ValueError("Invalid project fps") from exc
    for field, low, high, default in [("width", 16, 7680, 1920), ("height", 16, 7680, 1080)]:
        value = result.get(field, default)
        if not isinstance(value, (int, float)) or not math.isfinite(value) or int(value) != value or not low <= value <= high:
            raise ValueError(f"Invalid project {field}")
        result[field] = int(value)
    timelines = result.get("timelines")
    active = result.get("activeTimeline", 0)
    if not isinstance(timelines, list) or not timelines or not isinstance(active, int) or not 0 <= active < len(timelines):
        raise ValueError("Project needs an active timeline")
    result["activeTimeline"] = active  # a document without one means the first; say so, for every later reader
    for timeline in timelines:
        if not isinstance(timeline, dict):
            raise ValueError("Every timeline needs a track list")
        if timeline.get("folder") is not None and (not isinstance(timeline["folder"], str) or len(timeline["folder"]) > 40):
            raise ValueError("A sequence folder is text of 40 characters at most")
        if timeline.get("fps") is not None:
            try:
                timeline["fps"] = rates.number(rates.exact(timeline["fps"]))
            except ValueError as exc:
                raise ValueError("Invalid timeline fps") from exc
        for field, low, high in [("width", 16, 7680), ("height", 16, 7680)]:
            value = timeline.get(field)
            if value is None:
                continue
            if not isinstance(value, (int, float)) or not math.isfinite(value) or int(value) != value or not low <= value <= high:
                raise ValueError(f"Invalid timeline {field}")
            timeline[field] = int(value)
    # The active timeline's format wins; a timeline without its own keeps the project's.
    for field in ("width", "height", "fps"):
        override = timelines[active].get(field)
        if override:
            result[field] = override if field == "fps" else int(override)
    all_tracks = []
    for timeline in timelines:
        if not isinstance(timeline, dict) or not isinstance(timeline.get("tracks"), list):
            raise ValueError("Every timeline needs a track list")
        if len(timeline["tracks"]) > 128:
            raise ValueError("Timeline exceeds the track limit")
        all_tracks.extend(timeline["tracks"])
    tracks = timelines[active]["tracks"]
    ids = set()
    for track in all_tracks:
        if not isinstance(track, dict) or not isinstance(track.get("clips"), list):
            raise ValueError("Track clips must be an array")
        if track.get("kind") is not None and track["kind"] not in ("video", "audio"):
            raise ValueError("A track kind is video or audio")
        if track.get("kind") and any(not fits_track(clip, track) for clip in track["clips"] if isinstance(clip, dict)):
            raise ValueError("Audio goes on an audio track and pictures on a video track")
        for clip in track["clips"]:
            if not isinstance(clip, dict):
                raise ValueError("Clip must be an object")
            if clip.get("id") in ids or not isinstance(clip.get("id"), str):
                raise ValueError("Clip ids must be unique")
            ids.add(clip["id"])
            clip_values(clip)
            for key in ["start", "duration"]:
                value = clip.get(key)
                if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or value > 86400:
                    raise ValueError(f"Invalid clip {key}")
            if clip["duration"] <= 0 or clip.get("kind") not in ("video", "image", "audio", "text", "filter", "timeline", "device"):
                raise ValueError("Invalid clip duration or kind")
            if len(clip.get("effects") or []) > 32 or len(clip.get("speedCurve") or []) > 256 or len(clip.get("words") or []) > 512:
                raise ValueError("Clip processing limit exceeded")
    if len(ids) > 10000:
        raise ValueError("Timeline exceeds the clip limit")
    result["duration"] = max([c["start"] + c["duration"] for t in tracks for c in t["clips"]] or [0.1])
    return result


def nested_project(project: dict, timeline_id: str, chain: tuple[str, ...] = (), angle: int | None = None) -> dict | None:
    """The project with `timeline_id` as its active timeline, for a compound clip.

    `chain` holds the ids of the timelines being rendered above this one; a
    timeline that is already in it, or that is the one being rendered, would
    recurse forever, so it renders as nothing. The duration is the nested
    timeline's own. `angle` is multicam: the index of the one track of the
    referenced timeline to keep, every other angle left out of the copy.
    """
    timelines = project.get("timelines") or []
    active = timelines[project.get("activeTimeline", 0)] if timelines else None
    above = chain + ((active["id"],) if active else ())
    index = next((i for i, tl in enumerate(timelines) if tl.get("id") == timeline_id), None)
    if index is None or timeline_id in above or len(above) > 8:
        return None
    nested = dict(project)
    nested["activeTimeline"] = index
    nested["duration"] = max([c["start"] + c["duration"] for t in timelines[index]["tracks"] for c in t["clips"]] or [0.1])
    nested["_chain"] = above
    if angle is not None:
        tracks = timelines[index].get("tracks") or []
        chosen = tracks[angle] if 0 <= angle < len(tracks) else None
        nested["timelines"] = [{**tl, "tracks": [chosen] if chosen else []} if i == index else tl for i, tl in enumerate(timelines)]
    return nested


def track_kind(track: dict) -> str:
    """A track's V or A kind; an older track without one takes the kind of what it holds, then of its name."""
    if track.get("kind") in ("video", "audio"):
        return track["kind"]
    clips = track.get("clips") or []
    if clips:
        return "audio" if all(clip.get("kind") == "audio" for clip in clips) else "video"
    return "audio" if "audio" in str(track.get("name", "")).lower() else "video"


def fits_track(clip: dict, track: dict) -> bool:
    if not track.get("kind") or clip.get("kind") == "timeline":
        return True
    return (clip.get("kind") == "audio") == (track["kind"] == "audio")


def flatten(project: dict) -> list[dict]:
    tracks = project["timelines"][project.get("activeTimeline", 0)]["tracks"]
    soloed = any(track.get("solo") for track in tracks)
    all_clips = []
    for index, track in enumerate(tracks):
        clips = sorted(copy.deepcopy(track["clips"]), key=lambda c: c["start"])
        for i, clip in enumerate(clips):
            clip["trackIndex"] = index
            clip["trackHidden"] = bool(track.get("hidden"))
            clip["muted"] = bool(track.get("muted") or clip.get("muted") or (soloed and not track.get("solo")))
            previous = clips[i - 1] if i else None
            transition = clip.get("transitionIn")
            if transition:
                kind = transition.get("type")
                if kind not in TRANSITIONS:
                    raise ValueError("Unknown transition")
                length = min(clip["duration"] / 2, max(0.01, float(transition.get("duration", 0.5))))
                clip["transitionIn"]["duration"] = length
                adjacent = previous and abs(previous["start"] + previous["duration"] - clip["start"]) < 0.05
                if kind == "dip":
                    clip["rampIn"] = length / 2
                    if adjacent:
                        previous["rampOut"] = length / 2
                else:
                    clip["transitionLength"] = length
                    if adjacent:
                        previous["extendOut"] = length
                        # T1: the outgoing clip is not a still backdrop. It keeps
                        # drawing through the band and takes the other half of
                        # the move, so a wipe uncovers it, a slide carries it off
                        # and a zoom pushes it away, rather than it sitting
                        # motionless while only the incoming clip animates.
                        previous["transitionOut"] = {"type": kind, "length": length}
                        if kind == "push-up":
                            previous["pushOut"] = length
                    if kind == "crossfade":
                        clip["rampIn"] = length
        all_clips.extend(clips)
    return all_clips
