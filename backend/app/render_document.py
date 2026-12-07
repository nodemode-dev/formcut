import copy
import math

from . import rates
from .catalogue import TRANSITIONS
from .validation import clip_values

CLIP_KINDS = ("video", "image", "audio", "text", "filter", "timeline", "device", "graphic")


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
    for timeline in timelines:
        if isinstance(timeline, dict):
            check_mixer(timeline)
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
            if clip["duration"] <= 0 or clip.get("kind") not in CLIP_KINDS:
                raise ValueError("Invalid clip duration or kind")
            if clip["kind"] == "graphic":
                from .graphics import check_graphic

                check_graphic(clip.get("graphic"))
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


def _check_strip(strip: dict, where: str) -> None:
    for key, low, high in (("gain", -96, 24), ("pan", -1, 1)):
        value = strip.get(key)
        if value is not None and (
            not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or not low <= value <= high
        ):
            raise ValueError(f"{where} {key} must be a number from {low} to {high}")
    inserts = strip.get("inserts")
    if inserts is not None:
        if not isinstance(inserts, list) or len(inserts) > 8:
            raise ValueError(f"{where} inserts are a list of at most 8")
        for entry in inserts:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                raise ValueError(f"{where} insert needs an id")
            amount = entry.get("amount", 1)
            if not isinstance(amount, (int, float)) or not 0 <= amount <= 1:
                raise ValueError(f"{where} insert amount is from 0 to 1")
            if entry["id"].startswith("plugin:"):
                from .plugin_host import VIDEO_FORMATS, check_entry

                check_entry(entry)
                if entry["plugin"]["format"] in VIDEO_FORMATS:
                    raise ValueError(f"{where} insert {entry['id']} is a picture effect")
                continue
            params = entry.get("params")
            if params is not None:
                from .catalogue import AUDIO_PARAM_SPECS

                declared = AUDIO_PARAM_SPECS.get(entry["id"], {})
                if not isinstance(params, dict):
                    raise ValueError(f"{where} insert params are an object")
                for key, value in params.items():
                    spec = declared.get(key)
                    if spec is None:
                        raise ValueError(f"{where} insert {entry['id']} has no setting {key}")
                    if not isinstance(value, (int, float)) or isinstance(value, bool) or not spec["min"] <= value <= spec["max"]:
                        raise ValueError(f"{where} insert {entry['id']} {key} is from {spec['min']} to {spec['max']}")


def check_mixer(timeline: dict) -> None:
    """2.28.0: a sequence's mixer: track strips, buses fed by outputs and sends, and the master strip."""
    buses = timeline.get("buses")
    if buses is not None and (not isinstance(buses, list) or len(buses) > 16):
        raise ValueError("A sequence has at most 16 buses")
    ids = set()
    for bus in buses or []:
        if not isinstance(bus, dict) or not isinstance(bus.get("id"), str) or not bus["id"] or bus["id"] in ids:
            raise ValueError("Every bus needs its own id")
        ids.add(bus["id"])
        _check_strip(bus, "Bus")
    master = timeline.get("master")
    if master is not None:
        if not isinstance(master, dict):
            raise ValueError("The master strip is an object")
        _check_strip(master, "Master")
    for track in timeline.get("tracks") or []:
        if not isinstance(track, dict):
            continue
        _check_strip(track, "Track")
        output = track.get("output")
        if output is not None and output != "master" and output not in ids:
            raise ValueError("A track's output is the master or one of the sequence's buses")
        sends = track.get("sends")
        if sends is not None:
            if not isinstance(sends, list) or len(sends) > 16:
                raise ValueError("A track has at most 16 sends")
            for send in sends:
                if not isinstance(send, dict) or send.get("bus") not in ids:
                    raise ValueError("A send goes to one of the sequence's buses")
                level = send.get("level", 0)
                if not isinstance(level, (int, float)) or not -96 <= level <= 24:
                    raise ValueError("A send level is from -96 to 24 dB")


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
