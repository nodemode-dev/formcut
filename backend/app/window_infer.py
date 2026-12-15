"""Model runs the window does for the engine on Android (C5, lesson 8c).

ONNX Runtime has no Android build for Python, so on Android the stand-in `onnxruntime` (backend/android_shims) hands
each session's work here: the engine keeps every step before and after the model (resizing, mattes, masks, jobs), and
the window runs the same .onnx file with onnxruntime-web (MIT), on WebGPU where the WebView offers it, else
WebAssembly. The window long-polls POST /api/infer/next, fetches the model from GET /api/infer/model/<key>, and posts
its answer to /api/infer/<id>. Both POST routes need the window key; on the desktop nothing calls this module.
"""

from __future__ import annotations

import base64
import collections
import hashlib
import threading
import uuid
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

router = APIRouter(prefix="/api/infer", tags=["infer"])

CLAIM_SECONDS = 20.0
_lock = threading.Condition()
_queue: collections.deque = collections.deque()
_answers: dict[str, dict] = {}
_models: dict[str, Path] = {}


def model_key(path: str | Path) -> str:
    resolved = Path(path).resolve()
    key = hashlib.sha256(str(resolved).encode()).hexdigest()[:24]
    _models[key] = resolved
    return key


def _tensor(array) -> dict:
    data = np.ascontiguousarray(array)
    return {"dtype": str(data.dtype), "shape": list(data.shape), "data": base64.b64encode(data.tobytes()).decode("ascii")}


def _array(told: dict) -> np.ndarray:
    raw = base64.b64decode(told["data"])
    dtype = {"float": "float32", "bool": "bool"}.get(told["dtype"], told["dtype"])
    return np.frombuffer(raw, dtype=np.dtype(dtype)).reshape(told["shape"]).copy()


def ask(kind: str, key: str, feeds: dict | None = None, outputs: list | None = None, limit: float = 900.0) -> dict:
    """One request to the window; its answer, or RuntimeError with the window's reason or the wait's."""
    job = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "model": key,
        "feeds": {n: _tensor(v) for n, v in (feeds or {}).items()},
        "outputs": outputs,
    }
    with _lock:
        _queue.append(job)
        _lock.notify_all()
        if not _lock.wait_for(lambda: job["id"] in _answers or job.get("claimed"), CLAIM_SECONDS):
            _queue.remove(job)
            raise RuntimeError("the formcut window is not open, and on Android it runs the models")
        if not _lock.wait_for(lambda: job["id"] in _answers, limit):
            raise RuntimeError("the window did not finish the model run in time")
        answer = _answers.pop(job["id"])
    if answer.get("error"):
        raise RuntimeError(f"the window could not run the model: {answer['error']}")
    return answer


def run(key: str, feeds: dict, outputs: list | None) -> dict[str, np.ndarray]:
    told = ask("run", key, feeds, outputs)
    return {name: _array(value) for name, value in (told.get("outputs") or {}).items()}


@router.post("/next")
def next_job(wait: float = 25.0) -> dict:
    with _lock:
        _lock.wait_for(lambda: bool(_queue), max(0.0, min(wait, 25.0)))
        if not _queue:
            return {"job": None}
        job = _queue.popleft()
        job["claimed"] = True
        _lock.notify_all()
        return {"job": {name: value for name, value in job.items() if name != "claimed"}}


class Answer(BaseModel):
    outputs: dict[str, dict] | None = None
    names: list[dict] | None = None
    error: str = ""


@router.post("/{job_id}")
def answer(job_id: str, body: Answer) -> dict:
    with _lock:
        _answers[job_id] = body.model_dump()
        _lock.notify_all()
    return {"ok": True}


@router.get("/model/{key}")
def model_file(key: str) -> FileResponse:
    path = _models.get(key)
    if path is None or not path.is_file():
        raise HTTPException(404, "no such model")
    return FileResponse(path, media_type="application/octet-stream")
