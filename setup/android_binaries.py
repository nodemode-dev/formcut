"""Places FFmpeg and ffprobe for formcut's Android build, from formai-binaries, in the APK's native library folder.

  python3 setup/android_binaries.py --out android/staged/jniLibs/arm64-v8a [--licences android/staged/python]

Android runs no program from an app's writable storage, so the programs ship inside the APK (CONTRACTS.md C5): the
release's aarch64-linux-android archive (formai-binaries, the same address pattern as the desktop's) is fetched at
build time, every file is checked against the SHA-256 record before any is used, and `ffmpeg-<triple>` becomes
libffmpeg.so, `ffprobe-<triple>` libffprobe.so, and every library in `lib-<triple>/` keeps its own name beside them.
The pins come from the record formcut carries (src-tauri/binaries/ffmpeg-licence.json) when it has the Android
target, else from the release's own record. With no Android release the build stops, unless
FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1, when it goes on without FFmpeg and the app says so where it needs it.
"""

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RECORD = REPO / "src-tauri" / "binaries" / "ffmpeg-licence.json"
TRIPLE = "aarch64-linux-android"
BASE = "https://github.com/nodemode-dev/formai-binaries/releases/download"
DOCUMENTS = ("LGPL-2.1.txt", "THIRD-PARTY-NOTICES.txt", "README.md")


def fetch(url: str) -> bytes | None:
    try:
        with urllib.request.urlopen(url, timeout=300) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def missing(why: str) -> int:
    if os.environ.get("FORMAI_ANDROID_ALLOW_MISSING_BINARIES") == "1":
        print(f"note: {why}; FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1, so this build has no FFmpeg")
        return 0
    print(f"STOP: {why}; publish it first (or set FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1 to build without FFmpeg)", file=sys.stderr)
    return 1


def pins(record: dict) -> dict[str, str]:
    target = (record.get("targets") or {}).get(TRIPLE) or {}
    return {entry["path"]: entry["sha256"] for entry in target.get("files") or [] if entry.get("path") and entry.get("sha256")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--licences", type=Path)
    args = parser.parse_args()
    carried = json.loads(RECORD.read_text(encoding="utf-8"))
    release = os.environ.get("FORMAI_ANDROID_FFMPEG_RELEASE") or carried.get("release", "")
    folder = f"{BASE}/ffmpeg-{release}"
    archive = fetch(f"{folder}/ffmpeg-lgpl-{release}-{TRIPLE}.tar.gz")
    if archive is None:
        return missing(f"formai-binaries has no {TRIPLE} release of ffmpeg {release} yet")
    wanted = pins(carried)
    if not wanted:
        told = fetch(f"{folder}/ffmpeg-licence.json")
        wanted = pins(json.loads(told)) if told else {}
    if not wanted:
        return missing(f"no SHA-256 record names the {TRIPLE} files of ffmpeg {release}")
    found: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as bundle:
        for member in bundle.getmembers():
            if not member.isfile():
                continue
            name = member.name.split("/", 1)[1] if "/" in member.name else member.name
            if name in wanted or name in DOCUMENTS:
                found[name] = bundle.extractfile(member).read()
    for name, digest in wanted.items():
        data = found.get(name)
        if data is None or hashlib.sha256(data).hexdigest() != digest:
            print(
                f"STOP: {name} is {'missing from' if data is None else 'different in'} the {TRIPLE} archive; nothing was placed",
                file=sys.stderr,
            )
            return 1
    out = args.out
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for name in wanted:
        base = Path(name).name
        target = {f"ffmpeg-{TRIPLE}": "libffmpeg.so", f"ffprobe-{TRIPLE}": "libffprobe.so"}.get(base, base)
        (out / target).write_bytes(found[name])
        (out / target).chmod(0o755)
    if args.licences:
        args.licences.mkdir(parents=True, exist_ok=True)
        for name in DOCUMENTS:
            if name in found:
                (args.licences / f"ffmpeg-{name}").write_bytes(found[name])
    print(f"ffmpeg {release}: {len(wanted)} files checked and placed in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
