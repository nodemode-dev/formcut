"""A FormVFX live comp as a clip (2.24.0): a `.fvxlink` imported into the media library plays its frames from FormVFX's
Live Link while FormVFX runs, and Render and replace makes it a normal media file, so a project never depends on
FormVFX running.

The stand-in below answers FormVFX's Live Link routes as nodemode-dev/formVFX serves them (backend/app/routers/link.py:
GET /api/link/info, /api/link/frame.png and /api/link/audio, each refused without the `x-formvfx-local: 1` header, and
GET /api/health), on loopback. Each frame is one flat colour whose red channel counts the frame, so the frame a
clip shows at a time can be read back from its pixels."""

from __future__ import annotations

import io
import json
import struct
import subprocess
import threading
import time
import typing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest
from PIL import Image

RATE, WIDTH, HEIGHT, DURATION = 24.0, 64, 36, 0.5
DESCRIPTOR = {
    "format": "formvfx.link/1",
    "formvfx": "0.40.0",
    "project": "/projects/promo.fvxproj",
    "projectId": "p-123",
    "comp": {"id": 3, "name": "Title & lower third"},
    "width": WIDTH,
    "height": HEIGHT,
    "frameRate": RATE,
    "duration": DURATION,
    "frames": "/api/link/frame.png?project={project}&projectId={projectId}&comp={comp}&compName={compName}&time={seconds}",
    "audio": "/api/link/audio?project={project}&projectId={projectId}&comp={comp}&compName={compName}&start={seconds}&seconds={length}",
    "check": "/api/link/check",
    "render": "/api/link/render",
}


class StandIn(BaseHTTPRequestHandler):
    requests: typing.ClassVar[list[dict]] = []
    mode = "ok"

    def log_message(self, *args):
        pass

    def _send(self, status: int, body: bytes, kind: str, headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        StandIn.requests.append({"path": url.path, "query": query, "local": self.headers.get("x-formvfx-local")})
        if url.path == "/api/health":
            return self._send(200, b'{"status":"ok"}', "application/json")
        if self.headers.get("x-formvfx-local") != "1":
            return self._send(403, b'{"detail":"send the x-formvfx-local: 1 header"}', "application/json")
        if StandIn.mode == "redirect":
            return self._send(307, b"", "text/plain", {"location": "http://example.com/frame.png"})
        if url.path == "/api/link/info":
            comp = {"id": 3, "name": "Title & lower third", "width": WIDTH, "height": HEIGHT, "frameRate": RATE, "duration": DURATION}
            body = {"format": "formvfx.link/1", "formvfx": "0.40.0", "project": query.get("project"), "live": True, "comp": comp}
            return self._send(200, json.dumps(body).encode(), "application/json")
        if url.path == "/api/link/frame.png":
            if StandIn.mode == "html":
                return self._send(200, b"<html>not a picture</html>", "image/png")
            index = int(float(query["time"]) * RATE + 1e-6)
            picture = Image.new("RGBA", (WIDTH, HEIGHT), (10 * index, 200, 40, 255))
            out = io.BytesIO()
            picture.save(out, "PNG")
            return self._send(200, out.getvalue(), "image/png", {"x-width": str(WIDTH), "x-height": str(HEIGHT)})
        if url.path == "/api/link/audio":
            rate, seconds = int(query.get("rate", 48000)), float(query["seconds"])
            pcm = np.full((int(rate * seconds), 2), 0.25, "<f4").tobytes()
            header = (
                b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE" + b"fmt " + struct.pack("<IHHIIHH", 16, 3, 2, rate, rate * 8, 8, 32)
            )
            return self._send(200, header + b"data" + struct.pack("<I", len(pcm)) + pcm, "audio/wav")
        return self._send(404, b'{"detail":"no"}', "application/json")


@pytest.fixture(autouse=True)
def project_file(tmp_path, monkeypatch):
    """The linked FormVFX project, a real file: a link is imported only when its project is there."""
    path = tmp_path / "projects" / "promo.fvxproj"
    path.parent.mkdir()
    path.write_text('{"uid": "p-123"}')
    monkeypatch.setitem(DESCRIPTOR, "project", str(path))
    return path


@pytest.fixture
def formvfx(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    StandIn.requests, StandIn.mode = [], "ok"
    monkeypatch.setenv("FORMVFX_URL", f"http://127.0.0.1:{server.server_address[1]}")
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def nothing_running(monkeypatch, tmp_path):
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("FORMVFX_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("FORMVFX_DATA_DIR", str(tmp_path / "formvfx-data"))


def _client():
    from app.main import app
    from fastapi.testclient import TestClient

    return TestClient(app, base_url="http://127.0.0.1:8123", headers={"x-formcut-local": "1"})


def _finish(client, job_id):
    for _ in range(1500):
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["status"] not in ("queued", "running"):
            return status
        time.sleep(0.02)
    return status


# ---- the descriptor ----


def test_a_descriptor_is_read_as_formvfx_writes_it_and_only_its_known_fields_are_kept():
    from app.vfx_link import parse

    link = parse({**DESCRIPTOR, "frames": "http://example.com/steal?x={project}", "extra": "dropped"})
    assert link == {
        "format": "formvfx.link/1",
        "formvfx": "0.40.0",
        "project": DESCRIPTOR["project"],
        "projectId": "p-123",
        "comp": {"id": 3, "name": "Title & lower third"},
        "width": WIDTH,
        "height": HEIGHT,
        "frameRate": RATE,
        "duration": DURATION,
    }  # the URL templates are not kept: formcut calls FormVFX's own routes on loopback, never an address from a file


@pytest.mark.parametrize(
    ("descriptor", "why"),
    [
        ({**DESCRIPTOR, "format": "other.link/1"}, "not a FormVFX"),
        ({**DESCRIPTOR, "format": "formvfx.link/2"}, "newer FormVFX"),
        ({**DESCRIPTOR, "project": None, "projectId": None}, "project"),
        ({**DESCRIPTOR, "comp": {}}, "comp"),
        ({**DESCRIPTOR, "comp": {"id": 3, "name": "x" * 600}}, "comp"),
        ({**DESCRIPTOR, "project": "x" * 5000}, "project"),
        ("not a dict", "not a FormVFX"),
    ],
)
def test_a_descriptor_formcut_cannot_use_is_named(descriptor, why):
    from app.vfx_link import parse

    with pytest.raises(ValueError, match=why):
        parse(descriptor)


# ---- the address: loopback only ----


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com:8250",
        "http://192.168.1.4:8250",
        "https://127.0.0.1:8250",
        "http://user:pw@127.0.0.1:8250",
        "http://127.0.0.1:8250/x",
        "file:///etc/passwd",
    ],
)
def test_only_a_loopback_address_is_used(url, monkeypatch, tmp_path):
    from app import vfx_link

    monkeypatch.setenv("FORMVFX_URL", url)
    monkeypatch.setenv("FORMVFX_DATA_DIR", str(tmp_path))
    assert vfx_link.base() == "http://127.0.0.1:8250"  # FormVFX's own default, not the address given
    (tmp_path / "engine.json").write_text(json.dumps({"url": url}))
    monkeypatch.delenv("FORMVFX_URL")
    assert vfx_link.base() == "http://127.0.0.1:8250"
    (tmp_path / "engine.json").write_text(json.dumps({"url": "http://127.0.0.1:8321"}))
    assert vfx_link.base() == "http://127.0.0.1:8321"  # FormVFX's own record of where it runs


# ---- import, live frames, status ----


def test_a_link_is_imported_as_a_video_clip_whose_frames_come_from_formvfx(formvfx, project_file):
    from app.renderer import FrameRenderer

    client = _client()
    item = client.post("/api/vfx-link/import", json={"link": DESCRIPTOR, "name": "promo - Title.fvxlink"})
    assert item.status_code == 201, item.text
    item = item.json()
    assert item["kind"] == "video" and item["link"]["comp"]["id"] == 3 and item["source"] == "formvfx-link"
    assert (item["width"], item["height"], item["fps"], item["duration"]) == (WIDTH, HEIGHT, RATE, DURATION)
    assert item["thumb"] is True
    asked = [r for r in StandIn.requests if r["path"].startswith("/api/link/")]
    assert asked and all(r["local"] == "1" for r in asked)
    assert asked[0]["query"]["project"] == str(project_file.resolve()) and asked[0]["query"]["compName"] == "Title & lower third"
    clip = {"id": "live", "kind": "video", "label": "live", "start": 0, "duration": DURATION, "mediaId": item["id"]}
    project = {"width": WIDTH, "height": HEIGHT, "fps": RATE, "activeTimeline": 0, "timelines": [{"tracks": [{"clips": [clip]}]}]}
    renderer = FrameRenderer(project, WIDTH)
    try:
        for index in (0, 3, 7):
            frame = renderer.frame(index / RATE)
            assert abs(int(frame[HEIGHT // 2, WIDTH // 2, 0]) - 10 * index) <= 2, index
    finally:
        renderer.close()
    status = client.get(f"/api/vfx-link/{item['id']}").json()
    assert status["running"] is True and status["comp"]["name"] == "Title & lower third"


def test_with_formvfx_closed_the_clip_says_so_and_nothing_breaks(formvfx, monkeypatch):
    from app.renderer import FrameRenderer, MediaUnreadable

    client = _client()
    item = client.post("/api/vfx-link/import", json={"link": DESCRIPTOR}).json()
    formvfx.shutdown()
    formvfx.server_close()
    clip = {"id": "live", "kind": "video", "label": "live", "start": 0, "duration": DURATION, "mediaId": item["id"]}
    project = {"width": WIDTH, "height": HEIGHT, "fps": RATE, "activeTimeline": 0, "timelines": [{"tracks": [{"clips": [clip]}]}]}
    renderer = FrameRenderer(project, WIDTH)
    try:
        with pytest.raises(MediaUnreadable, match="FormVFX"):
            renderer.media_frame(clip, 0.0)
    finally:
        renderer.close()
    status = client.get(f"/api/vfx-link/{item['id']}").json()
    assert status["running"] is False and "FormVFX" in status["message"]


def test_formvfx_must_answer_on_its_own_terms(formvfx):
    from app.vfx_link import LinkUnavailable, frame_rgba, parse

    link = parse(DESCRIPTOR)
    StandIn.mode = "redirect"
    with pytest.raises(LinkUnavailable):
        frame_rgba(link, 0.0, 64)  # a redirect is not followed off loopback
    StandIn.mode = "html"
    with pytest.raises(LinkUnavailable, match="picture"):
        frame_rgba(link, 0.0, 64)


def test_a_link_that_does_not_parse_or_a_file_that_is_not_one_is_refused(formvfx, tmp_path):
    client = _client()
    assert client.post("/api/vfx-link/import", json={"link": {**DESCRIPTOR, "format": "x"}}).status_code == 422
    other = tmp_path / "notes.txt"
    other.write_text("{}")
    assert client.post("/api/vfx-link/import", json={"path": str(other)}).status_code == 422
    real = tmp_path / "promo - Title.fvxlink"
    real.write_text(json.dumps(DESCRIPTOR))
    made = client.post("/api/vfx-link/import", json={"path": str(real)})
    assert made.status_code == 201 and made.json()["name"] == "promo - Title"


def test_the_export_graphs_leave_a_live_clip_to_the_frame_path(formvfx):
    from app import fast_export, fast_layers

    item = _client().post("/api/vfx-link/import", json={"link": DESCRIPTOR}).json()
    clip = {"id": "live", "kind": "video", "label": "live", "start": 0, "duration": DURATION, "mediaId": item["id"]}
    project = {
        "width": WIDTH,
        "height": HEIGHT,
        "fps": 24,
        "duration": DURATION,
        "activeTimeline": 0,
        "timelines": [{"tracks": [{"clips": [clip]}]}],
    }
    assert fast_export.refusal(project) and "FormVFX" in fast_export.refusal(project)
    assert fast_layers.refusal(project)


# ---- Render and replace ----


def test_render_and_replace_writes_a_normal_movie_with_the_comps_frames_and_sound(formvfx):
    from app.media import _ffprobe, media_path

    client = _client()
    item = client.post("/api/vfx-link/import", json={"link": DESCRIPTOR, "name": "promo"}).json()
    job = client.post(f"/api/vfx-link/{item['id']}/render")
    assert job.status_code == 202, job.text
    done = _finish(client, job.json()["job_id"])
    assert done["status"] == "done", done
    made = done["result"]["media"]
    assert made["kind"] == "video" and "link" not in made and made["renderedFrom"] == item["id"]
    path = media_path(made["id"])
    assert path is not None and path.suffix == ".mov"
    probe = _ffprobe(path)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert (int(video["width"]), int(video["height"])) == (WIDTH, HEIGHT) and audio["channels"] == 2
    assert int(video.get("nb_frames") or round(float(probe["format"]["duration"]) * RATE)) == round(DURATION * RATE)
    frames = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True
    ).stdout
    pictures = np.frombuffer(frames, np.uint8).reshape(-1, HEIGHT, WIDTH, 3)
    assert [int(p[HEIGHT // 2, WIDTH // 2, 0]) for p in pictures] == [10 * i for i in range(len(pictures))]
    times = [float(r["query"]["time"]) for r in StandIn.requests if r["path"] == "/api/link/frame.png"]
    assert sorted(set(round(t * RATE) for t in times)) == list(range(round(DURATION * RATE)))


def test_render_and_replace_with_formvfx_closed_fails_and_adds_nothing(formvfx):
    from app.media import list_media

    client = _client()
    item = client.post("/api/vfx-link/import", json={"link": DESCRIPTOR}).json()
    before = len(list_media())
    formvfx.shutdown()
    formvfx.server_close()
    done = _finish(client, client.post(f"/api/vfx-link/{item['id']}/render").json()["job_id"])
    assert done["status"] == "error" and "FormVFX" in done["error"]
    assert len(list_media()) == before


def test_a_plain_media_item_is_not_a_link(tmp_path):
    from app.media import ingest_path

    picture = tmp_path / "p.png"
    Image.new("RGB", (8, 8)).save(picture)
    item = ingest_path(picture, "p.png")
    client = _client()
    assert client.get(f"/api/vfx-link/{item['id']}").status_code == 404
    assert client.post(f"/api/vfx-link/{item['id']}/render").status_code == 404


def test_a_downloaded_link_cannot_size_a_render_past_what_a_comp_can_be(tmp_path):
    """A .fvxlink is often a downloaded file: a rate, size or length out of range is dropped (the comp's own, read
    from FormVFX, or formcut's default stands in), so Render and replace cannot be sized to fill the disk."""
    from app.vfx_link import parse

    link = parse({**DESCRIPTOR, "frameRate": 1e-300, "width": 1e9, "height": -4, "duration": 1e9})
    assert (link["frameRate"], link["width"], link["height"], link["duration"]) == (None, None, None, None)
    folder = tmp_path / "trap.fvxlink"
    folder.mkdir()
    assert _client().post("/api/vfx-link/import", json={"path": str(folder)}).status_code == 422


def test_a_frame_larger_than_asked_for_is_refused(formvfx):
    from app.vfx_link import LinkUnavailable, frame_rgba, parse

    with pytest.raises(LinkUnavailable, match="larger"):
        frame_rgba(parse(DESCRIPTOR), 0.0, 32)  # the stand-in answers 64 px wide whatever is asked


@pytest.mark.parametrize(
    ("project", "why"),
    [
        ("\\\\server\\share\\promo.fvxproj", "network share"),
        ("//server/share/promo.fvxproj", "network share"),
        ("smb://server/share/promo.fvxproj", "network share"),
        ("file:///projects/promo.fvxproj", "network share"),
        ("projects/promo.fvxproj", "not absolute"),
        ("/projects/../etc/promo.fvxproj", "climbs"),
        ("/projects/promo.txt", "not a FormVFX project"),
        ("/projects/promo\n.fvxproj", "control"),
    ],
)
def test_a_project_path_formcut_would_not_forward_is_refused_in_words(project, why):
    from app.vfx_link import parse

    with pytest.raises(ValueError, match=why):
        parse({**DESCRIPTOR, "project": project})
    made = _client().post("/api/vfx-link/import", json={"link": {**DESCRIPTOR, "project": project}})
    assert made.status_code == 422 and why in made.json()["detail"]


@pytest.mark.parametrize("comp", [{"id": "3; rm -rf", "name": "x"}, {"id": 3, "name": "two\nlines"}, {"id": "x" * 200, "name": "x"}])
def test_a_comp_formcut_would_not_forward_is_refused(comp):
    from app.vfx_link import parse

    with pytest.raises(ValueError, match="comp"):
        parse({**DESCRIPTOR, "comp": comp})


def test_a_missing_project_file_is_refused_and_one_moved_later_is_found_by_its_id(formvfx, project_file, tmp_path):
    client = _client()
    gone = client.post("/api/vfx-link/import", json={"link": {**DESCRIPTOR, "project": str(tmp_path / "elsewhere" / "promo.fvxproj")}})
    assert gone.status_code == 422 and "not there" in gone.json()["detail"]
    sneaky = tmp_path / "projects" / "link.fvxproj"
    (tmp_path / "notes.txt").write_text("{}")
    try:
        sneaky.symlink_to(tmp_path / "notes.txt")
    except OSError:  # Windows without the right to make links: the rest still runs
        sneaky = None
    if sneaky is not None:
        led = client.post("/api/vfx-link/import", json={"link": {**DESCRIPTOR, "project": str(sneaky)}})
        assert led.status_code == 422  # a project path that is a link to something other than a project file
    item = client.post("/api/vfx-link/import", json={"link": DESCRIPTOR}).json()
    project_file.unlink()
    StandIn.requests.clear()
    assert client.get(f"/api/vfx-link/{item['id']}").json()["running"] is True
    asked = [r for r in StandIn.requests if r["path"] == "/api/link/info"]
    assert asked and "project" not in asked[0]["query"] and asked[0]["query"]["projectId"] == "p-123"  # by its id only
