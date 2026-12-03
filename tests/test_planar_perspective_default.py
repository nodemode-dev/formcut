"""A four-corner surface tracks in perspective by default (2.24.0), and a frame the chosen model cannot hold is refitted
in perspective.

A screen or a corner-pin target is a plane seen at an angle, and a similarity (move, turn, scale) cannot follow its
corners as it tilts: on synthetic screen clips with exact corners, the old default (Perspective off) left 25 to 35 px
of mean error on a tilting screen, against well under a pixel with Perspective on. A layer drawn as four corners now
tracks in perspective unless the person chose otherwise; any other shape keeps the old default. A frame where a lower
model holds under 0.6 of its points is refitted in perspective from the same point pairs, kept when that holds at
least 0.2 more of them, and marked."""

from __future__ import annotations

import math
import subprocess
import time

import cv2
import numpy as np
import pytest
from app.main import app
from fastapi.testclient import TestClient

W, H, FRAMES, F = 640, 360, 30, 600.0
PLANE_W, PLANE_H = 300, 200


def _texture(seed: int = 4) -> np.ndarray:
    """A photo-like texture: soft colour fields with shapes and fine detail, so the plane has points to follow."""
    rng = np.random.default_rng(seed)
    img = np.zeros((PLANE_H, PLANE_W, 3), np.float32)
    amp = 1.0
    for octave in range(5):
        cells = 4 * 2**octave
        small = rng.standard_normal((max(2, PLANE_H * cells // PLANE_W), cells, 3)).astype(np.float32)
        img += amp * cv2.resize(small, (PLANE_W, PLANE_H), interpolation=cv2.INTER_CUBIC)
        amp *= 0.6
    img = (img - img.min()) / max(1e-6, img.max() - img.min())
    canvas = (60 + 150 * img).astype(np.uint8)
    for _ in range(30):
        colour = tuple(int(c) for c in rng.integers(20, 240, 3))
        centre = (int(rng.integers(0, PLANE_W)), int(rng.integers(0, PLANE_H)))
        cv2.circle(canvas, centre, int(rng.integers(4, 30)), colour, -1, cv2.LINE_AA)
    return cv2.GaussianBlur(canvas, (0, 0), 0.8)


def _homography(yaw: float, pitch: float, roll: float, tx: float, ty: float) -> np.ndarray:
    """Plane texture pixels to frame pixels for a plane turned by yaw, pitch and roll (degrees) before a pinhole."""
    y, p, r = (math.radians(a) for a in (yaw, pitch, roll))
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    rot = rz @ rx @ ry
    k = np.array([[F, 0, W / 2], [0, F, H / 2], [0, 0, 1]])
    centre = np.array([[1, 0, -PLANE_W / 2], [0, 1, -PLANE_H / 2], [0, 0, 1]], float)
    h = k @ np.column_stack([rot[:, 0], rot[:, 1], [tx, ty, F]]) @ centre
    return h / h[2, 2]


def tilting_plane() -> tuple[list[np.ndarray], list[np.ndarray]]:
    """A textured plane that swings from facing left and down to facing right and up, over a grey ground:
    (frames, its four true corners per frame, top left first)."""
    texture = _texture()
    ground = np.full((H, W, 3), 90, np.uint8)
    corners = np.array([[0, 0], [PLANE_W, 0], [PLANE_W, PLANE_H], [0, PLANE_H]], float).reshape(-1, 1, 2)
    frames, truth = [], []
    for i in range(FRAMES):
        s = 0.5 - 0.5 * math.cos(math.pi * i / (FRAMES - 1))
        h = _homography(-28 + 56 * s, 18 - 36 * s, -5 + 12 * s, -40 + 80 * s, 10 - 20 * s)
        plane = cv2.warpPerspective(texture, h, (W, H), flags=cv2.INTER_LINEAR)
        alpha = cv2.warpPerspective(np.ones((PLANE_H, PLANE_W), np.float32), h, (W, H), flags=cv2.INTER_LINEAR)[..., None]
        frames.append((ground * (1 - alpha) + plane * alpha).astype(np.uint8))
        truth.append(cv2.perspectiveTransform(corners, h).reshape(4, 2))
    return frames, truth


@pytest.fixture(scope="module")
def tilting(tmp_path_factory):
    from app.media import ingest_path

    frames, truth = tilting_plane()
    path = tmp_path_factory.mktemp("tilt") / "tilt.mkv"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", "30", "-i", "-"]
    encode = subprocess.Popen([*command, "-c:v", "ffv1", "-pix_fmt", "bgr0", str(path)], stdin=subprocess.PIPE)
    for frame in frames:
        encode.stdin.write(frame.tobytes())
    encode.stdin.close()
    assert encode.wait() == 0
    return ingest_path(path, "tilt.mkv")["id"], frames, truth


def _finish(client, job_id):
    for _ in range(3000):
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["status"] not in ("queued", "running"):
            return status
        time.sleep(0.02)
    return status


def _quad_layer(truth, layer_id, settings):
    c = truth[0]
    centre = c.mean(0)
    points = ((c - centre) * 0.9 + centre) / (W, H)  # four corners just inside the plane's own
    return {"id": layer_id, "shapes": [{"points": points.round(6).tolist()}], "reference": 0.0, "settings": settings}


def _mean_error(client, layer_id, truth) -> float:
    surface = ",".join(f"{v:.6f}" for v in (truth[0] / (W, H)).ravel())
    data = client.get(f"/api/planar/track/{layer_id}", params={"surface": surface}).json()
    corners = np.array(data["corners"]) * (W, H)
    assert data["frames"] == list(range(FRAMES)), data["frames"]
    return float(np.mean([np.linalg.norm(corners[k] - truth[i], axis=1).mean() for k, i in enumerate(data["frames"])]))


def _track(client, media_id, layer):
    job = client.post("/api/planar/track", json={"media_id": media_id, "layer": layer, "start": 0, "stop": (FRAMES - 1) / 30})
    assert job.status_code == 202, job.text
    done = _finish(client, job.json()["job_id"])
    assert done["status"] == "done", done
    return done


def test_a_four_corner_layer_tracks_a_tilting_plane_in_perspective_by_default(tilting):
    media_id, _, truth = tilting
    client = TestClient(app, base_url="http://127.0.0.1:8123", headers={"x-formcut-local": "1"})
    _track(client, media_id, _quad_layer(truth, "quad-default", {}))  # nothing chosen: the default
    error = _mean_error(client, "quad-default", truth)
    assert error < 1.0, error


def test_the_persons_own_choice_is_kept():
    from app.planar_api import Layer, _settings

    four = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
    many = [[0.5 + 0.3 * math.cos(a), 0.5 + 0.3 * math.sin(a)] for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)]

    def layer(points, settings, kind="polygon"):
        return Layer(id="x", shapes=[{"points": points, "kind": kind}], reference=0.0, settings=settings)

    assert _settings(layer(four, {}).settings, layer(four, {})).perspective is True
    assert _settings(layer(four, {"perspective": False}).settings, layer(four, {"perspective": False})).perspective is False
    assert _settings(layer(many, {}).settings, layer(many, {})).perspective is False  # an ellipse keeps the old default
    assert _settings(layer(four, {}, "xspline").settings, layer(four, {}, "xspline")).perspective is False  # a curve


def _similarity_run(frames, truth) -> tuple[list[bool], list[float]]:
    from app.planar import PlanarTracker, Settings

    matte = np.zeros((H, W), np.uint8)
    c = truth[0]
    centre = c.mean(0)
    cv2.fillPoly(matte, [np.round((c - centre) * 0.9 + centre).astype(np.int32)], 255)
    tracker = PlanarTracker(frames[0], matte, Settings())  # a similarity: Perspective off
    assert tracker.model == "similarity"
    promoted, errors = [], []
    for i in range(1, FRAMES):
        h, _ = tracker.step(frames[i])
        promoted.append(tracker.promoted)
        corners = cv2.perspectiveTransform(truth[0].reshape(-1, 1, 2), h).reshape(4, 2)
        errors.append(float(np.linalg.norm(corners - truth[i], axis=1).mean()))
    return promoted, errors


def test_a_frame_a_similarity_cannot_hold_is_refitted_in_perspective_and_marked(tilting, monkeypatch):
    """The unit: a tracker told to use a similarity, on the tilting plane. The frames whose points a similarity cannot
    hold are refitted in perspective and marked, and the corners stay on the plane; with the fallback switched off the
    same run drifts off it."""
    from app import planar

    _, frames, truth = tilting
    promoted, errors = _similarity_run(frames, truth)
    assert any(promoted), promoted
    assert np.mean(errors) < 2.0, errors
    monkeypatch.setattr(planar, "PROMOTE_BELOW", 0.0)  # never refitted: the similarity alone
    never, drifted = _similarity_run(frames, truth)
    assert not any(never)
    assert np.mean(drifted) > 3 * np.mean(errors) and np.mean(drifted) > 5.0, (np.mean(drifted), np.mean(errors))


def test_the_fallback_is_kept_only_when_it_holds_more_of_the_points():
    """Point pairs a similarity describes exactly are never refitted; pairs only a perspective describes are."""
    from app.planar import promote

    rng = np.random.default_rng(1)
    a = rng.uniform(0, 200, (200, 2)).astype(np.float32)
    turn = np.array([[0.98, -0.17, 4.0], [0.17, 0.98, -3.0], [0, 0, 1]])
    b = cv2.perspectiveTransform(a.reshape(-1, 1, 2).astype(np.float64), turn).reshape(-1, 2).astype(np.float32)
    assert promote("similarity", a, b) is None  # it already holds every point
    tilt = np.array([[1.0, 0.05, 2.0], [0.02, 1.0, 1.0], [0.0012, 0.0009, 1]])
    b = cv2.perspectiveTransform(a.reshape(-1, 1, 2).astype(np.float64), tilt).reshape(-1, 2).astype(np.float32)
    fitted = promote("similarity", a, b)
    assert fitted is not None
    h, inliers = fitted
    assert inliers.mean() > 0.95 and np.allclose(h, tilt, atol=1e-3)
    assert promote("perspective", a, b) is None  # nothing above perspective to go to
