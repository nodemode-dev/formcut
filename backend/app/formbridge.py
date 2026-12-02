"""ComfyUI through the FormBridge pack (Comfy-FormBridge-Suite, contract 1): a clip or picture from the media bin is sent
to the person's own ComfyUI server, one of the pack's workflows runs on it there, and what comes back lands in the
media bin as new items (frames joined into a movie), or as text for a caption.

The address is kept in formbridge.json in the data folder. The engine sends nothing but the chosen media to that
address, follows no redirect and uses no system proxy. The pack's routes are the only ones called."""

from __future__ import annotations

import contextlib
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import jobs, media
from .durable import read_json, write_json
from .media import ingest_path
from .paths import DATA_DIR
from .tools import ffmpeg

router = APIRouter(prefix="/api/formbridge", tags=["formbridge"])

STORE = DATA_DIR / "formbridge.json"
STAGING = DATA_DIR / "formbridge-staging"
DEFAULT_BASE = "http://127.0.0.1:8188"
PREFIX = "/formbridge/v1"
PACK = "Comfy-FormBridge-Suite"
CLIENT_ID = "formcut-" + uuid.uuid4().hex[:16]
STATUS_SECONDS = 5
TRANSFER_SECONDS = 600
POLL_SECONDS = 1.5
MEDIA_TYPES = {"image", "mask", "frames", "movie", "video", "media"}
SKIPPED_OUTPUTS = {"layer", "preview"}
NOT_INSTALLED = (
    f"The {PACK} pack does not answer at {{base}}. Put it in ComfyUI's custom_nodes folder, install its "
    "requirements with ComfyUI's own Python, restart ComfyUI, then press Check again."
)


def normalize_base(base: str) -> str:
    refused = HTTPException(422, "Give ComfyUI's address, such as http://127.0.0.1:8188")
    try:
        parts = urllib.parse.urlsplit((base or "").strip())
        host, port = parts.hostname, parts.port
    except ValueError as exc:
        raise refused from exc
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password or parts.query or parts.fragment:
        raise refused
    shown = f"[{host}]" if ":" in host else host
    return f"{parts.scheme}://{shown}" + (f":{port}" if port is not None else "") + parts.path.rstrip("/")


def settings() -> dict:
    stored = read_json(STORE, {})
    base = stored.get("base") if isinstance(stored, dict) else None
    return {"base": str(base or DEFAULT_BASE), "default": DEFAULT_BASE}


def _client(seconds: float) -> httpx.Client:
    return httpx.Client(timeout=seconds, follow_redirects=False, trust_env=False)


def _headers(json_body: bool = False) -> dict:
    from .main import APP_VERSION

    headers = {"X-FormBridge-Contract": "1", "X-FormBridge-Client": f"formcut/{APP_VERSION}", "Accept": "application/json"}
    if json_body:
        headers["Content-Type"] = "application/json"
    return headers


def _answer(response: httpx.Response, base: str) -> dict:
    if response.status_code in (404, 405) and "error" not in response.text[:200]:
        raise HTTPException(404, NOT_INSTALLED.format(base=base))
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code >= 400:
        err = body.get("error") if isinstance(body, dict) else None
        message = err.get("message") if isinstance(err, dict) else None
        status = response.status_code if response.status_code in (400, 404, 409, 413, 422) else 502
        raise HTTPException(status, message or f"ComfyUI answered with status {response.status_code}.")
    return body if isinstance(body, dict) else {}


def call(method: str, path: str, base: str | None = None, body: dict | None = None, seconds: float = STATUS_SECONDS) -> dict:
    root = normalize_base(base or settings()["base"])
    try:
        with _client(seconds) as client:
            response = client.request(method, root + PREFIX + path, json=body, headers=_headers(body is not None))
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Nothing answers at {root}: start ComfyUI there, or set its address.") from exc
    return _answer(response, root)


def handshake(base: str) -> dict:
    found = call("GET", "/handshake", base)
    comfy = found.get("comfyui") or {}
    out = {
        "ok": True,
        "pack": found.get("pack"),
        "comfyui": comfy,
        "device": found.get("device"),
        "packs": (found.get("nodes") or {}).get("packs") or [],
        "message": "",
    }
    if 1 not in (found.get("contract") or []):
        out.update(ok=False, message="This ComfyUI's FormBridge pack does not serve contract 1. Update the pack.")
    elif not comfy.get("supported"):
        wanted = comfy.get("minimum") or "a newer version"
        out.update(ok=False, message=f"ComfyUI {comfy.get('version') or ''} is too old for the pack; update it to {wanted} or later.")
    return out


def _quoted(workflow: str) -> str:
    return urllib.parse.quote(workflow, safe=".")


def readiness(workflow: str, base: str | None = None) -> dict:
    return call("GET", f"/workflows/{_quoted(workflow)}/readiness", base)


def workflows(base: str | None = None) -> list[dict]:
    listed = [w for w in call("GET", "/workflows", base).get("workflows") or [] if isinstance(w, dict)]

    def with_readiness(entry: dict) -> dict:
        try:
            ready = readiness(str(entry.get("id")), base)
        except HTTPException:
            ready = {"ready": False, "models": []}
        missing = [f"{m.get('file')} in {m.get('place') or m.get('folder')}" for m in ready.get("models") or [] if not m.get("present")]
        missing += [f"the {p.get('name')} node pack" for p in ready.get("packs") or [] if not p.get("present")]
        missing += [f"the {n.get('class')} node" for n in ready.get("nodes") or [] if not n.get("present")]
        return {**entry, "ready": bool(ready.get("ready")), "missing": missing}

    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(with_readiness, listed))


def _item(media_id: str) -> tuple[dict, Path]:
    item = next((m for m in media._read() if m.get("id") == media_id), None)
    path = media.media_path(media_id) if item else None
    if not item or not path:
        raise HTTPException(404, "That media item is not in the media bin, or its file is missing.")
    return item, path


def _input_kind(slot_type: str, item: dict) -> str:
    if slot_type in ("image", "mask"):
        if item.get("kind") != "image":
            raise HTTPException(400, f"{item.get('name')} is not a picture.")
        return "still"
    if item.get("kind") == "video":
        if slot_type == "frames":
            raise HTTPException(400, "This workflow takes a frame sequence, not a movie.")
        return "movie"
    if item.get("kind") == "image" and slot_type == "media":
        return "still"
    raise HTTPException(400, f"{item.get('name')} cannot go in a {slot_type} slot.")


def _upload(root: str, kind: str, path: Path, name: str) -> str:
    with _client(TRANSFER_SECONDS) as client, open(path, "rb") as fh:
        response = client.post(
            root + PREFIX + "/inputs",
            data={"kind": kind},
            files={"files": (name, fh)},
            headers={k: v for k, v in _headers().items() if k != "Accept"},
        )
    return str((_answer(response, root).get("input") or {}).get("id") or "")


def _download(root: str, file_id: str, dest: Path) -> Path:
    url = root + PREFIX + f"/files/{urllib.parse.quote(file_id)}"
    with _client(TRANSFER_SECONDS) as client, client.stream("GET", url, headers=_headers()) as response:
        if response.status_code >= 400:
            response.read()
            _answer(response, root)
        with open(dest, "wb") as fh:
            fh.writelines(response.iter_bytes(1 << 20))
    return dest


def _join(frames: list[Path], fps: float, dest: Path) -> Path:
    folder = frames[0].parent
    for index, frame in enumerate(frames):
        frame.rename(folder / f"{index:06d}{frame.suffix}")
    pattern = str(folder / f"%06d{frames[0].suffix}")
    command = [ffmpeg(), "-y", "-loglevel", "error", "-framerate", f"{fps:g}", "-start_number", "0", "-i", pattern]
    command += ["-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", str(dest)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode or not dest.is_file():
        raise ValueError("ffmpeg could not join the result frames into a movie: " + (done.stderr or "").strip()[-300:])
    return dest


def _land(root: str, workflow: str, job: dict, item: dict, folder: Path) -> dict:
    made, caption = [], ""
    for output in job.get("outputs") or []:
        name, kind, files = str(output.get("name") or "result"), output.get("kind"), output.get("files") or []
        if not files or name in SKIPPED_OUTPUTS:
            continue
        label = f"{item.get('name')} ({workflow} {name})"
        extra = {"source": "comfyui", "workflow": workflow, "output": name, "from": item.get("id")}
        if kind == "text":
            got = _download(root, files[0]["file_id"], folder / f"{uuid.uuid4().hex}.txt")
            caption = got.read_text(encoding="utf-8", errors="replace").strip()
            continue
        got = [
            _download(root, f["file_id"], folder / (uuid.uuid4().hex + (Path(str(f.get("name") or "")).suffix or ".png"))) for f in files
        ]
        if kind in ("frames", "matte", "mask") and len(got) > 1:
            fps = float(output.get("fps") or item.get("fps") or 24)
            sub = folder / uuid.uuid4().hex
            sub.mkdir()
            moved = [p.rename(sub / p.name) for p in got]
            made.append(ingest_path(_join(moved, fps, folder / f"{uuid.uuid4().hex}.mp4"), label, extra=extra))
        else:
            made.append(ingest_path(got[0], label, extra=extra))
    return {"media": made, "caption": caption, "cached": bool(job.get("cached"))}


class SettingsBody(BaseModel):
    base: str = Field(default=DEFAULT_BASE, max_length=500)


class RunBody(BaseModel):
    workflow: str = Field(min_length=1, max_length=120)
    slots: dict = Field(default_factory=dict)
    media: dict[str, str] = Field(default_factory=dict)
    reuse: bool = True


@router.get("")
def get_settings() -> dict:
    return settings()


@router.put("")
def put_settings(body: SettingsBody) -> dict:
    write_json(STORE, {"base": normalize_base(body.base)})
    return settings()


@router.get("/handshake")
def get_handshake(base: str | None = None) -> dict:
    try:
        return handshake(normalize_base(base or settings()["base"]))
    except HTTPException as exc:
        return {"ok": False, "message": str(exc.detail)}


@router.get("/workflows")
def get_workflows() -> dict:
    return {"workflows": workflows()}


@router.post("/run", status_code=202)
def run(body: RunBody) -> dict:
    root = normalize_base(settings()["base"])
    entry = call("GET", f"/workflows/{_quoted(body.workflow)}", root)
    types = {str(s.get("name")): str(s.get("type")) for s in entry.get("slots") or [] if isinstance(s, dict)}
    picked = {}
    for slot, media_id in body.media.items():
        if types.get(slot) not in MEDIA_TYPES:
            raise HTTPException(400, f"The workflow has no picture or video slot called {slot}.")
        item, path = _item(media_id)
        picked[slot] = (item, path, _input_kind(types[slot], item))
    if not picked:
        raise HTTPException(400, "Choose a clip or picture from the media bin.")
    first = next(iter(picked.values()))[0]

    def operation(job_id, report, cancelled):
        STAGING.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=STAGING))
        sent: list[str] = []
        try:
            slots = dict(body.slots)
            for slot, (item, path, kind) in picked.items():
                input_id = _upload(root, kind, path, str(item.get("name") or path.name).replace("/", "_") + path.suffix)
                sent.append(input_id)
                slots[slot] = input_id
            report(0.1)
            asked = {"workflow": body.workflow, "slots": slots, "client_id": CLIENT_ID, "reuse": body.reuse}
            job = call("POST", "/jobs", root, asked, 30).get("job") or {}
            while job.get("state") in ("queued", "running"):
                if cancelled():
                    call("POST", f"/jobs/{job['id']}/cancel", root, {}, 10)
                    raise InterruptedError("Cancelled")
                time.sleep(POLL_SECONDS)
                job = call("GET", f"/jobs/{job['id']}", root).get("job") or {}
                step = job.get("progress") or {}
                if step.get("max"):
                    report(0.1 + 0.75 * min(1.0, float(step.get("value") or 0) / float(step["max"])))
            if job.get("state") != "done":
                err = job.get("error") or {}
                raise ValueError(err.get("message") or f"The ComfyUI job ended {job.get('state')}.")
            report(0.85)
            return _land(root, body.workflow, job, first, folder)
        finally:
            for input_id in sent:
                with contextlib.suppress(HTTPException):
                    call("DELETE", f"/inputs/{urllib.parse.quote(input_id)}", root)
            shutil.rmtree(folder, ignore_errors=True)

    return jobs.submit("comfyui", operation)
