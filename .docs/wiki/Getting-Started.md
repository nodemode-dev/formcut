# Getting Started

## Download the app

Most people do not need the source. The README's Download table links the desktop app for macOS, Windows and Linux on formai.tools (https://formcut.formai.tools/) and on this repository's Releases page. formcompiler builds every release ([[Releasing]]). FormCut does not update itself: FormPortal keeps it up to date, or download the new version again.

The Android app is `formcut-<version>-android-arm64.apk` on the same release, when formcompiler's experimental Android extra built it. It needs Android 14 or later on 64-bit Arm (arm64). Open the APK on the device and allow installs from that source. The Android app has not been run on a device or emulator yet ([[Android]], [[Manual-Android]]).

## Requirements for running from source

Node 18 or newer, Python 3.11 or newer, git, and `ffmpeg` and `ffprobe`. FormCut uses the ones on PATH; when it finds none, it downloads its own checked LGPL build on first run (`FORMCUT_FFMPEG_AUTO=0` turns that off). Rust (https://rustup.rs) is optional for development: with it, the boot builds the native kernels once (`setup/build_native_gpu`); without it the engine runs its slower Python path. Building the desktop app needs Rust and the Tauri 2 system packages.

## Run in development

| System | Command |
| --- | --- |
| macOS, Linux | `./formcut` (after `chmod +x formcut` once) |
| Windows | `formcut.bat` |

The launcher prints a banner, installs the engine and the interface the first time (`setup/formcut_oc_install`, idempotent), installs the local speech runtime (`setup/setup_local_ai`; captions and editing work without it), then boots both (`setup/formcut_boot`). The interface opens at http://localhost:3040 and the engine listens on http://127.0.0.1:8040.

On first run `.env` is created from `example.env`; every key in it is optional. `FORMCUT_DATA_DIR`, `FORMCUT_MODELS_DIR` and `FORMCUT_PORT` there move the data folder, the models and the port. [[Packaging]] lists the default data folder on each system.

Inside `frontend/`, `npm run dev` runs Vite alone, `npm run build` type-checks and builds, and `npm run demo` builds the offline demo.

## Agent commands

| Command | What it does |
| --- | --- |
| `./formcut mcp` | The MCP server on stdio; starts the engine if nothing answers |
| `./formcut claude` | Claude Code in this terminal, connected to the formcut tools |
| `./formcut agents install`, `sync`, `status` | Register formcut with Claude Code, Codex, Cursor, Antigravity, Grok Build and OpenCode, sync the skills, or show how each is set up |

On Windows, `formcut.bat mcp` and `formcut.bat agents ...` do the same. See [[Agents-and-MCP]].

## Build the desktop app

| System | Command | Result |
| --- | --- | --- |
| macOS | `./formcut desktop build` (runs `setup/build_macos_app`; `--intel` for Intel on Apple silicon) | the app bundle and a dmg |
| Linux | `./formcut desktop build` (runs `setup/build_linux_app`) | the AppImage and its release zip |
| Windows | `setup/build_windows_app.bat` | an NSIS installer |
| Any, as a release | `setup/build_release --target TRIPLE` | the release zip formcompiler publishes |

Portable folders (a frozen engine, the built interface and a launcher that opens the browser) come from `setup/build_portable_linux`, `setup/build_macos_portable` and `setup/build_windows_portable.bat`; the macOS and Windows ones are marked untested in their headers. The Android APK is built by `setup/build_android` ([[Android]]).

## Demos

Open `demo/index.html` in a browser, with no install and no network, to play, re-cut, grade, caption and export a finished film. `demos/grade` and `demos/deliver` sit beside it.

## Related

[[Architecture]] · [[Development-Workflow]] · [[Troubleshooting]]
