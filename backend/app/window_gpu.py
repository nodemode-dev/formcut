"""The frame executor in the window's WebGPU, for formcut on Android (C5, W7).

On Android the engine has no GPU library: wgpu-native and formcut_native have no Android build. The window has
WebGPU, and WebGPU runs WGSL, so on Android the frame recorder (gpu_frame.Recorder) talks to `WindowFrame`: the
same interface and the same semantics as gpu_frame.PyFrame (one bind layout, one command buffer a frame, one
readback), with the frame's steps sent to the window and run there by `frontend/src/ui/gpu-frame.ts`. The kernels
are the engine's own WGSL strings, sent once each and kept by the window by their hash, so nothing is copied into
the window's code. Previews and exports both take this path while the window is open; when it is closed, or its
WebGPU fails, the frame falls back to the CPU reference as on the desktop.

The window says what it has (POST /api/gpu/hello); a job is one frame, fetched by the window's long poll
(POST /api/gpu/next) as one binary body, and answered with the readback's bytes (POST /api/gpu/<id>).
"""

from __future__ import annotations

import collections
import hashlib
import json
import os
import struct
import threading
import time
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel

router = APIRouter(prefix="/api/gpu", tags=["gpu"])

CLAIM_SECONDS = 2.0
FRAME_SECONDS = 30.0
FRESH_SECONDS = 60.0
_lock = threading.Condition()
_queue: collections.deque = collections.deque()
_answers: dict[str, tuple[bytes | None, str]] = {}
_window: dict = {"webgpu": False, "adapter": "", "fallback": True, "seen": 0.0, "session": "", "known": set()}


def on_android() -> bool:
    return os.environ.get("FORMCUT_PLATFORM") == "android"


def status() -> dict:
    """gpu.status's answer on Android: the window's WebGPU adapter, while a window that has one is open."""
    with _lock:
        fresh = time.monotonic() - _window["seen"] < FRESH_SECONDS
        if not (fresh and _window["webgpu"]):
            return {"available": False, "reason": "no window with WebGPU is open"}
        kind = "CPU" if _window["fallback"] else "IntegratedGPU"
        return {"available": True, "adapter": {"device": _window["adapter"], "adapter_type": kind, "backend_type": "WebGPU"}}


class WindowFrame:
    """gpu_frame.PyFrame's interface and semantics, run by the window."""

    def __init__(self, picture_bytes: int, pictures: int):
        self.picture_bytes, self.pictures = max(16, picture_bytes), pictures
        self.sources: list[str] = []
        self.hashes: list[str] = []
        self.steps: list[tuple] = []

    def adapter(self) -> str:
        return f"{_window['adapter'] or 'WebGPU'} (the window's WebGPU)"

    def api(self) -> int:
        from .gpu_frame import API

        return API

    def kernel(self, source: str) -> int:
        if source in self.sources:
            return self.sources.index(source)
        self.sources.append(source)
        self.hashes.append(hashlib.sha256(source.encode()).hexdigest()[:32])
        return len(self.sources) - 1

    def upload(self, picture, width, height, deep, data):
        self.steps.append(("upload", int(picture), int(width), int(height), bool(deep), bytes(data)))

    def step(self, code, src, dst, held, width, height, params, aux=None):
        self.steps.append(
            (
                "pass",
                int(code),
                int(src),
                int(dst),
                int(held),
                int(width),
                int(height),
                [float(v) for v in params],
                None if aux is None else bytes(aux),
            )
        )

    def copy(self, source, target, width, height):
        self.steps.append(("copy", int(source), int(target), int(width), int(height)))

    def clear(self, picture, nbytes):
        self.steps.append(("clear", int(picture), int(nbytes)))

    def timings(self):
        return (0.0, 0.0, 0.0)

    def pass_times(self):
        return []

    def download(self, picture, code, width, height, out_bytes, held=None, params=None):
        self.steps.append(
            (
                "download",
                int(picture),
                int(code),
                int(width),
                int(height),
                int(out_bytes),
                int(picture if held is None else held),
                [float(v) for v in (params or [])],
            )
        )

    def _job(self, unpack_code: int, unpack16_code: int) -> tuple[dict, list[bytes]]:
        blobs: list[bytes] = []

        def blob(data: bytes) -> int:
            blobs.append(data)
            return len(blobs) - 1

        used = {unpack_code, unpack16_code}
        steps = []
        for item in self.steps:
            kind = item[0]
            if kind == "upload":
                _, picture, width, height, deep, data = item
                used.add(unpack16_code if deep else unpack_code)
                steps.append(
                    {
                        "kind": kind,
                        "picture": picture,
                        "width": width,
                        "height": height,
                        "kernel": self.hashes[unpack16_code if deep else unpack_code],
                        "data": blob(data),
                    }
                )
            elif kind == "pass":
                _, code, src, dst, held, width, height, params, aux = item
                used.add(code)
                steps.append(
                    {
                        "kind": kind,
                        "kernel": self.hashes[code],
                        "src": src,
                        "dst": dst,
                        "held": held,
                        "width": width,
                        "height": height,
                        "params": params,
                        "aux": None if aux is None else blob(aux),
                    }
                )
            elif kind == "copy":
                _, source, target, width, height = item
                steps.append({"kind": kind, "source": source, "target": target, "bytes": width * height * 16})
            elif kind == "clear":
                steps.append({"kind": kind, "picture": item[1], "bytes": item[2]})
            else:
                _, picture, code, width, height, out_bytes, held, extra = item
                used.add(code)
                steps.append(
                    {
                        "kind": kind,
                        "picture": picture,
                        "kernel": self.hashes[code],
                        "width": width,
                        "height": height,
                        "bytes": out_bytes,
                        "held": held,
                        "params": extra,
                    }
                )
        known = _window["known"]
        sources = {self.hashes[i]: self.sources[i] for i in used if self.hashes[i] not in known}
        return {"pictureBytes": self.picture_bytes, "pictures": self.pictures, "sources": sources, "steps": steps}, blobs

    def run(self, unpack_code: int, unpack16_code: int) -> bytes:
        steps = self.steps
        if not steps:
            return b""
        try:
            job, blobs = self._job(unpack_code, unpack16_code)
        finally:
            self.steps = []
        answer = ask(job, blobs)
        return answer if any(step["kind"] == "download" for step in job["steps"]) else b""


def ask(job: dict, blobs: list[bytes]) -> bytes:
    """One frame to the window; its readback, or RuntimeError, so the frame takes the CPU path."""
    ident = uuid.uuid4().hex
    entry = {"id": ident, "job": job, "blobs": blobs, "claimed": False}
    with _lock:
        _queue.append(entry)
        _lock.notify_all()
        if not _lock.wait_for(lambda: entry["claimed"] or ident in _answers, CLAIM_SECONDS):
            _queue.remove(entry)
            raise RuntimeError("no window with WebGPU is open to run the frame")
        if not _lock.wait_for(lambda: ident in _answers, FRAME_SECONDS):
            raise RuntimeError("the window did not finish the frame in time")
        data, error = _answers.pop(ident)
        if not error:
            _window["known"].update(job["sources"])
    if error:
        raise RuntimeError(f"the window's WebGPU could not run the frame: {error}")
    return data or b""


class Hello(BaseModel):
    webgpu: bool
    adapter: str = ""
    fallback: bool = False
    session: str = ""


@router.post("/hello")
def hello(body: Hello) -> dict:
    with _lock:
        if body.session != _window["session"]:
            _window["known"] = set()
        _window.update(
            webgpu=body.webgpu, adapter=body.adapter[:120], fallback=body.fallback, session=body.session[:64], seen=time.monotonic()
        )
    return {"android": on_android()}


@router.post("/next")
def next_frame(wait: float = 25.0) -> Response:
    with _lock:
        _window["seen"] = time.monotonic()
        _lock.wait_for(lambda: bool(_queue), max(0.0, min(wait, 25.0)))
        if not _queue:
            return Response(status_code=204)
        entry = _queue.popleft()
        entry["claimed"] = True
        _lock.notify_all()
    offsets, at = [], 0
    for data in entry["blobs"]:
        offsets.append([at, len(data)])
        at += len(data)
    head = json.dumps({"id": entry["id"], **entry["job"], "blobs": offsets}).encode()
    return Response(struct.pack("<I", len(head)) + head + b"".join(entry["blobs"]), media_type="application/octet-stream")


@router.post("/{job_id}")
async def answer(job_id: str, request: Request, error: str = "") -> dict:
    data = await request.body()
    with _lock:
        _answers[job_id] = (None if error else data, error[:300])
        _lock.notify_all()
    return {"ok": True}
