#!/usr/bin/env python3
"""Write a formcut release's notes, as setup/release_assets writes them for the release.

    python setup/release_notes.py --version 1.32.0 > notes.md

A download table, how to open each platform's zip, and what changed: the commit
subjects since the previous v* tag, or the latest ones for the first release.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIRST_RELEASE_LIMIT = 40


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()


def changes(version: str) -> tuple[list[str], str | None]:
    tags = [tag for tag in git("tag", "--list", "v*", "--sort=-v:refname").splitlines() if tag != f"v{version}"]
    previous = tags[0] if tags else None
    span = f"{previous}..HEAD" if previous else "HEAD"
    subjects = git("log", "--format=%s", "--no-merges", span).splitlines()
    return subjects, previous


def notes(version: str, folder: Path | None = None) -> str:
    subjects, previous = changes(version)
    name = f"formcut-{version}"
    android = folder is None or (folder / f"{name}-android-arm64.apk").is_file()
    lines = [
        f"# formcut {version}",
        "",
        "A self-contained build for each platform formcut ships on. Every zip runs with nothing else installed;",
        "formcut's LGPL ffmpeg is inside, checked file by file against the record formcut carries.",
        "",
        "## Download",
        "",
        "| Platform | File |",
        "| --- | --- |",
        f"| macOS, Apple silicon | `{name}-macos-arm64.zip` |",
        f"| macOS, Intel | `{name}-macos-x64.zip` |",
        f"| Windows, x86_64 (installer) | `{name}-windows-x64-setup.exe` |",
        f"| Windows, x86_64 (portable) | `{name}-windows-x64.zip` |",
        f"| Linux, x86_64 | `{name}-linux-x64.zip` |",
        *([f"| Android, arm64 | `{name}-android-arm64.apk` |"] if android else []),
        "",
        "- **macOS 14 or later:** unzip and open FormCut.app. When the release was built with",
        "  formcompiler's Apple identity it is Developer ID signed and notarized, and opens directly.",
        "  A build signed ad hoc makes macOS say it cannot verify formcut the first time: open System",
        "  Settings, Privacy & Security, and choose Open Anyway beside formcut.",
        "- **Windows 10 or 11:** run the setup.exe, which installs formcut for your account and adds it to",
        "  the Start menu. Or, without installing, unzip the portable zip and run formcut.exe from the formcut",
        "  folder, keeping formcut-engine.exe and the ffmpeg folder beside it. Both are signed.",
        "- **Linux with glibc 2.35 or later** (Ubuntu 22.04, Debian 12, Fedora 36 and newer): unzip and",
        "  run the AppImage.",
        "- **Intel Macs:** build it with `setup/build_macos_app --intel` on any Mac.",
        *(
            [
                "- **Android 14 or later** (tablets, desktop mode and phones, arm64): open the APK and allow installing apps from",
                "  that source. The editor and its engine run on the device. It is signed with the family's release key when",
                "  formcompiler has it, and with Android's debug key otherwise.",
            ]
            if android
            else []
        ),
        "",
        "Check a download against `SHA256SUMS` (`shasum -a 256 -c SHA256SUMS` on macOS, `sha256sum -c SHA256SUMS`",
        "on Linux); `manifest.json` lists each file with its size, SHA-256 and minimum OS.",
        "",
        "## What changed",
        "",
    ]
    shown = subjects if previous else subjects[:FIRST_RELEASE_LIMIT]
    lines += [f"- {subject}" for subject in shown] or ["- (no commits since the previous release)"]
    if not previous and len(subjects) > FIRST_RELEASE_LIMIT:
        lines.append(f"- and {len(subjects) - FIRST_RELEASE_LIMIT} earlier changes: the first release")
    if previous:
        lines += ["", f"Since {previous}."]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", required=True)
    parser.add_argument("--dir", type=Path, help="the release folder: the Android rows appear only when its apk is there")
    args = parser.parse_args()
    print(notes(args.version, args.dir), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
