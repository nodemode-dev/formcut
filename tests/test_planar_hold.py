"""When the track is lost (2.24.0): Stop, the default, ends the track where the plane went, as it always has; Hold keeps
the last good position for the lost frames and marks them held, so a plane that leaves the shot for a moment does not
end the track. The setting is not part of what a track depends on, so changing it keeps the frames already tracked."""

from __future__ import annotations

import subprocess
import time

import numpy as np
import pytest
from app import planar_bench
from app.main import app
from fastapi.testclient import TestClient

GOOD, GONE = 12, 24


def _client():
    return TestClient(app, base_url="http://127.0.0.1:8123", headers={"x-formcut-local": "1"})


def _finish(client, job_id):
    for _ in range(1500):
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["status"] not in ("queued", "running"):
            return status
        time.sleep(0.02)
    return status


@pytest.fixture(scope="module")
def vanishing(tmp_path_factory):
    """Twelve frames of a tracked plane, then twenty-four of noise: (media id, true corners, size)."""
    from app.media import ingest_path

    s = planar_bench.Scenario(**{**planar_bench.SCENARIOS["moderate"].__dict__, "frames": GOOD})
    frames, truth, _ = planar_bench.shot(s)
    rng = np.random.default_rng(5)
    frames += [(rng.random((s.height, s.width, 3)) * 255).astype(np.uint8) for _ in range(GONE)]
    path = tmp_path_factory.mktemp("hold") / "gone.mkv"
    size = f"{s.width}x{s.height}"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", size, "-r", "30", "-i", "-"]
    encode = subprocess.Popen([*command, "-c:v", "ffv1", "-pix_fmt", "bgr0", str(path)], stdin=subprocess.PIPE)
    for frame in frames:
        encode.stdin.write(frame.tobytes())
    encode.stdin.close()
    assert encode.wait() == 0
    return ingest_path(path, "gone.mkv")["id"], truth, (s.width, s.height)


def _layer(truth, size, layer_id, lost=None):
    c = truth[0]
    centre = c.mean(0)
    points = ((c - centre) * 0.92 + centre) / size
    settings = {"perspective": True} if lost is None else {"perspective": True, "lost": lost}
    return {"id": layer_id, "shapes": [{"points": points.round(6).tolist()}], "reference": 0.0, "settings": settings}


def _track(client, media_id, layer, stop=GOOD + GONE - 1):
    job = client.post("/api/planar/track", json={"media_id": media_id, "layer": layer, "start": 0, "stop": stop / 30})
    assert job.status_code == 202, job.text
    return _finish(client, job.json()["job_id"])


def test_stop_is_the_default_and_still_ends_the_track_where_the_plane_went(vanishing):
    media_id, truth, size = vanishing
    client = _client()
    done = _track(client, media_id, _layer(truth, size, "stop-default"))
    assert done["status"] == "done" and "lost" in done["result"] and "held" not in done["result"], done
    read = client.get("/api/planar/track/stop-default").json()
    assert max(read["frames"]) < done["result"]["lost"]
    assert read.get("held", []) == []


def test_hold_keeps_the_last_good_position_through_the_lost_frames_and_marks_them(vanishing):
    media_id, truth, size = vanishing
    client = _client()
    done = _track(client, media_id, _layer(truth, size, "held-layer", lost="hold"))
    assert done["status"] == "done", done
    assert "lost" not in done["result"], done["result"]  # the track ran to the end it was asked for
    assert done["result"]["to"] == GOOD + GONE - 1 and done["result"]["held"] >= GONE - 2, done["result"]
    read = client.get("/api/planar/track/held-layer").json()
    assert read["frames"] == list(range(GOOD + GONE))
    held = read["held"]
    assert held == sorted(held) and held == list(range(held[0], GOOD + GONE)), held  # one run, to the end
    assert held[0] >= GOOD - 2, held  # the plane was there for its first twelve frames
    first = read["frames"].index(held[0])
    good = np.array(read["matrices"][first - 1])
    for i in held:
        assert np.allclose(read["matrices"][read["frames"].index(i)], good), i  # the last good position, unchanged
    for i in read["frames"][:first]:
        assert i not in held


def test_the_setting_does_not_start_a_track_afresh_and_a_bad_value_is_named(vanishing):
    media_id, truth, size = vanishing
    client = _client()
    _track(client, media_id, _layer(truth, size, "switched"), stop=6)
    before = client.get("/api/planar/track/switched").json()
    assert before["frames"] == list(range(7))
    # a frame on, now with Hold: the seven frames already tracked are kept, so the next starts from frame 6
    done = _track(client, media_id, {**_layer(truth, size, "switched", lost="hold")}, stop=6)
    assert done["status"] == "done"
    job = client.post(
        "/api/planar/track",
        json={"media_id": media_id, "layer": _layer(truth, size, "switched", lost="hold"), "start": 6 / 30, "stop": 8 / 30},
    )
    assert job.status_code == 202, job.text
    assert _finish(client, job.json()["job_id"])["status"] == "done"
    assert client.get("/api/planar/track/switched").json()["frames"] == list(range(9))
    bad = client.post(
        "/api/planar/track", json={"media_id": media_id, "layer": _layer(truth, size, "bad", lost="drift"), "start": 0, "stop": 0.1}
    )
    assert bad.status_code == 400 and "lost" in bad.json()["detail"]


def test_clearing_a_range_clears_its_held_marks(vanishing):
    media_id, truth, size = vanishing
    client = _client()
    _track(client, media_id, _layer(truth, size, "cleared", lost="hold"))
    held = client.get("/api/planar/track/cleared").json()["held"]
    assert held
    client.delete("/api/planar/track/cleared", params={"start": held[0], "stop": GOOD + GONE})
    read = client.get("/api/planar/track/cleared").json()
    assert read["held"] == [] and max(read["frames"]) < held[0]


def test_the_tracker_holds_its_prediction_where_it_is_told():
    from app.planar import PlanarTracker, Settings

    rng = np.random.default_rng(3)
    first = (rng.random((180, 320, 3)) * 255).astype(np.uint8)
    matte = np.zeros((180, 320), np.uint8)
    matte[40:140, 80:240] = 255
    tracker = PlanarTracker(first, matte, Settings(perspective=True, motion="manual"))
    there = np.array([[1, 0, 7], [0, 1, -3], [0, 0, 1]], float)
    tracker.hold(there)
    h, _ = tracker.step(first)
    assert np.allclose(h, there)  # manual motion steps by the prediction, which now starts from the held place
