"""2.31.0: CLAP and VST3 audio effects, run by formcut-plughost, a process of its own beside the engine.

A plugin is third-party native code: it can crash, hang or leak. The engine never loads one itself. It scans each
plugin file in a short-lived host (`--scan`), so a plugin that crashes while being described is marked and skipped;
renders a plugin in a host it keeps for that work, restarting it when it dies, so a crash costs that one insert
(played dry, with a notice) and not the render; and opens a plugin's own editor in a host of its own (`--editor`), so
a crashing editor closes its window and nothing else.

A plugin effect is an audio effect entry like any other, on a clip's `audioEffects` or a mixer strip's `inserts`:
`{"id": "plugin:<format>:<uid>", "amount", "plugin": {"format", "path", "uid", "name", "state", "params"}}`. `state`
is the plugin's own saved state (base64) and `params` its parameter values by id, so a project carries what each
plugin needs to sound the same on another computer that has it installed.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import struct
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException

from .paths import DATA_DIR

router = APIRouter(prefix="/api/plugins", tags=["plugins"])
NAME = "formcut-plughost" + (".exe" if sys.platform == "win32" else "")
CACHE = DATA_DIR / "plugins" / "scan.json"
BLOCK = 4096
CHUNK = 16384
FORMATS = ("clap", "vst3")
_lock = threading.Lock()
_problems: dict[str, str] = {}


class PluginOffline(Exception):
    """A plugin that could not be run: not installed here, refused to load, or its host went down."""


def host_binary() -> Path | None:
    """The plugin host: named by FORMCUT_PLUGHOST, inside the frozen engine, beside it, or a build in the checkout."""
    named = os.environ.get("FORMCUT_PLUGHOST")
    if named:
        return Path(named) if Path(named).is_file() else None
    places = []
    if getattr(sys, "_MEIPASS", None):
        places.append(Path(sys._MEIPASS) / NAME)
    places.append(Path(sys.executable).resolve().parent / NAME)
    native = Path(__file__).resolve().parents[1] / "native" / "target"
    places += [native / "release" / NAME, native / "debug" / NAME]
    return next((place for place in places if place.is_file()), None)


def plugin_dirs() -> list[Path]:
    """The standard CLAP and VST3 folders of this platform, and any in FORMCUT_PLUGIN_PATH."""
    home = Path.home()
    if sys.platform == "darwin":
        dirs = [home / "Library/Audio/Plug-Ins/CLAP", Path("/Library/Audio/Plug-Ins/CLAP")]
        dirs += [home / "Library/Audio/Plug-Ins/VST3", Path("/Library/Audio/Plug-Ins/VST3")]
    elif sys.platform == "win32":
        common = Path(os.environ.get("COMMONPROGRAMFILES", r"C:\Program Files\Common Files"))
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        dirs = [common / "CLAP", local / "Programs/Common/CLAP", common / "VST3", local / "Programs/Common/VST3"]
    else:
        dirs = [home / ".clap", Path("/usr/lib/clap"), Path("/usr/local/lib/clap")]
        dirs += [home / ".vst3", Path("/usr/lib/vst3"), Path("/usr/local/lib/vst3")]
    extra = [Path(p) for p in os.environ.get("FORMCUT_PLUGIN_PATH", "").split(os.pathsep) if p]
    return extra + dirs


def candidates() -> list[Path]:
    """Every .clap and .vst3 under the plugin folders, a bundle counted once and not looked into."""
    found: list[Path] = []
    for root in plugin_dirs():
        if not root.is_dir():
            continue
        stack = [(root, 0)]
        while stack:
            folder, depth = stack.pop()
            try:
                children = sorted(folder.iterdir())
            except OSError:
                continue
            for child in children:
                if child.suffix.lower() in (".clap", ".vst3"):
                    found.append(child)
                elif child.is_dir() and depth < 3:
                    stack.append((child, depth + 1))
    return found


def _stamp(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _read_cache() -> dict:
    try:
        return json.loads(CACHE.read_text())
    except (OSError, ValueError):
        return {}


def _entry(record: dict) -> dict:
    return {
        "id": f"plugin:{record['format']}:{record['uid']}",
        "format": record["format"],
        "uid": record["uid"],
        "path": record["path"],
        "name": record.get("name") or record["uid"],
        "vendor": record.get("vendor", ""),
        "version": record.get("version", ""),
        "effect": bool(record.get("effect", True)),
    }


def scan(force: bool = False, timeout: float = 30) -> dict:
    """Describe every plugin file, each in a host of its own, reusing what an unchanged file said last time."""
    binary = host_binary()
    if binary is None:
        return {"plugins": [], "skipped": [], "host": False}
    with _lock:
        cache = {} if force else _read_cache()
        fresh: dict = {}
        for path in candidates():
            key, stamp = str(path), _stamp(path)
            known = cache.get(key)
            if known and known.get("mtime") == stamp:
                fresh[key] = known
                continue
            try:
                done = subprocess.run([str(binary), "--scan", key], capture_output=True, timeout=timeout, check=False)
                described = json.loads(done.stdout.decode(errors="replace").strip().splitlines()[-1] or "{}")
                fresh[key] = {"mtime": stamp, "plugins": described.get("plugins", []), "error": described.get("error")}
            except subprocess.TimeoutExpired:
                fresh[key] = {"mtime": stamp, "plugins": [], "error": "did not answer while being scanned"}
            except (OSError, ValueError, IndexError):
                fresh[key] = {"mtime": stamp, "plugins": [], "error": "crashed while being scanned"}
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        staged = CACHE.with_suffix(".tmp")
        staged.write_text(json.dumps(fresh, indent=1))
        staged.replace(CACHE)
    return listing(fresh)


def listing(cache: dict | None = None) -> dict:
    """The plugins the last scan found, effects first, and the files it could not use."""
    cache = _read_cache() if cache is None else cache
    plugins = [_entry(record) for item in cache.values() for record in item.get("plugins", [])]
    plugins.sort(key=lambda p: (not p["effect"], p["name"].lower()))
    for plugin in plugins:
        if plugin["id"] in _problems:
            plugin["problem"] = _problems[plugin["id"]]
    skipped = [{"path": path, "reason": item["error"]} for path, item in cache.items() if item.get("error")]
    return {"plugins": plugins, "skipped": skipped, "host": host_binary() is not None}


def find(plugin_id: str) -> dict | None:
    return next((p for p in listing()["plugins"] if p["id"] == plugin_id), None)


def offline_in(entries: list | None) -> bool:
    """Whether a plugin among these effects played dry last time it ran, so what it made is not kept."""
    return any(isinstance(e, dict) and e.get("id") in _problems for e in entries or [])


def check_entry(entry: dict) -> None:
    """A plugin effect entry held to its shape: a known format, its file and class, its state and parameter values."""
    plugin = entry.get("plugin")
    if not isinstance(plugin, dict):
        raise ValueError("A plugin effect needs its plugin")
    if plugin.get("format") not in FORMATS:
        raise ValueError("A plugin is CLAP or VST3")
    for key, limit in (("path", 4096), ("uid", 256), ("name", 200)):
        if not isinstance(plugin.get(key, ""), str) or len(plugin.get(key, "")) > limit:
            raise ValueError(f"A plugin's {key} is text of at most {limit} characters")
    if not plugin.get("path") or not plugin.get("uid"):
        raise ValueError("A plugin effect names its file and its class")
    if entry.get("id") != f"plugin:{plugin['format']}:{plugin['uid']}":
        raise ValueError("A plugin effect's id is plugin:<format>:<uid>")
    state = plugin.get("state", "")
    if not isinstance(state, str) or len(state) > 16 * 1024 * 1024:
        raise ValueError("A plugin's state is base64 text of at most 16 MB")
    params = plugin.get("params") or {}
    if not isinstance(params, dict) or len(params) > 4096:
        raise ValueError("A plugin's parameters are an object of at most 4096 values")
    for key, value in params.items():
        if not str(key).isdigit() or not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("A plugin's parameter values are numbers by parameter id")


class Host:
    """One plugin host process and its pipes. Requests are framed (proto.rs): a length and JSON, a length and bytes."""

    def __init__(self, editor: bool = False):
        binary = host_binary()
        if binary is None:
            raise PluginOffline("the plugin host is not installed with this engine")
        arguments = [str(binary)] + (["--editor"] if editor else [])
        self.process = subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.lock = threading.Lock()

    def alive(self) -> bool:
        return self.process.poll() is None

    def _read(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            chunk = self.process.stdout.read(size - len(data))
            if not chunk:
                raise PluginOffline("the plugin host stopped")
            data += chunk
        return data

    def request(self, header: dict, payload: bytes = b"") -> tuple[dict, bytes]:
        with self.lock:
            if not self.alive():
                raise PluginOffline("the plugin host stopped")
            body = json.dumps(header).encode()
            try:
                self.process.stdin.write(struct.pack("<I", len(body)) + body + struct.pack("<I", len(payload)) + payload)
                self.process.stdin.flush()
                head = self._read(struct.unpack("<I", self._read(4))[0])
                data = self._read(struct.unpack("<I", self._read(4))[0])
            except (OSError, struct.error) as error:
                raise PluginOffline("the plugin host stopped") from error
            return json.loads(head), data

    def close(self) -> None:
        try:
            if self.alive():
                self.process.stdin.close()
                self.process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if self.alive():
            self.process.kill()


_render: Host | None = None
_render_lock = threading.Lock()


def render_host() -> Host:
    """The host renders run plugins in, started on first use and again after it goes down."""
    global _render
    with _render_lock:
        if _render is None or not _render.alive():
            _render = Host()
        return _render


def _load_header(slot: str, plugin: dict, rate: int) -> dict:
    return {
        "op": "load",
        "slot": slot,
        "format": plugin["format"],
        "path": plugin["path"],
        "uid": plugin["uid"],
        "rate": rate,
        "block": BLOCK,
        "state": plugin.get("state", ""),
        "params": {str(k): float(v) for k, v in (plugin.get("params") or {}).items()},
    }


def process(samples: np.ndarray, entry: dict, rate: int, cancelled=lambda: False) -> np.ndarray:
    """A stereo buffer through one plugin, start to end, its latency taken out so it lines up with the rest."""
    plugin = entry.get("plugin") or {}
    name = plugin.get("name") or plugin.get("uid") or "a plugin"
    if not Path(str(plugin.get("path", ""))).exists():
        _problems[entry.get("id", "")] = "not installed here"
        raise PluginOffline(f"{name} is not installed here")
    host = render_host()
    slot = uuid.uuid4().hex
    try:
        loaded, _ = host.request(_load_header(slot, plugin, rate))
        if not loaded.get("ok"):
            _problems[entry.get("id", "")] = str(loaded.get("error"))
            raise PluginOffline(f"{name}: {loaded.get('error')}")
        latency = int(loaded.get("latency") or 0)
        frames = len(samples)
        padded = np.concatenate([samples.astype("<f4"), np.zeros((latency, 2), "<f4")]) if latency else samples.astype("<f4")
        out = np.empty_like(padded)
        for start in range(0, len(padded), CHUNK):
            if cancelled():
                raise InterruptedError("cancelled")
            block = np.ascontiguousarray(padded[start : start + CHUNK])
            reply, data = host.request({"op": "process", "slot": slot}, block.tobytes())
            if not reply.get("ok"):
                raise PluginOffline(f"{name}: {reply.get('error')}")
            out[start : start + len(block)] = np.frombuffer(data, "<f4").reshape(-1, 2)
        _problems.pop(entry.get("id", ""), None)
        return out[latency : latency + frames]
    except PluginOffline as offline:
        if "stopped" in str(offline):
            _problems[entry.get("id", "")] = "its host stopped while it played"
            raise PluginOffline(f"{name} stopped its host; it plays dry") from offline
        raise
    finally:
        try:
            if host.alive():
                host.request({"op": "unload", "slot": slot})
        except PluginOffline:
            pass


def describe(entry: dict) -> dict:
    """A plugin's name, parameters and latency, loaded with the entry's state and values."""
    plugin = entry.get("plugin") or {}
    host = render_host()
    slot = uuid.uuid4().hex
    try:
        loaded, _ = host.request(_load_header(slot, plugin, 48000))
        if not loaded.get("ok"):
            raise PluginOffline(str(loaded.get("error")))
        return {"name": loaded.get("name"), "params": loaded.get("params", []), "latency": loaded.get("latency", 0)}
    finally:
        with contextlib.suppress(PluginOffline):
            host.request({"op": "unload", "slot": slot})


class EditorSession:
    """A plugin's own editor, open in a host of its own; its state is read back when asked and when it closes."""

    def __init__(self, entry: dict):
        self.host = Host(editor=True)
        self.slot = "editor"
        self.started = time.time()
        plugin = entry.get("plugin") or {}
        loaded, _ = self.host.request(_load_header(self.slot, plugin, 48000))
        if not loaded.get("ok"):
            self.host.close()
            raise PluginOffline(str(loaded.get("error")))
        opened, _ = self.host.request({"op": "editor", "slot": self.slot})
        if not opened.get("ok"):
            self.host.close()
            raise PluginOffline(str(opened.get("error")))
        self.size = (opened.get("width"), opened.get("height"))

    def status(self) -> dict:
        if not self.host.alive():
            return {"open": False, "crashed": True}
        state, _ = self.host.request({"op": "editor_state", "slot": self.slot})
        saved, _ = self.host.request({"op": "state", "slot": self.slot})
        params, _ = self.host.request({"op": "params", "slot": self.slot})
        values = {str(p["id"]): p["value"] for p in params.get("params", [])}
        return {"open": bool(state.get("open")), "state": saved.get("state", ""), "params": values}

    def close(self) -> dict:
        result = self.status() if self.host.alive() else {"open": False, "crashed": True}
        self.host.close()
        return result


_editors: dict[str, EditorSession] = {}


def _audio_rate() -> int:
    from .audio_render import RATE

    return RATE


@router.get("")
def list_plugins() -> dict:
    return listing() if CACHE.exists() else scan()


@router.post("/scan")
def rescan(body: dict | None = None) -> dict:
    return scan(force=bool((body or {}).get("force")))


@router.post("/describe")
def describe_route(body: dict) -> dict:
    try:
        check_entry(body)
        return describe(body)
    except (ValueError, PluginOffline) as error:
        raise HTTPException(422, str(error)) from error


@router.post("/editor", status_code=201)
def open_editor(body: dict) -> dict:
    try:
        check_entry(body)
        session = EditorSession(body)
    except (ValueError, PluginOffline) as error:
        raise HTTPException(422, str(error)) from error
    key = uuid.uuid4().hex
    _editors[key] = session
    return {"session": key, "width": session.size[0], "height": session.size[1]}


@router.get("/editor/{key}")
def editor_status(key: str) -> dict:
    session = _editors.get(key)
    if session is None:
        raise HTTPException(404, "No such editor")
    try:
        result = session.status()
    except PluginOffline:
        result = {"open": False, "crashed": True}
    if not result.get("open"):
        session.host.close()
        _editors.pop(key, None)
    return result


@router.delete("/editor/{key}")
def close_editor(key: str) -> dict:
    session = _editors.pop(key, None)
    if session is None:
        raise HTTPException(404, "No such editor")
    return session.close()


def encode(state: bytes) -> str:
    return base64.b64encode(state).decode()
