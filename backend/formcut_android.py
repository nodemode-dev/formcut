"""formcut's engine inside the Android app, started by Chaquopy from android/.../Engine.kt (CONTRACTS.md C5).

The same FastAPI engine as the desktop's, on 127.0.0.1 at a free port, with the app's private storage as its data
folder. The Android Keystore's data key opens the key store (form_secrets); without it the engine does not start.
FFmpeg and ffprobe ship in the APK as libffmpeg.so and libffprobe.so in nativeLibraryDir, beside every FFmpeg library;
they are linked under their plain names in files/bin, the only folder on PATH, and run from there. Nothing that is
downloaded is ever run. OpenCV and ONNX Runtime have no Android build: android_shims answers OpenCV in numpy and
Pillow and hands model runs to the window (onnxruntime-web).
"""

import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path

START_LIMIT = 90.0
PROGRAMS = {"ffmpeg": "libffmpeg.so", "ffprobe": "libffprobe.so"}
_HELD: dict = {}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _programs(home: Path, native: str) -> Path:
    """files/bin with ffmpeg and ffprobe linked to the APK's own copies; a program the build does not carry is left out."""
    folder = home / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    for name, library in PROGRAMS.items():
        link, target = folder / name, Path(native) / library
        if link.is_symlink() or link.exists():
            link.unlink()
        if target.is_file():
            link.symlink_to(target)
    return folder


def _environment(home: str, dist: str, notices: str, native: str, port: int) -> Path:
    root = Path(home)
    data = root / "Formcut"
    shims = Path(__file__).resolve().parent / "android_shims"
    if str(shims) not in sys.path:
        sys.path.insert(0, str(shims))
    programs = _programs(root, native)
    os.environ.update({
        "HOME": home,
        "FORMCUT_DATA_DIR": str(data),
        "FORMCUT_MODELS_DIR": str(data / "models"),
        "FORMCUT_PORT": str(port),
        "FORMCUT_PLATFORM": "android",
        "FORMCUT_WINDOW_KEY_STDOUT": "1",
        "FORMCUT_FFMPEG_DIR": str(programs),
        "FORMCUT_FFMPEG_AUTO": "0",
        "FORMCUT_MODELS_AUTO": "0",
        "FORMCUT_NO_BROWSER": "1",
        "PATH": os.pathsep.join([str(programs), "/system/bin"]),
        "LD_LIBRARY_PATH": native,
    })
    if dist and os.path.isfile(os.path.join(dist, "index.html")):
        os.environ["FORMCUT_DIST"] = dist
    if notices and os.path.isfile(notices):
        os.environ["FORMCUT_NOTICES"] = notices
    return data


def start(home: str, dist: str, notices: str, native: str, key: bytes) -> str:
    """Serve the engine; the answer is its address and the window key, one per line."""
    if _HELD.get("address"):
        return _HELD["address"]
    here = Path(__file__).resolve().parent
    port = _free_port()
    dist = dist or str(here / "formcut_dist")
    data = _environment(home, dist, notices or str(Path(dist) / "THIRD-PARTY-NOTICES.txt"), native, port)
    if not key or len(bytes(key)) != 32:
        raise RuntimeError("formcut for Android was started without the key that opens its saved keys")

    import uvicorn
    from app import keys, window_key

    keys.use_android_key(bytes(key))
    from app.main import app

    log = logging.getLogger("formcut")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, loop="asyncio", http="h11", ws="wsproto",
                                           lifespan="on", log_level="info", access_log=False))
    failure: list[BaseException] = []

    def serve() -> None:
        try:
            server.run()
        except BaseException as err:
            failure.append(err)
            log.exception("the engine stopped on an error")

    thread = threading.Thread(target=serve, name="formcut-engine", daemon=True)
    thread.start()
    deadline = time.monotonic() + START_LIMIT
    while not server.started:
        if failure or not thread.is_alive():
            raise RuntimeError(f"the engine stopped before it served: {failure[0] if failure else 'no reason given'}")
        if time.monotonic() > deadline:
            raise RuntimeError(f"the engine did not start within {int(START_LIMIT)} seconds")
        time.sleep(0.05)
    log.info("android engine serving on 127.0.0.1:%s with data in %s", port, data)
    _HELD.update(server=server, thread=thread, address=f"http://127.0.0.1:{port}\n{window_key.KEY}")
    return _HELD["address"]


def alive() -> bool:
    thread = _HELD.get("thread")
    return bool(thread and thread.is_alive())


def stop() -> None:
    server = _HELD.get("server")
    if server is not None:
        server.should_exit = True
    _HELD.clear()
