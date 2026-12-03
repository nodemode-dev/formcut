"""Hand edits of an applied corner pin (2.24.0): one corner of a pin moved on one frame, kept in the clip's own pin so a
render, a save and an undo all carry it; the tracked value it replaced is kept beside it so the edit can be reset.
The engine's edit (backend/app/pin_edit.py, `clip.pin-corner` through project.edit and the MCP server's formcut_edit)
and the window's twin (frontend/src/engine/pin-edit.ts, run here in Node) give the same pin for the same edit."""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest
from app import automation
from app.pin_edit import edit_corner, reset_corner
from app.renderer import pin_at
from conftest import ROOT

FPS = 30.0
TRACKED = {
    "times": [0.0, 1 / FPS, 2 / FPS],
    "points": [
        [0.1, 0.1, 0.9, 0.1, 0.9, 0.9, 0.1, 0.9],
        [0.2, 0.1, 0.9, 0.1, 0.9, 0.9, 0.1, 0.9],
        [0.3, 0.1, 0.9, 0.1, 0.9, 0.9, 0.1, 0.9],
    ],
}


def test_a_corner_moved_on_a_tracked_frame_changes_that_frame_only():
    pin = edit_corner(TRACKED, 1 / FPS, 2, 0.8, 0.95, FPS)
    assert pin["points"][1][4:6] == [0.8, 0.95]
    assert pin["points"][0] == TRACKED["points"][0] and pin["points"][2] == TRACKED["points"][2]
    assert pin["edits"] == [{"t": round(1 / FPS, 6), "corner": 2, "was": [0.9, 0.9]}]
    assert pin_at({"cornerPin": pin}, 1 / FPS)[2] == pytest.approx((0.8, 0.95))
    assert TRACKED["points"][1][4:6] == [0.9, 0.9]  # the pin given is not changed


def test_a_frame_between_samples_gets_its_own_sample():
    half = 0.5 / FPS
    pin = edit_corner(TRACKED, half, 0, 0.0, 0.0, FPS * 4)  # at 120 fps, a quarter of the way is its own frame
    assert pin["times"] == [0.0, round(half, 6), 1 / FPS, 2 / FPS]
    assert pin["points"][1][0:2] == [0.0, 0.0] and pin["points"][1][2:] == pytest.approx(TRACKED["points"][0][2:])
    assert pin["edits"][0]["was"] == pytest.approx([0.15, 0.1])


def test_a_second_move_keeps_the_first_tracked_value_and_reset_puts_it_back():
    once = edit_corner(TRACKED, 2 / FPS, 1, 0.85, 0.15, FPS)
    twice = edit_corner(once, 2 / FPS, 1, 0.88, 0.12, FPS)
    assert twice["edits"] == [{"t": round(2 / FPS, 6), "corner": 1, "was": [0.9, 0.1]}]
    back = reset_corner(twice, 2 / FPS, 1, FPS)
    assert back["points"] == TRACKED["points"] and "edits" not in back


def test_a_fixed_pin_moves_its_corner():
    fixed = {"points": [[0, 0], [1, 0], [1, 1], [0, 1]]}
    pin = edit_corner(fixed, 3.0, 3, 0.05, 0.9, FPS)
    assert pin["points"] == [[0, 0], [1, 0], [1, 1], [0.05, 0.9]] and pin["edits"] == [{"corner": 3, "was": [0, 1]}]
    assert reset_corner(pin, 0.0, 3, FPS)["points"] == fixed["points"]


@pytest.mark.parametrize(
    ("pin", "corner", "point", "why"),
    [
        (TRACKED, 4, (0.5, 0.5), "corner"),
        (TRACKED, 0, (float("nan"), 0.5), "finite"),
        (TRACKED, 0, (50.0, 0.5), "canvas"),
        (TRACKED, 2, (0.5, 0.5), "fold"),
        (TRACKED, 2, (0.2, 0.2), "fold"),
        ({**TRACKED, "mesh": {"cols": 2, "rows": 2, "times": [0], "points": [[[0, 0]] * 9]}}, 0, (0.5, 0.5), "mesh"),
        (None, 0, (0.5, 0.5), "corner pin"),
    ],
)
def test_bad_edits_are_named(pin, corner, point, why):
    with pytest.raises(ValueError, match=why):
        edit_corner(pin, 0.0, corner, point[0], point[1], FPS)


def _project_with_pin():
    clip = {"id": "insert", "kind": "image", "label": "insert", "start": 2.0, "duration": 2.0, "cornerPin": TRACKED}
    project = {
        "title": "pin",
        "width": 640,
        "height": 360,
        "fps": FPS,
        "activeTimeline": 0,
        "timelines": [{"id": "t", "name": "T", "tracks": [{"id": "v", "name": "Video", "clips": [clip]}]}],
    }
    return automation.dispatch("project.create", {"project": project})


def test_the_edit_goes_through_project_edit_and_undoes():
    created = _project_with_pin()
    assert "clip.pin-corner" in automation.dispatch("capabilities", {})["edit_commands"]
    command = {"op": "clip.pin-corner", "clipId": "insert", "t": 1 / FPS, "corner": 2, "x": 0.8, "y": 0.95}
    edited = automation.dispatch("project.edit", {"id": created["id"], "revision": created["revision"], "commands": [command]})
    pin = automation.dispatch("project.get", {"id": created["id"]})["timelines"][0]["tracks"][0]["clips"][0]["cornerPin"]
    assert pin["points"][1][4:6] == [0.8, 0.95] and pin["edits"][0]["corner"] == 2
    reset = {"op": "clip.pin-corner", "clipId": "insert", "t": 1 / FPS, "corner": 2, "reset": True}
    automation.dispatch("project.edit", {"id": created["id"], "revision": edited["revision"], "commands": [reset]})
    pin = automation.dispatch("project.get", {"id": created["id"]})["timelines"][0]["tracks"][0]["clips"][0]["cornerPin"]
    assert pin["points"] == TRACKED["points"]
    automation.dispatch("project.undo", {"id": created["id"]})
    pin = automation.dispatch("project.get", {"id": created["id"]})["timelines"][0]["tracks"][0]["clips"][0]["cornerPin"]
    assert pin["points"][1][4:6] == [0.8, 0.95]
    with pytest.raises(ValueError, match="corner pin"):
        bare = {"op": "clip.pin-corner", "clipId": "nothing", "t": 0, "corner": 0, "x": 0, "y": 0}
        current = automation.dispatch("project.get", {"id": created["id"]})["revision"]
        automation.dispatch("project.edit", {"id": created["id"], "revision": current, "commands": [bare]})


def test_an_edited_pin_renders_where_it_was_moved(tmp_path):
    """The renderer reads the edited sample: the picture's bottom right corner is drawn where it was dragged, and the
    frames either side of the edit are drawn as they were tracked."""
    from app.media import ingest_path
    from app.renderer import FrameRenderer
    from PIL import Image

    picture = tmp_path / "red.png"
    Image.new("RGB", (200, 100), (230, 20, 20)).save(picture)
    item = ingest_path(picture, "red.png")
    square = [0.1, 0.1, 0.9, 0.1, 0.9, 0.9, 0.1, 0.9]
    tracked = {"times": [0.0, 1 / FPS, 2 / FPS], "points": [square, square, square]}
    pin = edit_corner(tracked, 1 / FPS, 2, 0.6, 0.6, FPS)
    clip = {"id": "c1", "kind": "image", "label": "red", "start": 0, "duration": 2, "mediaId": item["id"], "cornerPin": pin}
    project = {"width": 320, "height": 180, "fps": FPS, "activeTimeline": 0, "timelines": [{"tracks": [{"clips": [clip]}]}]}
    renderer = FrameRenderer(project, 320)
    try:
        edited, after = renderer.frame(1 / FPS), renderer.frame(2 / FPS)
    finally:
        renderer.close()
    red = lambda frame, x, y: frame[int(180 * y), int(320 * x), 0] > 180 and frame[int(180 * y), int(320 * x), 1] < 80  # noqa: E731
    assert not red(edited, 0.8, 0.8) and red(edited, 0.3, 0.3)  # the corner pulled in to the middle
    assert red(after, 0.8, 0.8)  # the next frame keeps its tracked corner


NODE_RUN = """
import { editPinCorner, resetPinCorner } from %s;
const cases = JSON.parse(process.argv[1]);
const out = cases.map(([pin, t, c, x, y, fps, reset]) => { try { return reset ? resetPinCorner(pin, t, c, fps) : editPinCorner(pin, t, c, x, y, fps); } catch (e) { return { error: String(e.message) }; } });
console.log(JSON.stringify(out));
"""


# Node by name, or FORMCUT_NODE: the suite takes a folder off PATH when it holds an agent program (conftest.py), which
# on a Mac with Homebrew is also where node is
NODE = os.environ.get("FORMCUT_NODE") or shutil.which("node")


def _node_strips_types() -> bool:
    if NODE is None:
        return False
    try:
        major, minor = (
            int(v)
            for v in subprocess.run([NODE, "-p", "process.versions.node"], capture_output=True, text=True, check=False).stdout.split(".")[
                :2
            ]
        )
    except ValueError:
        return False
    return (major, minor) >= (22, 6)


@pytest.mark.skipif(not _node_strips_types(), reason="needs Node 22.6 or newer to run TypeScript")
def test_the_window_makes_the_same_pin_as_the_engine():
    source = (ROOT / "frontend" / "src" / "engine" / "pin-edit.ts").as_uri()
    fixed = {"points": [[0, 0], [1, 0], [1, 1], [0, 1]]}
    cases = [
        [TRACKED, 1 / FPS, 2, 0.8, 0.95, FPS, False],
        [TRACKED, 0.5 / FPS, 0, 0.0, 0.0, FPS * 4, False],
        [edit_corner(TRACKED, 2 / FPS, 1, 0.85, 0.15, FPS), 2 / FPS, 1, 0, 0, FPS, True],
        [fixed, 3.0, 3, 0.05, 0.9, FPS, False],
        [TRACKED, 0.0, 4, 0.5, 0.5, FPS, False],
        [TRACKED, 0.0, 2, 0.5, 0.5, FPS, False],
    ]
    run = subprocess.run(
        [
            NODE,
            "--experimental-strip-types",
            "--no-warnings",
            "--input-type=module",
            "-e",
            NODE_RUN % json.dumps(source),
            json.dumps(cases),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    window = json.loads(run.stdout)
    engine = [
        edit_corner(TRACKED, 1 / FPS, 2, 0.8, 0.95, FPS),
        edit_corner(TRACKED, 0.5 / FPS, 0, 0.0, 0.0, FPS * 4),
        reset_corner(edit_corner(TRACKED, 2 / FPS, 1, 0.85, 0.15, FPS), 2 / FPS, 1, FPS),
        edit_corner(fixed, 3.0, 3, 0.05, 0.9, FPS),
    ]
    for mine, theirs in zip(engine, window[:4], strict=True):
        assert json.dumps(theirs, sort_keys=True) == json.dumps(mine, sort_keys=True) or theirs == pytest.approx(mine)
    assert "corner" in window[4]["error"] and "fold" in window[5]["error"]
