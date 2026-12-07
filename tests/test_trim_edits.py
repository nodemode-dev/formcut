"""Roll, slip, slide and ripple trims, three- and four-point edits, sample-precise audio, and timeline interchange
over the RPC and the MCP server (issue 61).

The engine's trims (backend/app/trim_edits.py, project.edit's edit.roll, edit.slip, edit.slide and edit.ripple) and
the window's twin (frontend/src/engine/trim-edits.ts, run here in Node) give the same clips for the same trim. An audio
clip's times land on the 48 kHz sample grid, and the mix moves its sound by exactly the samples trimmed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import typing
import wave

import numpy as np
import pytest
from app import automation, media
from app.audio_render import RATE, mix_audio
from app.trim_edits import fit_to_fill, trim
from conftest import ROOT, make_project

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg and ffprobe")


def _clip(clip_id: str, start: float, duration: float, source_in: float = 0.0, kind: str = "video", **extra) -> dict:
    return {
        "id": clip_id,
        "kind": kind,
        "label": clip_id,
        "mediaId": "m",
        "start": start,
        "duration": duration,
        "sourceIn": source_in,
        **extra,
    }


def _track() -> list[dict]:
    # a and b touch at 2; c follows after a one-second gap
    return [_clip("a", 0.0, 2.0, 1.0), _clip("b", 2.0, 2.0, 5.0), _clip("c", 5.0, 1.0, 0.0)]


def _by_id(clips: list[dict]) -> dict:
    return {c["id"]: (c["start"], c["duration"], c["sourceIn"]) for c in clips}


def test_roll_moves_the_edit_point_and_nothing_else():
    clips = _track()
    after = _by_id(trim(clips, "a", "roll", 0.5))
    assert after == {"a": (0.0, 2.5, 1.0), "b": (2.5, 1.5, 5.5), "c": (5.0, 1.0, 0.0)}
    assert _by_id(clips)["a"] == (0.0, 2.0, 1.0)  # the clips given are not changed


def test_slip_moves_the_source_in_place():
    assert _by_id(trim(_track(), "b", "slip", -0.25))["b"] == (2.0, 2.0, 4.75)


def test_slide_trades_time_with_the_neighbours_and_stops_at_a_gap():
    after = _by_id(trim(_track(), "b", "slide", 0.5))
    assert after["a"] == (0.0, 2.5, 1.0) and after["b"] == (2.5, 2.0, 5.0) and after["c"] == (5.0, 1.0, 0.0)
    with pytest.raises(ValueError, match="neighbour"):
        trim(_track(), "b", "slide", 1.5)  # b would end at 5.5, inside c


def test_ripple_out_moves_everything_after_the_clip():
    after = _by_id(trim(_track(), "a", "ripple", -0.5, "out"))
    assert after == {"a": (0.0, 1.5, 1.0), "b": (1.5, 2.0, 5.0), "c": (4.5, 1.0, 0.0)}


def test_ripple_in_trims_the_head_and_keeps_the_clip_in_place():
    after = _by_id(trim(_track(), "a", "ripple", 0.5, "in"))
    assert after == {"a": (0.0, 1.5, 1.5), "b": (1.5, 2.0, 5.0), "c": (4.5, 1.0, 0.0)}
    longer = _by_id(trim(_track(), "a", "ripple", -1.0, "in"))
    assert longer["a"] == (0.0, 3.0, 0.0) and longer["b"][0] == 3.0
    with pytest.raises(ValueError, match="before its source"):
        trim(_track(), "a", "ripple", -1.5, "in")


def test_ripple_in_follows_the_clips_speed():
    clips = [_clip("a", 0.0, 2.0, 1.0, speed=2.0), _clip("b", 2.0, 1.0)]
    after = _by_id(trim(clips, "a", "ripple", 0.5, "in"))
    assert after["a"] == (0.0, 1.5, 2.0)  # half a second of timeline is a second of source at 2x


@pytest.mark.parametrize(
    ("operation", "clip_id", "delta", "words"),
    [
        ("roll", "c", 0.1, "touching"),
        ("roll", "a", 1.99, "0.05"),
        ("slip", "c", -0.1, "before its source"),
        ("ripple", "c", -0.99, "0.05"),
        ("slide", "zz", 0.1, "no clip"),
        ("spin", "a", 0.1, "one of"),
        ("slip", "a", 0.0, "non-zero"),
    ],
)
def test_a_refused_trim_says_why(operation, clip_id, delta, words):
    with pytest.raises(ValueError, match=words):
        trim(_track(), clip_id, operation, delta)


def _titles() -> list[dict]:
    return [_text("t1", 0.0, 2.0), _text("t2", 2.0, 2.0)]


def test_a_clip_without_a_source_rolls_and_ripples_but_does_not_slip():
    rolled = {c["id"]: c for c in trim(_titles(), "t1", "roll", -0.5)}
    assert (rolled["t2"]["start"], rolled["t2"]["duration"]) == (1.5, 2.5) and "sourceIn" not in rolled["t2"]
    rippled = {c["id"]: c for c in trim(_titles(), "t2", "ripple", -0.5, "in")}
    assert rippled["t2"]["duration"] == 2.5 and "sourceIn" not in rippled["t2"]
    with pytest.raises(ValueError, match="no source to slip"):
        trim(_titles(), "t1", "slip", 0.5)


def test_a_rolled_edit_point_stays_shared_on_the_grid():
    clips = [_clip("a", 0.0, 1 / 30), _clip("b", 1 / 30, 1.0)]
    after = {c["id"]: c for c in trim(clips, "a", "roll", 1 / 30)}
    assert after["a"]["start"] + after["a"]["duration"] == after["b"]["start"]


def test_an_audio_clip_trims_on_the_sample_grid():
    clips = [_clip("s", 0.0, 1.0, 0.5, kind="audio"), _clip("t", 1.0, 1.0, kind="audio")]
    one = 1 / RATE
    after = {c["id"]: c for c in trim(clips, "s", "slip", one)}
    assert after["s"]["sourceIn"] * RATE == pytest.approx(0.5 * RATE + 1)
    rippled = {c["id"]: c for c in trim(clips, "s", "ripple", -3 * one, "out")}
    assert round(rippled["t"]["start"] * RATE) == RATE - 3 and rippled["t"]["start"] * RATE == pytest.approx(RATE - 3)
    video = trim([_clip("v", 0.0, 1.0, 0.5)], "v", "slip", one)
    assert video[0]["sourceIn"] == 0.5  # a picture stays on the millisecond grid


def test_fit_to_fill_sets_the_speed_that_fills_the_range():
    fitted = fit_to_fill(_clip("f", 2.0, 1.0, 1.0), source_out=5.0, end=4.0)
    assert (fitted["start"], fitted["duration"], fitted["sourceIn"], fitted["speed"]) == (2.0, 2.0, 1.0, 2.0)
    with pytest.raises(ValueError, match=r"outside 0\.05 to 16"):
        fit_to_fill(_clip("f", 0.0, 1.0, 0.0), source_out=40.0, end=1.0)
    with pytest.raises(ValueError, match="four-point"):
        fit_to_fill(_clip("f", 2.0, 1.0, 3.0), source_out=2.0, end=4.0)
    with pytest.raises(ValueError, match="needs its start"):
        fit_to_fill({"id": "f", "kind": "video", "sourceIn": 0.0}, source_out=2.0, end=4.0)


# ------------------------------------------------------------------------------------------------ the RPC


def _rpc_project(clips: list[dict]) -> dict:
    created = automation.dispatch("project.create", {"title": "trims"})
    return automation.dispatch(
        "project.edit",
        {
            "id": created["id"],
            "revision": created["revision"],
            "commands": [{"op": "clip.add", "track": 0, "clip": clip} for clip in clips],
        },
    )


def _edit(project: dict, *commands: dict) -> dict:
    return automation.dispatch("project.edit", {"id": project["id"], "revision": project["revision"], "commands": list(commands)})


def _text(clip_id: str, start: float, duration: float) -> dict:
    return {"id": clip_id, "kind": "text", "label": clip_id, "start": start, "duration": duration, "textStyle": {"content": clip_id}}


def test_the_rpc_trims_lifts_and_fits():
    project = _rpc_project([_text("a", 0.0, 2.0), _text("b", 2.0, 2.0), _text("c", 5.0, 1.0)])
    project = _edit(project, {"op": "edit.ripple", "clipId": "a", "delta": -0.5, "edge": "out"})
    starts = {c["id"]: c["start"] for c in project["timelines"][0]["tracks"][0]["clips"]}
    assert starts == {"a": 0.0, "b": 1.5, "c": 4.5}
    project = _edit(project, {"op": "edit.roll", "clipId": "a", "delta": 0.25})
    clips = {c["id"]: c for c in project["timelines"][0]["tracks"][0]["clips"]}
    assert clips["a"]["duration"] == 1.75 and clips["b"]["start"] == 1.75 and clips["b"]["duration"] == 1.75
    project = _edit(project, {"op": "edit.lift", "start": 4.5, "end": 5.0})
    assert [c["id"] for c in project["timelines"][0]["tracks"][0]["clips"]] == ["a", "b", "c"]
    assert project["timelines"][0]["tracks"][0]["clips"][-1]["start"] == 5.0
    fitted = _edit(project, {"op": "edit.fit", "track": 0, "clip": _text("f", 6.0, 1.0) | {"sourceIn": 0.0}, "sourceOut": 3.0, "end": 7.5})
    placed = next(c for c in fitted["timelines"][0]["tracks"][0]["clips"] if c["id"] == "f")
    assert (placed["start"], placed["duration"], placed["speed"]) == (6.0, 1.5, 2.0)
    with pytest.raises(ValueError, match="touching"):
        _edit(fitted, {"op": "edit.roll", "clipId": "f", "delta": 0.1})
    capabilities = automation.dispatch("capabilities", {})
    assert {"edit.roll", "edit.slip", "edit.slide", "edit.ripple", "edit.lift", "edit.fit", "timeline.import"} <= set(
        capabilities["edit_commands"]
    )
    assert {"timeline.export", "timeline.import"} <= set(capabilities["methods"])


@needs_ffmpeg
def test_a_timeline_goes_out_and_comes_back_as_otio_and_edl(tmp_path):
    source = tmp_path / "shot.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x36:rate=30:duration=3", "-c:v", "mpeg4", str(source)],
        check=True,
    )
    media_id = media.ingest_path(source, source.name)["id"]
    shot = {"id": "v1", "kind": "video", "label": source.name, "mediaId": media_id, "start": 0.0, "duration": 1.0, "sourceIn": 0.5}
    project = _rpc_project([shot, {**shot, "id": "v2", "start": 1.0, "sourceIn": 2.0}])
    for fmt in ("otio", "edl"):
        written = automation.dispatch("timeline.export", {"id": project["id"], "format": fmt})
        assert written["format"] == fmt and written["name"].endswith(f".{fmt}") and written["text"]
        read = automation.dispatch(
            "timeline.import", {"id": project["id"], "revision": project["revision"], "format": fmt, "text": written["text"]}
        )
        project = automation.dispatch("project.get", {"id": project["id"]})
        assert read["revision"] == project["revision"] and project["activeTimeline"] == read["index"]
        added = project["timelines"][read["index"]]
        came_back = sorted((c["start"], c["duration"], c["sourceIn"], c.get("mediaId")) for t in added["tracks"] for c in t["clips"])
        assert came_back == [(0.0, 1.0, 0.5, media_id), (1.0, 1.0, 2.0, media_id)], (fmt, read["report"])
    with pytest.raises(ValueError, match="formats are"):
        automation.dispatch("timeline.export", {"id": project["id"], "format": "aaf"})
    with pytest.raises(ValueError, match="Could not read"):
        automation.dispatch("timeline.import", {"id": project["id"], "format": "otio", "text": "not json"})


# ------------------------------------------------------------------------------------------------ sample-precise sound


def _tone_file(folder) -> str:
    path = folder / "click.wav"
    samples = np.zeros(RATE, np.int16)
    samples[1000] = 30000  # one click, 1000 samples in
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(samples.tobytes())
    return media.ingest_path(path, path.name)["id"]


@needs_ffmpeg
@pytest.mark.parametrize("slip", [1, 3, 7])
def test_slipping_audio_by_samples_moves_the_mix_by_those_samples(tmp_path, slip):
    media_id = _tone_file(tmp_path)
    clip = {"id": "s", "kind": "audio", "label": "s", "mediaId": media_id, "start": 0.0, "duration": 0.5, "sourceIn": 0.0}
    project = make_project(duration=0.5, clips=[clip])
    before = int(np.argmax(np.abs(mix_audio(project)[:, 0])))
    slipped = trim([clip], "s", "slip", slip / RATE)
    after = int(np.argmax(np.abs(mix_audio(make_project(duration=0.5, clips=slipped))[:, 0])))
    assert before == 1000 and after == 1000 - slip


# ------------------------------------------------------------------------------------------------ the MCP tools


def test_the_new_mcp_tools_declare_a_title_and_all_four_hints():
    import asyncio

    from app import agent_mcp

    tools = {tool.name: tool for tool in asyncio.run(agent_mcp.mcp.list_tools())}
    expected = {"formcut_trim": (False, False), "formcut_timeline_export": (True, True), "formcut_timeline_import": (False, False)}
    for name, (read_only, idempotent) in expected.items():
        tool = tools[name]
        hints = tool.annotations
        assert tool.title and hints.title == tool.title
        declared = hints.model_dump(by_alias=True)
        assert [declared[k] for k in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")] == [
            read_only,
            False,
            idempotent,
            False,
        ]
    limits = typing.get_type_hints(agent_mcp.formcut_trim, include_extras=True)["operation"]
    assert set(typing.get_args(typing.get_args(limits)[0])) == {"roll", "slip", "slide", "ripple"}


# ------------------------------------------------------------------------------------------------ the window's twin

NODE = os.environ.get("FORMCUT_NODE") or shutil.which("node")
NODE_RUN = """
import { registerHooks } from "node:module";
registerHooks({ resolve(spec, context, next) { try { return next(spec, context); } catch (error) { if (spec.startsWith(".")) return next(spec + ".ts", context); throw error; } } });
const { trimClips, fitToFill, resolvePlacement } = await import(%s);
const [trims, fits, places] = JSON.parse(process.argv[1]);
const guard = (f) => { try { return f(); } catch (e) { return { error: String(e.message) }; } };
console.log(JSON.stringify({
  trims: trims.map(([clips, id, op, delta, edge]) => guard(() => trimClips(clips, id, op, delta, edge))),
  fits: fits.map(([clip, out, end]) => guard(() => fitToFill(clip, out, end))),
  places: places.map((marks) => guard(() => resolvePlacement(marks))),
}));
"""


def _node_runs_hooks() -> bool:
    if NODE is None:
        return False
    version = subprocess.run([NODE, "-p", "process.versions.node"], capture_output=True, text=True, check=False).stdout.split(".")
    try:
        return (int(version[0]), int(version[1])) >= (22, 15)
    except (ValueError, IndexError):
        return False


@pytest.mark.skipif(not _node_runs_hooks(), reason="needs Node 22.15 or newer to run TypeScript with resolve hooks")
def test_the_window_trims_as_the_engine_does():
    audio = [_clip("s", 0.0, 1.0, 0.5, kind="audio"), _clip("t", 1.0, 1.0, kind="audio")]
    curved = [_clip("a", 0.0, 2.0, 1.0, speed=2.0, keyframes=[{"t": 1.0, "props": {"opacity": 0.5}}]), _clip("b", 2.0, 1.0)]
    trims = [
        [_track(), "a", "roll", 0.5, "out"],
        [_track(), "b", "slip", -0.25, "out"],
        [_track(), "b", "slide", 0.5, "out"],
        [_track(), "b", "slide", -0.5, "out"],
        [_track(), "a", "ripple", -0.5, "out"],
        [_track(), "a", "ripple", 0.5, "in"],
        [curved, "a", "ripple", 0.5, "in"],
        [audio, "s", "slip", 1 / RATE, "out"],
        [audio, "s", "ripple", -3 / RATE, "out"],
        [audio, "s", "roll", 5 / RATE, "out"],
        [_track(), "c", "roll", 0.1, "out"],
        [_track(), "b", "slide", 1.5, "out"],
        [_titles(), "t1", "roll", -0.5, "out"],
        [_titles(), "t2", "ripple", -0.5, "in"],
        [_titles(), "t1", "slip", 0.5, "out"],
        [[_clip("a", 0.0, 1 / 30), _clip("b", 1 / 30, 1.0)], "a", "roll", 1 / 30, "out"],
    ]
    fits = [[_clip("f", 2.0, 1.0, 1.0), 5.0, 4.0], [_clip("f", 0.0, 1.0, 0.0), 40.0, 1.0]]
    run = subprocess.run(
        [
            NODE,
            "--experimental-strip-types",
            "--no-warnings",
            "--input-type=module",
            "-e",
            NODE_RUN % json.dumps((ROOT / "frontend" / "src" / "engine" / "trim-edits.ts").as_uri()),
            json.dumps([trims, fits, []]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    window = json.loads(run.stdout)
    for case, theirs in zip(trims, window["trims"], strict=True):
        try:
            mine = trim(*case)
        except ValueError as error:
            assert "error" in theirs and str(error) == theirs["error"], case
            continue
        assert theirs == pytest.approx(mine) or json.dumps(theirs, sort_keys=True) == json.dumps(mine, sort_keys=True), case
    assert window["fits"][0] == fit_to_fill(*fits[0]) and "outside 0.05 to 16" in window["fits"][1]["error"]


@pytest.mark.skipif(not _node_runs_hooks(), reason="needs Node 22.15 or newer to run TypeScript with resolve hooks")
def test_the_window_places_three_point_edits():
    def marks(si=None, so=None, ti=None, to=None, length=10.0, playhead=3.0):
        return {"sourceIn": si, "sourceOut": so, "sourceLength": length, "timelineIn": ti, "timelineOut": to, "playhead": playhead}

    places = [
        marks(si=1.0, so=3.0),  # source In and Out: at the playhead
        marks(si=1.0, ti=4.0, to=6.5),  # timeline In and Out: the source from its In
        marks(so=8.0, ti=4.0, to=6.0),  # backtimed from the source Out
        marks(si=1.0, so=3.0, to=9.0),  # backtimed on the timeline
        marks(si=9.0, ti=0.0, to=4.0),  # runs out of source
        marks(so=1.0, ti=0.0, to=4.0),  # too little source before its Out
    ]
    run = subprocess.run(
        [
            NODE,
            "--experimental-strip-types",
            "--no-warnings",
            "--input-type=module",
            "-e",
            NODE_RUN % json.dumps((ROOT / "frontend" / "src" / "engine" / "trim-edits.ts").as_uri()),
            json.dumps([[], [], places]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    got = json.loads(run.stdout)["places"]
    assert got[:4] == [
        {"start": 3.0, "duration": 2.0, "sourceIn": 1.0},
        {"start": 4.0, "duration": 2.5, "sourceIn": 1.0},
        {"start": 4.0, "duration": 2.0, "sourceIn": 6.0},
        {"start": 7.0, "duration": 2.0, "sourceIn": 1.0},
    ]
    assert "runs out" in got[4]["error"] and "too little" in got[5]["error"]
