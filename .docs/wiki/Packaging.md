# Packaging and persistence

formcut builds nothing in its own repository. After the version is bumped on `main`, a branch `compile_vX.Y.Z` is pushed, cut from main's head. nodemode-dev/formcompiler picks it up on its hourly watch or a manual run, runs `setup/build_release` for macOS (Apple silicon), Windows (x86_64) and Linux (x86_64) and `setup/release_assets` for `SHA256SUMS`, `manifest.json` and the notes, and opens a draft release `vX.Y.Z` on formcut's own Releases page for the owner to review and publish. The LGPL FFmpeg comes from nodemode-dev/formai-binaries; builds made before that repository was renamed ask for its older name, formcut-binaries, which keeps working, and current builds try the new name first and the old one second. `.github/rulesets/main.json` still applies to the checks. See [RELEASING.md](https://github.com/nodemode-dev/formcut/blob/main/RELEASING.md). To build on your own machine, use the host-native script: `setup/build_macos_app` (with `--intel` for Intel Macs, on any Mac), `setup/build_linux_app`, `setup/build_windows_app.bat`, `setup/build_macos_portable`, `setup/build_windows_portable.bat` or `setup/build_portable_linux`. The app scripts build the frontend, build formcut's Rust kernels and refuse an engine frozen without them, freeze the engine with `backend/freeze.py`, bundle formcut's verified LGPL ffmpeg with `setup/bundle_ffmpeg.py`, build the app, and write its release zip with `setup/package_release.py`.

App bundles freeze the engine to one file, portable folders to one directory. The app bundles carry formcut's ffmpeg; the portable folders use an ffmpeg on PATH or formcut's first-run download. Downloadable model weights and the optional speech environment are not included in the distributable; the one exception is the bundled 4.6 MB U2NetP cutout model, which `backend/freeze.py` ships as `app/bundled_models` so the default cutout works out of the box (see [Models](Models) and [Licences](Licences)). The standard onnxruntime wheel carries the CPU execution provider everywhere and Core ML on macOS; a Windows build wanting DirectML swaps in `onnxruntime-directml`, and a Linux build with NVIDIA `onnxruntime-gpu`, each a straight package swap the engine's provider ordering picks up by itself.

The Linux release zip holds the AppImage, and the `.deb` beside it is the same app installed by the system. Run from the AppImage, the window starts itself once more with the system's Wayland libraries when the system has them (`src-tauri/src/system_wayland.rs`), because the copies the AppImage carries stop WebKitGTK on newer systems; `FORMCUT_BUNDLED_WAYLAND=1` keeps the AppImage's own copies. The deb, and the Flatpak made from it, are not affected. On its first start the AppImage also adds itself to the applications menu, with its icons, as `~/.local/share/applications/app.formcut.desktop.desktop` (or under `$XDG_DATA_HOME`), and keeps the entry pointing at the AppImage when the file moves; the window says so once with a Remove button, and Settings, Appearance, Applications menu turns it off or on again (`src-tauri/src/desktop_entry.rs`). The deb installs its own entry, in the Video category, with the 32, 128 and 256 pixel icons from `src-tauri/icons`.

Day to day, the repository root carries one launcher per platform: `./formcut` and `formcut.bat` only sequence the three scripts in `setup/`, which are the banner, an idempotent install and the boot. Each of those resolves the repository root itself, so they work from any working directory; the install step creates `.env` from `example.env` when it is missing, and the boot step exports `.env` before starting either half and refuses to start when the engine or the interface is not installed yet.

The build scripts run `backend/prepare_cv.py` before freezing. Standard OpenCV wheels contain FFmpeg libraries, so this step compiles an image-processing-only OpenCV runtime with those backends disabled. A C++ compiler and source-build prerequisites are required; the first build can take several minutes. `freeze.py` refuses a codec-enabled OpenCV installation. Keep the notices copied into the frozen output.

The Tauri shell launches the engine on port zero, parses its bind line, checks health with a timeout and reads the window key the engine prints once at launch (a `formcut-window-key:` line, kept out of every file), then opens a window using the monitor's scale factor and hands it the key; no window opens without both. It drains process events after startup and terminates the engine on quit. The Rust crate compiles: `cargo check` finishes clean once the frontend is built and the frozen engine binary is in place, both of which the build scripts produce. A full bundle and the native window, menu and quit lifecycle still need acceptance on macOS and Windows.

Default writable data roots:

| Platform | Location |
| --- | --- |
| macOS | `~/Library/Application Support/formcut` |
| Windows | `%LOCALAPPDATA%/formcut` |
| Linux | `$XDG_DATA_HOME/formcut`, otherwise `~/.local/share/formcut` |
| Frozen portable build | `portable/` beside the engine executable, when that directory exists |
| Explicit override | `FORMCUT_DATA_DIR` |

Portable scripts now create `engine/portable`. They refuse to replace an existing portable folder containing that directory, to preserve user data. Move or back up an existing portable folder before rebuilding.

There is no automatic migration from older `backend/data` installations. To retain an existing library, set FORMCUT_DATA_DIR to that directory before launching or copy its contents into the selected new data root while the app is stopped. Preserve projects, media indexes, media files and thumbnails together. Back up before migrating.

`FORMCUT_DIST` points to a built frontend only. `FORMCUT_FONT_PATH` selects a fallback text font. `FORMCUT_AI_PYTHON` selects an external speech interpreter; otherwise setup_local_ai creates one under the data root. Never point a frozen speech subprocess at the frozen engine itself.

Onefile and onedir builds are platform-specific. A Linux freeze is not a macOS app or a Windows installer.
