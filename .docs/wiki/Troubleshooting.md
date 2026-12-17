# Troubleshooting

Real failures recorded in `CHANGELOG.md`, `BUILD_NOTES.md`, `RELEASING.md`, the HASHOUT logs and the wiki's subsystem pages, each with its fix.

## Running

| Symptom | Cause and fix |
| --- | --- |
| "Native engine: missing" at boot, and slow previews | `formcut_native` is not built or is older than the engine. Install Rust and run `setup/build_native_gpu`; the boot builds it once when `cargo` is on PATH (`FORMCUT_NATIVE_AUTOBUILD=0` skips that). Until then the engine runs its slower Python path. |
| "the engine is not installed" or "the interface is not installed" | Run `./formcut` (or `formcut.bat`) once; it runs `setup/formcut_oc_install`. |
| Captions or local speech do not work | The speech runtime is optional and installs after the main install. Re-run `setup/setup_local_ai` (`setup/setup_local_ai.bat` on Windows). |
| No ffmpeg | formcut uses `ffmpeg` and `ffprobe` on PATH, or downloads its own checked LGPL build on first run. `FORMCUT_FFMPEG_AUTO=0` turns the download off, so then install ffmpeg yourself. `FORMCUT_FFMPEG_DIR` points at another folder. |
| "This project changed elsewhere" | Another window or an agent saved a newer revision. Choose Reload to take it, or Keep my copy. |
| "Unsaved changes found" at start | The recovery journal kept work that was not saved. Choose Restore or Discard. |

## Export

| Symptom | Cause and fix |
| --- | --- |
| An MP4 export came out as WebM | The computer has no H.264 encoder and OpenH264 is off or unavailable. Settings, Advanced: turn on "Use OpenH264 when this computer has no H.264 encoder"; it downloads Cisco's library (about 1 MB) the first time. |
| MP4 uses MPEG-4 Part 2 | No H.264 or HEVC encoder works on this machine. Use OpenH264 as above, or export WebM. |
| Preview and export colours differ slightly | Tick "Exact preview colours (slower)" in the export dialog. |
| A plugin effect plays dry | The plugin is not installed, refused to load or crashed its host; the plugin list names the problem. The render goes on without it. |

## Desktop apps

- **macOS says the app is damaged** or will not open a build signed ad hoc: open it once from System Settings, Privacy and Security, Open Anyway, as the release notes say.
- **The Linux AppImage window does not start on a newer system:** the AppImage restarts itself with the system's Wayland libraries when it has them (`src-tauri/src/system_wayland.rs`). `FORMCUT_BUNDLED_WAYLAND=1` keeps the AppImage's own copies; try the .deb if neither works.
- **Windows SmartScreen** warns about an unsigned build until formcompiler signs it.

## Agents

| Symptom | Cause and fix |
| --- | --- |
| A tool call waits | Outside agents is set to Ask each time: answer in the formcut window. |
| A tool call is refused | Outside agents is Blocked, or the agent's fifteen-minute pass ran out. Settings, Connections. |
| `extensions.command` says "the formcut window is not open" | Extension commands need the open window; `python -m app.cli` never has one. |
| `./formcut claude` says Claude Code is not installed | Install it from claude.com/claude-code. |

## Android

- **"Not available on Android"** for tracking, stabilising, a custom WGSL shader, plugins or Collect files: these need desktop libraries ([[Android]]).
- **No agents in the terminal panel:** allow FormCut to run commands in Termux (Android Settings, Apps, FormCut, Permissions) and add `allow-external-apps=true` to Termux's termux.properties.
- **Import or export does nothing on Android:** the APK was built without FFmpeg (`FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1`). Release APKs from v2.37.1 carry it.

## Release builds

- **A build stops in `backend/prepare_cv.py` with `AttributeError: module 'skbuild.cmaker' has no attribute 'CMaker'`:** scikit-build 1.0 broke OpenCV's build. The build pins `scikit-build==0.19.1` (v2.24.0); keep that pin.
- **A build fails:** no draft is opened. Fix it on main and run `formai-build` again ([[Releasing]]).
- **`python setup/preflight.py` refuses:** a version site disagrees, a build names a missing file, a workflow does not parse, or the ffmpeg licence is undecided. It says which.

## Related

[[Getting-Started]] · [[Packaging]] · [[Android]] · [[Automation]]
