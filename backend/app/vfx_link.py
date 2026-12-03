"""A FormVFX live comp as a clip: a `.fvxlink` in the media library, its frames from FormVFX's Live Link.

FormVFX (nodemode-dev/formVFX, backend/app/engine/link.py and routers/link.py) writes a `.fvxlink` descriptor for a
composition: format `formvfx.link/1`, the project's path and id, the comp's id and name, its size, rate and length.
While FormVFX runs it serves the comp at GET /api/link/info, /api/link/frame.png and /api/link/audio, each needing
the `x-formvfx-local: 1` header and nothing else (those reads need no window key), on loopback.

Here a descriptor becomes a video item in the media library (its file `<id>.fvxlink`, its record carrying `link`).
The renderer asks FormVFX for each frame (frame_rgba), so preview and export stay one renderer; with FormVFX closed
the clip is unreadable and says why, as a missing file does. Render and replace (POST /api/vfx-link/<id>/render) reads
every frame and the sound and writes a normal movie with formcut's own ffmpeg, a separate program as always, then
the window points the project's clips at it, so a project never depends on FormVFX running.

The network rules: only FormVFX's own fixed routes are called, never an address or URL template from a descriptor; the
address is loopback http only (FORMVFX_URL, else FormVFX's engine.json, else its default 127.0.0.1:8250); no proxy
from the environment, no redirects followed, and each reply's size and type are checked before use.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
import re
import subprocess
import tempfile
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit

import httpx
import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import jobs

router = APIRouter(prefix="/api/vfx-link", tags=["vfx-link"])

FORMAT = "formvfx.link/"
READS = 1  # the descriptor format this build reads (formvfx.link/1)
SUFFIX = ".fvxlink"
DEFAULT = "http://127.0.0.1:8250"  # FormVFX's own default (core/config.py BACKEND_PORT)
LOCAL_HEADER = {"x-formvfx-local": "1"}
LOOPBACK = ("127.0.0.1", "localhost", "::1")
MAX_FRAME = 256 * 1024 * 1024  # bytes a frame reply may carry (an 8192 px RGBA PNG at worst)
MAX_AUDIO = 64 * 1024 * 1024  # bytes a sound reply may carry (FormVFX's own cap is 600 s a request)
MAX_DESCRIPTOR = 64 * 1024
AUDIO_RATE, AUDIO_CHUNK = 48000, 30.0


class LinkUnavailable(RuntimeError):
    """FormVFX did not answer, or answered with something formcut cannot use; the message says what to do."""


# ---- the descriptor ----


def _text(value: object, limit: int) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str | int) or isinstance(value, bool) or len(str(value)) > limit or "\x00" in str(value):
        raise ValueError
    return str(value)


PROJECT_EXT = (".fvxproj", ".ecproj", ".ecprojx")  # FormVFX's own project files (engine/link.py PROJECT_EXT)
_TOKEN = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")  # a project id or a comp id as FormVFX writes them
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+:")  # smb:, file:, http: (a drive letter has one letter only)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def project_shape(value: str) -> str:
    """A link's project path as formcut will forward it: absolute and on this computer (no UNC or network share,
    no URL scheme, no `..`), naming a FormVFX project file. Raises ValueError naming what is wrong. Whether the file
    is there is asked when it is used (project_file)."""
    text = value.strip()
    if _CONTROL.search(text):
        raise ValueError("the link's project path holds control characters")
    if text.startswith(("\\\\", "//")) or _SCHEME.match(text):
        raise ValueError("the link's project is on a network share or behind a URL; formcut forwards only a project on this computer")
    if not (PurePosixPath(text).is_absolute() or PureWindowsPath(text).is_absolute()) or PureWindowsPath(text).drive.startswith("\\\\"):
        raise ValueError("the link's project path is not absolute; export the link again from FormVFX")
    if ".." in PurePosixPath(text.replace("\\", "/")).parts:
        raise ValueError("the link's project path climbs out of its folder (..)")
    if not text.lower().endswith(PROJECT_EXT):
        raise ValueError("the link's project is not a FormVFX project file (.fvxproj)")
    return text


def project_file(link: dict) -> str | None:
    """The link's project file as it is now, its links followed: the resolved path when it is still a FormVFX
    project file on this computer, else None (FormVFX then finds the project by its id, as it does when a project is
    moved)."""
    raw = link.get("project")
    if not raw:
        return None
    try:
        real = Path(project_shape(str(raw))).expanduser().resolve(strict=True)
        project_shape(str(real))  # where a link points is checked as the path itself was
    except (OSError, ValueError, RuntimeError):
        return None
    return str(real) if real.is_file() else None


SIDES, RATES, LENGTH = (16, 8192), (1.0, 240.0), (0.01, 24 * 3600.0)  # what a comp's size, rate and length may be


def _number(value: object, bounds: tuple[float, float]) -> float | None:
    """A positive finite number inside bounds, else None: a descriptor is often a downloaded file, and a rate of 1e-300
    or a width of 1e9 would otherwise size a render that fills the disk or the memory."""
    try:
        number = float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
    return number if number is not None and math.isfinite(number) and bounds[0] <= number <= bounds[1] else None


def _side(value: object) -> int | None:
    number = _number(value, SIDES)
    return int(number) if number else None


def parse(descriptor: object) -> dict:
    """A `.fvxlink` descriptor read as FormVFX writes it, keeping only the fields formcut uses (its URL templates are
    dropped: formcut calls FormVFX's own routes). Raises ValueError naming what is wrong."""
    if not isinstance(descriptor, dict) or not str(descriptor.get("format") or "").startswith(FORMAT):
        raise ValueError("this is not a FormVFX Live Link file (its format should be formvfx.link/1)")
    try:
        major = int(str(descriptor["format"])[len(FORMAT) :].split(".")[0])
    except ValueError:
        raise ValueError("this is not a FormVFX Live Link file (its format should be formvfx.link/1)") from None
    if major > READS:
        raise ValueError(
            f"this link was written by a newer FormVFX ({descriptor.get('formvfx') or descriptor['format']}); update formcut to open it"
        )
    comp = descriptor.get("comp") if isinstance(descriptor.get("comp"), dict) else {}
    try:
        project, project_id = _text(descriptor.get("project"), 4096), _text(descriptor.get("projectId"), 128)
    except ValueError:
        raise ValueError("the link's project is not a path formcut can pass on") from None
    if project is not None:
        project = project_shape(project)
    if project_id is not None and not _TOKEN.match(project_id):
        raise ValueError("the link's project id is not one FormVFX writes")
    try:
        comp_id, comp_name = _text(comp.get("id"), 128), _text(comp.get("name"), 512)
    except ValueError:
        raise ValueError("the link's comp is not one formcut can name") from None
    if (comp_id is not None and not _TOKEN.match(comp_id)) or (comp_name is not None and _CONTROL.search(comp_name)):
        raise ValueError("the link's comp is not one formcut can name")
    if not project and not project_id:
        raise ValueError("the link names no project: export it again from FormVFX after saving the project")
    if comp_id is None and comp_name is None:
        raise ValueError("the link names no comp: export it again from FormVFX")
    return {
        "format": f"{FORMAT}{major}",
        "formvfx": str(descriptor["formvfx"])[:64] if isinstance(descriptor.get("formvfx"), str) else None,
        "project": project,
        "projectId": project_id,
        "comp": {"id": comp.get("id") if comp_id is not None else None, "name": comp_name},
        "width": _side(descriptor.get("width")),
        "height": _side(descriptor.get("height")),
        "frameRate": _number(descriptor.get("frameRate"), RATES),
        "duration": _number(descriptor.get("duration"), LENGTH),
    }


# ---- where FormVFX runs: loopback only ----


def _loopback(url: object) -> str | None:
    """The address as scheme://host:port when it is plain http on this computer with a port and nothing else."""
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url.strip().rstrip("/"))
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "http" or parts.hostname not in LOOPBACK or not port or parts.username or parts.password:
        return None
    if parts.path or parts.query or parts.fragment:
        return None
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    return f"http://{host}:{port}"


def _formvfx_data() -> Path:
    raw = os.environ.get("FORMVFX_DATA_DIR", "").strip()
    return Path(raw).expanduser() if raw else Path.home() / "Formvfx"


def base() -> str:
    """Where FormVFX answers: FORMVFX_URL, else the address FormVFX records in its engine.json, else its default;
    anything that is not loopback http is passed over."""
    given = _loopback(os.environ.get("FORMVFX_URL", ""))
    if given:
        return given
    with contextlib.suppress(OSError, ValueError, AttributeError):
        recorded = _loopback(json.loads((_formvfx_data() / "engine.json").read_text(encoding="utf-8")).get("url"))
        if recorded:
            return recorded
    return DEFAULT


def _client(timeout: float = 20.0) -> httpx.Client:
    return httpx.Client(
        base_url=base(), headers=LOCAL_HEADER, trust_env=False, follow_redirects=False, timeout=httpx.Timeout(timeout, connect=2.0)
    )


def _query(link: dict) -> dict:
    """What FormVFX is told: the project file only as it resolves now on this computer (project_file), else only the
    project's id, which FormVFX matches against the open project and its recent ones; and the comp."""
    comp = link.get("comp") or {}
    pairs = {"project": project_file(link), "projectId": link.get("projectId"), "comp": comp.get("id"), "compName": comp.get("name")}
    query = {k: str(v) for k, v in pairs.items() if v not in (None, "")}
    if "project" not in query and "projectId" not in query:
        raise LinkUnavailable("the linked FormVFX project is not on this computer any more, and the link has no project id to find it by")
    return query


def _get(path: str, params: dict, limit: int, timeout: float = 20.0) -> bytes:
    """One of FormVFX's link routes: its reply's body, read up to limit bytes."""
    where = base()
    try:
        with _client(timeout) as client, client.stream("GET", path, params=params) as reply:
            status = reply.status_code
            if 300 <= status < 400:
                raise LinkUnavailable(f"FormVFX at {where} answered with a redirect, which formcut does not follow")
            body = bytearray()
            for chunk in reply.iter_bytes():
                body += chunk
                if len(body) > limit:
                    raise LinkUnavailable("FormVFX's reply was larger than a frame or a stretch of sound can be")
    except httpx.HTTPError as exc:
        raise LinkUnavailable(
            f"FormVFX is not answering at {where}: open FormVFX with the linked project, or Render and replace this clip"
        ) from exc
    if status >= 400:
        try:
            detail = str(json.loads(bytes(body)).get("detail") or "")[:300]
        except (ValueError, AttributeError):
            detail = ""
        raise LinkUnavailable(f"FormVFX could not serve the linked comp: {detail or f'error {status}'}")
    return bytes(body)


def info(link: dict) -> dict:
    """The comp as FormVFX serves it now: id, name, width, height, frameRate, duration."""
    try:
        data = json.loads(_get("/api/link/info", _query(link), MAX_DESCRIPTOR, timeout=10.0))
    except ValueError:
        raise LinkUnavailable("FormVFX's answer about the comp could not be read") from None
    comp = data.get("comp") if isinstance(data, dict) and isinstance(data.get("comp"), dict) else None
    if comp is None:
        raise LinkUnavailable("FormVFX's answer about the comp could not be read")
    return comp


def frame_png(link: dict, seconds: float, max_side: int) -> bytes:
    side = max(16, min(8192, int(max_side)))
    params = {**_query(link), "time": f"{max(0.0, float(seconds)):.9f}", "max": str(side)}
    body = _get("/api/link/frame.png", params, min(MAX_FRAME, 4 * side * side + (1 << 20)))  # no more than raw RGBA
    if not body.startswith(b"\x89PNG\r\n\x1a\n"):
        raise LinkUnavailable("FormVFX's frame was not a picture")
    return body


def frame_rgba(link: dict, seconds: float, max_side: int) -> np.ndarray:
    """The comp's frame at a time as an RGBA array."""
    from PIL import Image

    side = max(16, min(8192, int(max_side)))
    try:
        with Image.open(io.BytesIO(frame_png(link, seconds, side))) as picture:
            if max(picture.size) > side:  # FormVFX fits a frame inside the side asked for; anything larger is refused
                raise LinkUnavailable("FormVFX's frame was larger than the size asked for")
            return np.array(picture.convert("RGBA"))
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise LinkUnavailable("FormVFX's frame was not a picture formcut could read") from exc


def audio_pcm(link: dict, start: float, seconds: float) -> np.ndarray:
    """The comp's sound from start for seconds: float32 stereo at AUDIO_RATE, (samples, 2)."""
    params = {**_query(link), "start": f"{start:.9f}", "seconds": f"{seconds:.9f}", "rate": str(AUDIO_RATE)}
    body = _get("/api/link/audio", params, MAX_AUDIO)
    if len(body) < 44 or body[:4] != b"RIFF" or body[8:12] != b"WAVE":
        raise LinkUnavailable("FormVFX's sound was not a WAV file")
    at = body.find(b"data", 12)
    if at < 0:
        raise LinkUnavailable("FormVFX's sound had no samples")
    pcm = body[at + 8 :]
    usable = len(pcm) // 8 * 8
    return np.frombuffer(pcm[:usable], "<f4").reshape(-1, 2)


def audio_span(link: dict, start: float, seconds: float, cancelled=lambda: False) -> np.ndarray:
    """The comp's sound over a span, asked in chunks FormVFX takes and padded with silence to the exact length, so a
    comp whose sound is shorter than its picture still fills the span: (round(seconds * AUDIO_RATE), 2)."""
    want = max(0, round(seconds * AUDIO_RATE))
    out = np.zeros((want, 2), np.float32)
    at = 0
    while at < want:
        if cancelled():
            raise InterruptedError("Cancelled")
        take = min(round(AUDIO_CHUNK * AUDIO_RATE), want - at)
        got = audio_pcm(link, start + at / AUDIO_RATE, take / AUDIO_RATE)[:take]
        out[at : at + len(got)] = got
        at += take
    return out


def rate_of(record: dict, link: dict) -> float:
    """The comp's exact frame rate (the record's `fps` is rounded for display: 29.970 against 30000/1001 drifts a frame
    every half minute)."""
    for value in (record.get("frameRate"), link.get("frameRate"), record.get("fps")):
        rate = _number(value, RATES)
        if rate:
            return rate
    return 30.0


def link_of(record: dict) -> dict | None:
    """A media record's live link, when it is one."""
    link = record.get("link") if isinstance(record, dict) else None
    return link if isinstance(link, dict) and str(link.get("format") or "").startswith(FORMAT) else None


def is_live(media_id: str) -> bool:
    from .media import _find

    try:
        return link_of(_find(media_id)) is not None
    except HTTPException:
        return False


# ---- the routes ----


class ImportBody(BaseModel):
    link: dict | None = None  # the descriptor itself (the window reads a chosen file)
    path: str | None = None  # or a .fvxlink file on this computer (the desktop's own file dialog)
    name: str | None = None


def _read_descriptor(path: str) -> tuple[dict, str]:
    given = Path(path).expanduser()
    if given.suffix.lower() != SUFFIX:
        raise HTTPException(422, "choose a .fvxlink file, which FormVFX writes with Export Live Link Clip")
    try:
        file = given.resolve(strict=True)
        if not file.is_file():  # not a device, a pipe or a folder behind the name
            raise HTTPException(422, "that .fvxlink is not a file")
        with file.open("rb") as handle:
            raw = handle.read(MAX_DESCRIPTOR + 1)
        if len(raw) > MAX_DESCRIPTOR:
            raise HTTPException(422, "that .fvxlink is larger than a Live Link file can be")
        return json.loads(raw.decode("utf-8")), given.stem
    except (OSError, ValueError):
        raise HTTPException(422, "that .fvxlink could not be read as a Live Link file") from None


def _thumbnail(media_id: str, link: dict, duration: float, width: int) -> bool:
    from .media import THUMB_DIR

    with contextlib.suppress(LinkUnavailable, OSError, ValueError):
        from PIL import Image

        picture = Image.fromarray(frame_rgba(link, min(1.0, duration / 2), 320)).convert("RGB")
        picture.thumbnail((320, 320 * 4))
        THUMB_DIR.mkdir(parents=True, exist_ok=True)
        picture.save(THUMB_DIR / f"{media_id}.jpg", "JPEG", quality=85)
        return True
    return False


@router.post("/import", status_code=201)
def import_link(body: ImportBody) -> dict:
    """A `.fvxlink` (its descriptor, or its path) as a video item in the media library. FormVFX need not be running:
    the size, rate and length then come from the descriptor, and the item is read from FormVFX when it runs."""
    from . import media

    if body.link is None and not body.path:
        raise HTTPException(422, "send the link (the .fvxlink's contents) or the path of a .fvxlink")
    raw, stem = (body.link, "") if body.link is not None else _read_descriptor(str(body.path))
    try:
        link = parse(raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if link["project"] and project_file(link) is None:
        # imported, a link names a project file that is there: a missing one (or one whose links lead elsewhere) is
        # refused rather than left for FormVFX to search for
        raise HTTPException(422, "the link's FormVFX project file is not there; open the project in FormVFX and export the link again")
    comp = {}
    with contextlib.suppress(LinkUnavailable):
        comp = info(link)
    width = _side(comp.get("width")) or link["width"] or 1920
    height = _side(comp.get("height")) or link["height"] or 1080
    fps = float(_number(comp.get("frameRate"), RATES) or link["frameRate"] or 30.0)
    duration = float(_number(comp.get("duration"), LENGTH) or link["duration"] or 5.0)
    name = (body.name or stem or f"{link['comp'].get('name') or 'Comp'}").removesuffix(SUFFIX)[:200]
    media_id = uuid.uuid4().hex
    media.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    stored = media.MEDIA_DIR / f"{media_id}{SUFFIX}"
    stored.write_text(json.dumps(link, indent=2), encoding="utf-8")
    item = {
        "id": media_id,
        "name": name,
        "kind": "video",
        "size": stored.stat().st_size,
        "thumb": _thumbnail(media_id, link, duration, width),
        "duration": round(duration, 3),
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "frameRate": fps,  # exact, for the frame grid and Render and replace (rate_of)
        "source": "formvfx-link",
        "link": link,
    }
    with media._lock:
        items = [entry for entry in media._read() if entry.get("id") != media_id]
        media._write([*items, item])
    return item


def _record(media_id: str) -> tuple[dict, dict]:
    from .media import _find

    record = _find(media_id)
    link = link_of(record)
    if link is None:
        raise HTTPException(404, "that media is not a FormVFX live link")
    return record, link


@router.get("/{media_id}")
def link_status(media_id: str) -> dict:
    """Whether FormVFX is serving the linked comp now, and the comp as it serves it."""
    _, link = _record(media_id)
    try:
        return {"running": True, "comp": info(link), "address": base(), "link": link}
    except LinkUnavailable as exc:
        return {"running": False, "message": str(exc), "address": base(), "link": link}


def _encode(record: dict, link: dict, out: Path, report, cancelled) -> int:
    """Every frame and the sound of the linked comp written to out (ProRes 4444 with its alpha, PCM sound) by
    formcut's ffmpeg, a separate program. Returns the frame count."""
    from .tools import ffmpeg

    # bounded again here, whatever the record says (it is a file in the data folder)
    fps = rate_of(record, link)
    width, height = _side(record.get("width")) or 1920, _side(record.get("height")) or 1080
    count = max(1, round(float(_number(record.get("duration"), LENGTH) or 1.0) * fps))
    with tempfile.TemporaryDirectory(prefix="formcut-vfx-") as scratch:
        sound = Path(scratch) / "sound.f32"
        sound.write_bytes(np.ascontiguousarray(audio_span(link, 0.0, count / fps, cancelled), "<f4").tobytes())
        command = [
            ffmpeg(), "-v", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{width}x{height}", "-r", f"{fps}", "-i", "-",
            "-f", "f32le", "-ar", str(AUDIO_RATE), "-ac", "2", "-i", str(sound),
            "-map", "0:v", "-map", "1:a",
            "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le", "-c:a", "pcm_s16le", str(out),
        ]  # fmt: skip
        with tempfile.TemporaryFile("w+") as log:
            writer = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log)
            written = 0
            try:
                for index in range(count):
                    if cancelled():
                        break
                    picture = frame_rgba(link, index / fps, max(width, height))
                    if picture.shape[:2] != (height, width):
                        from PIL import Image

                        picture = np.array(Image.fromarray(picture).resize((width, height), Image.Resampling.LANCZOS))
                    writer.stdin.write(np.ascontiguousarray(picture).tobytes())
                    written += 1
                    report(written / count, f"Frame {written} of {count}")
            except BrokenPipeError:
                pass
            finally:
                with contextlib.suppress(BrokenPipeError, OSError):
                    writer.stdin.close()
                writer.wait()
            log.seek(0)
            detail = log.read()[-300:].strip()
    if cancelled():
        raise InterruptedError("Cancelled")
    if writer.returncode != 0 or written < count:
        raise RuntimeError(f"The rendered clip could not be written (ffmpeg exit {writer.returncode}): {detail or 'it stopped early'}")
    return count


@router.post("/{media_id}/render", status_code=202)
def render_and_replace(media_id: str) -> dict:
    """The linked comp rendered to a normal movie in the media library, as a job; its result names the new item
    (`media`), and the window then points the project's clips at it (media.replace, one undo step)."""
    record, link = _record(media_id)

    def operation(job_id, report, cancelled):
        from .media import ingest_path
        from .paths import DATA_DIR

        info(link)  # FormVFX answers, or the job ends here with what to do
        out = DATA_DIR / "renders" / f"formvfx-{job_id}.mov"
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            frames = _encode(record, link, out, report, cancelled)
        except BaseException:
            out.unlink(missing_ok=True)
            raise
        name = f"{record.get('name') or 'FormVFX comp'} (rendered).mov"
        made = ingest_path(out, name, {"source": "formvfx-render", "renderedFrom": media_id})
        return {"media": made, "frames": frames}

    return jobs.submit("formvfx-render", operation)
