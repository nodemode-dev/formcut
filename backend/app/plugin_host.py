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
# what the scan cache's entries were described by; a different value describes every file again
SCANNER = "2.36.0"
LOG = DATA_DIR / "plugins" / "host.log"
BLOCK = 4096
CHUNK = 16384
FORMATS = ("clap", "vst3", "lv2", "ofx", "au")
# 2.33.0: AudioUnits have no file of their own; this stands in their entries' path, and the folders date the scan
AU_KEY = "audiounit"
AU_FOLDERS = (
    Path.home() / "Library/Audio/Plug-Ins/Components",
    Path("/Library/Audio/Plug-Ins/Components"),
    Path("/System/Library/Components"),
)


def _au_stamp() -> float:
    """When an AudioUnit was last installed or removed: the newest time of the component folders themselves."""
    return max([folder.stat().st_mtime for folder in AU_FOLDERS if folder.is_dir()], default=0.0)


# 2.32.0: OFX image effects work on pictures, the rest on sound
VIDEO_FORMATS = ("ofx",)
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


LIBRARY_VARS = ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH")
TOOLKIT_VARS = (
    "GTK_PATH",
    "GTK_EXE_PREFIX",
    "GTK_DATA_PREFIX",
    "GTK_IM_MODULE_FILE",
    "GDK_PIXBUF_MODULE_FILE",
    "GDK_PIXBUF_MODULEDIR",
    "GIO_MODULE_DIR",
    "GIO_EXTRA_MODULES",
    "QT_PLUGIN_PATH",
    "QT_QPA_PLATFORM_PLUGIN_PATH",
    "GST_PLUGIN_SYSTEM_PATH",
    "GST_PLUGIN_SYSTEM_PATH_1_0",
    "GST_PLUGIN_PATH",
    "FONTCONFIG_FILE",
    "FONTCONFIG_PATH",
    "PYTHONHOME",
    "PYTHONPATH",
)


def host_env(base: dict | None = None) -> dict:
    """2.36.0: the environment the plugin host starts in. A plugin loads the system's libraries (libstdc++, libGL,
    libX11, cairo, GTK); a frozen engine runs with PyInstaller's library path, OpenCV adds its own folder, and an AppImage
    points GTK and Qt at its own modules. Inherited, those made plugin windows open empty or not at all and OFX effects
    fail their scan. The library path is put back as the system had it, and toolkit paths into the app's folders go."""
    env = dict(os.environ if base is None else base)
    frozen = getattr(sys, "frozen", False) or bool(env.get("_MEIPASS2"))
    own = [p for p in (getattr(sys, "_MEIPASS", None), env.get("APPDIR")) if p]
    for name in LIBRARY_VARS:
        original = env.pop(name + "_ORIG", None)
        if original is not None:
            env[name] = original
        elif frozen:
            env.pop(name, None)
        kept = [
            part
            for part in env.get(name, "").split(os.pathsep)
            if part and "cv2" not in Path(part).parts and not any(part.startswith(root) for root in own)
        ]
        if kept:
            env[name] = os.pathsep.join(kept)
        else:
            env.pop(name, None)
    for name in TOOLKIT_VARS:
        value = env.get(name, "")
        if value and ((frozen and name.startswith("PYTHON")) or any(root in value for root in own)):
            env.pop(name, None)
    return env


def plugin_dirs() -> list[Path]:
    """The standard CLAP, VST3, LV2 and OFX folders of this platform, those in LV2_PATH and OFX_PLUGIN_PATH, and any in
    FORMCUT_PLUGIN_PATH."""
    home = Path.home()
    if sys.platform == "darwin":
        dirs = [home / "Library/Audio/Plug-Ins/CLAP", Path("/Library/Audio/Plug-Ins/CLAP")]
        dirs += [home / "Library/Audio/Plug-Ins/VST3", Path("/Library/Audio/Plug-Ins/VST3")]
        dirs += [home / "Library/Audio/Plug-Ins/LV2", Path("/Library/Audio/Plug-Ins/LV2"), Path("/Library/OFX/Plugins")]
    elif sys.platform == "win32":
        common = Path(os.environ.get("COMMONPROGRAMFILES", r"C:\Program Files\Common Files"))
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        roaming = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
        dirs = [common / "CLAP", local / "Programs/Common/CLAP", common / "VST3", local / "Programs/Common/VST3"]
        dirs += [roaming / "LV2", common / "LV2", common / "OFX/Plugins"]
    else:
        dirs = [home / ".clap", Path("/usr/lib/clap"), Path("/usr/local/lib/clap")]
        dirs += [home / ".vst3", Path("/usr/lib/vst3"), Path("/usr/local/lib/vst3")]
        dirs += [home / ".lv2", Path("/usr/lib/lv2"), Path("/usr/local/lib/lv2"), Path("/usr/OFX/Plugins")]
    named = [os.environ.get(key, "") for key in ("FORMCUT_PLUGIN_PATH", "LV2_PATH", "OFX_PLUGIN_PATH")]
    extra = [Path(p) for value in named for p in value.split(os.pathsep) if p]
    added = [Path(p) for paths in user_folders().values() for p in paths]
    return added + extra + dirs


FOLDERS = DATA_DIR / "plugins" / "folders.json"
FOLDER_FORMATS = ("vst3", "clap", "lv2", "ofx")


def user_folders() -> dict[str, list[str]]:
    """The plugin folders added in Settings (2.34.0), by format; they are scanned before the standard ones."""
    try:
        saved = json.loads(FOLDERS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {f: [p for p in saved.get(f, []) if isinstance(p, str)] for f in FOLDER_FORMATS}


def _save_folders(folders: dict[str, list[str]]) -> None:
    FOLDERS.parent.mkdir(parents=True, exist_ok=True)
    staged = FOLDERS.with_suffix(".tmp")
    staged.write_text(json.dumps(folders, indent=1), encoding="utf-8")
    staged.replace(FOLDERS)


def folder_listing() -> dict:
    """Each format's folders: those added in Settings, and the standard ones this platform looks in."""
    added = user_folders()
    mine = {p for paths in added.values() for p in paths}
    standard: dict[str, list[dict]] = {f: [] for f in FOLDER_FORMATS}
    for folder in plugin_dirs():
        if str(folder) in mine:
            continue
        name = str(folder).lower()
        fmt = next((f for f in FOLDER_FORMATS if f in name), "vst3" if "vst" in name else None)
        if fmt:
            standard[fmt].append({"path": str(folder), "exists": folder.is_dir()})
    return {
        "added": {f: [{"path": p, "exists": Path(p).is_dir()} for p in paths] for f, paths in added.items()},
        "standard": standard,
    }


def _bundle(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith((".clap", ".vst3", ".lv2", ".ofx.bundle"))


def candidates() -> list[Path]:
    """Every .clap, .vst3, .lv2 and .ofx.bundle under the plugin folders, a bundle counted once and not looked into."""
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
                if _bundle(child):
                    if child not in found:
                        found.append(child)
                elif child.is_dir() and depth < 3:
                    stack.append((child, depth + 1))
    return found


def _stamp(path: Path) -> float:
    """When the plugin last changed: a bundle folder by the newest file in it, since editing a file inside leaves the
    folder's own time as it was."""
    try:
        if not path.is_dir():
            return path.stat().st_mtime
        inside = [p.stat().st_mtime for p in path.rglob("*") if p.is_file()][:2000]
        return max([path.stat().st_mtime, *inside])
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
        "kind": "video" if record["format"] in VIDEO_FORMATS else "audio",
        # 2.36.0: why the scan found it unusable, when it did (an OFX effect with no filter context, an LV2 feature)
        "reason": str(record.get("problem") or ", ".join(map(str, record.get("unsupported") or [])))[:300],
    }


def scan(force: bool = False, timeout: float = 30) -> dict:
    """Describe every plugin file, each in a host of its own, reusing what an unchanged file said last time."""
    binary = host_binary()
    if binary is None:
        return {"plugins": [], "skipped": [], "host": False}
    with _lock:
        cache = {} if force else _read_cache()
        fresh: dict = {}
        jobs = [(str(path), _stamp(path), ["--scan", str(path)]) for path in candidates()]
        if sys.platform == "darwin":
            # 2.33.0: AudioUnits are components the system registers, listed in one pass rather than file by file
            jobs.append((AU_KEY, _au_stamp(), ["--scan-au"]))
        env = host_env()
        for key, stamp, arguments in jobs:
            known = cache.get(key)
            # 2.36.0: a file is described again when an older scanner described it, so a failure that the scanner's
            # own environment caused is not kept until the plugin's file changes
            if known and known.get("mtime") == stamp and known.get("scanner") == SCANNER:
                fresh[key] = known
                continue
            try:
                done = subprocess.run([str(binary), *arguments], capture_output=True, timeout=timeout, check=False, env=env)
                described = json.loads(done.stdout.decode(errors="replace").strip().splitlines()[-1] or "{}")
                error = described.get("error")
                if not described.get("plugins") and not error and done.returncode:
                    error = (done.stderr.decode(errors="replace").strip().splitlines() or ["crashed while being scanned"])[-1][:300]
                fresh[key] = {"mtime": stamp, "plugins": described.get("plugins", []), "error": error, "scanner": SCANNER}
            except subprocess.TimeoutExpired:
                fresh[key] = {"mtime": stamp, "plugins": [], "error": "did not answer while being scanned", "scanner": SCANNER}
            except (OSError, ValueError, IndexError):
                fresh[key] = {"mtime": stamp, "plugins": [], "error": "crashed while being scanned", "scanner": SCANNER}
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
        raise ValueError("A plugin is CLAP, VST3, LV2 or OFX")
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
        # 2.36.0: what a plugin prints goes to plugins/host.log, so a window that opens empty or fails says why there
        try:
            LOG.parent.mkdir(parents=True, exist_ok=True)
            if LOG.is_file() and LOG.stat().st_size > 1024 * 1024:
                LOG.replace(LOG.with_suffix(".old.log"))
            errors = open(LOG, "ab")  # noqa: SIM115
        except OSError:
            errors = subprocess.DEVNULL
        try:
            self.process = subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, env=host_env())
        finally:
            if errors is not subprocess.DEVNULL:
                errors.close()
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


def _load_header(slot: str, plugin: dict, rate: int, size: tuple[int, int] = (1920, 1080)) -> dict:
    return {
        "op": "load",
        "slot": slot,
        "format": plugin["format"],
        "path": plugin["path"],
        "uid": plugin["uid"],
        "rate": rate,
        "block": BLOCK,
        # an image effect is told the size of the picture at full resolution, which normalised settings are shares of
        "width": size[0],
        "height": size[1],
        "state": plugin.get("state", ""),
        "params": {str(k): float(v) for k, v in (plugin.get("params") or {}).items()},
    }


FRAMES = DATA_DIR / "plugins" / f"frames-{os.getpid()}.bin"
EFFECT_SLOTS = 8
_frame_lock = threading.Lock()
_effects: dict[str, str] = {}
_effects_host: list = [None]


def render_frame(image: np.ndarray, entry: dict, time_at: float) -> np.ndarray:
    """2.32.0: a picture through an OFX image effect. `image` is straight RGB or RGBA floats from 0 to 1, top row first;
    the result has its shape. The frame goes to the host through a mapped file and comes back the same way. An effect is
    loaded once per plugin, settings and full size, and kept for the next frames."""
    plugin = entry.get("plugin") or {}
    name = plugin.get("name") or plugin.get("uid") or "an effect"
    if not Path(str(plugin.get("path", ""))).exists():
        _problems[entry.get("id", "")] = "not installed here"
        raise PluginOffline(f"{name} is not installed here")
    height, width = image.shape[:2]
    scale = max(0.01, min(1.0, float(entry.get("scale") or 1.0)))
    full = (max(1, round(width / scale)), max(1, round(height / scale)))
    key = json.dumps({k: plugin.get(k) for k in ("path", "uid", "state", "params")} | {"size": full}, sort_keys=True)
    with _frame_lock:
        host = render_host()
        if _effects_host[0] is not host:
            _effects.clear()
            _effects_host[0] = host
        try:
            slot = _effects.pop(key, None)
            if slot is None:
                slot = uuid.uuid4().hex
                loaded, _ = host.request(_load_header(slot, plugin, 48000, full))
                if not loaded.get("ok"):
                    _problems[entry.get("id", "")] = str(loaded.get("error"))
                    raise PluginOffline(f"{name}: {loaded.get('error')}")
            _effects[key] = slot
            while len(_effects) > EFFECT_SLOTS:
                old = next(iter(_effects))
                host.request({"op": "unload", "slot": _effects.pop(old)})
            rgba = np.empty((height, width, 4), np.float32)
            rgba[..., : image.shape[2]] = image[..., :4]
            if image.shape[2] < 4:
                rgba[..., 3] = 1.0
            size = rgba.nbytes * 2
            FRAMES.parent.mkdir(parents=True, exist_ok=True)
            with open(FRAMES, "a+b") as handle:
                if os.fstat(handle.fileno()).st_size < size:
                    handle.truncate(size)
            shared = np.memmap(FRAMES, np.float32, "r+", shape=(2, height, width, 4))
            # both sides map the same pages, so nothing is written back to the disk between them
            shared[0] = rgba
            done, _ = host.request(
                {"op": "render", "slot": slot, "path": str(FRAMES), "width": width, "height": height, "time": time_at, "scale": scale}
            )
            if not done.get("ok"):
                _problems[entry.get("id", "")] = str(done.get("error"))
                raise PluginOffline(f"{name}: {done.get('error')}")
            out = np.array(shared[1][..., : image.shape[2]])
            del shared
        except PluginOffline as offline:
            if "stopped" in str(offline):
                _problems[entry.get("id", "")] = "its host stopped while it drew"
                _effects.clear()
            raise
    _problems.pop(entry.get("id", ""), None)
    return out


def process(samples: np.ndarray, entry: dict, rate: int, cancelled=lambda: False) -> np.ndarray:
    """A stereo buffer through one plugin, start to end, its latency taken out so it lines up with the rest."""
    plugin = entry.get("plugin") or {}
    name = plugin.get("name") or plugin.get("uid") or "a plugin"
    # an AudioUnit has no file to look for: the host asks the system for it, and says when it is not there
    if plugin.get("format") != "au" and not Path(str(plugin.get("path", ""))).exists():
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
    # 2.36.0: a cache an older scanner wrote is brought up to date on first ask (files it described unchanged under
    # this scanner are reused), so a plugin that failed under the old environment is not left failed until Rescan
    cache = _read_cache() if CACHE.exists() else None
    if cache is None or (host_binary() is not None and any(item.get("scanner") != SCANNER for item in cache.values())):
        return scan()
    return listing(cache)


@router.post("/scan")
def rescan(body: dict | None = None) -> dict:
    return scan(force=bool((body or {}).get("force")))


def _folder_body(body: dict | None) -> tuple[str, str]:
    fmt, path = (body or {}).get("format"), (body or {}).get("path")
    if fmt not in FOLDER_FORMATS:
        raise HTTPException(422, "A plugin folder is for VST3, CLAP, LV2 or OFX")
    if not isinstance(path, str) or not path.strip() or len(path) > 4096:
        raise HTTPException(422, "A plugin folder needs its path")
    return fmt, str(Path(path.strip()).expanduser())


@router.get("/folders")
def folders_route() -> dict:
    return folder_listing()


@router.post("/folders")
def add_folder(body: dict) -> dict:
    """A folder added to a format's list, kept in the data folder, and the plugins scanned again."""
    fmt, path = _folder_body(body)
    if not Path(path).is_absolute() or not Path(path).is_dir():
        raise HTTPException(422, f"{path} is not a folder on this computer")
    folders = user_folders()
    if path not in folders[fmt]:
        folders[fmt].append(path)
        _save_folders(folders)
    return {**folder_listing(), "plugins": scan()}


@router.post("/folders/remove")
def remove_folder(body: dict) -> dict:
    fmt, path = _folder_body(body)
    folders = user_folders()
    folders[fmt] = [p for p in folders[fmt] if p != path]
    _save_folders(folders)
    return {**folder_listing(), "plugins": scan()}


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
