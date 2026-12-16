# BUILD_NOTES · formcut 2.37.0

What was built and checked for 2.37.0 (feat/android-suite-2.37.0), and what was not. Times are US Eastern.

## 2.37.1 (fix/ffmpeg-7.1.5-3)

- `setup/android_binaries.py --out <temp>/jniLibs/arm64-v8a --licences <temp>/python/formcut_dist`, with no override, against the published `ffmpeg-7.1.5-3`: exit 0, all nine pinned files match, `libffmpeg.so` and `libffprobe.so` are AArch64 PIEs beside the seven libraries.
- `ffmpeg_fetch.fetch()` on Linux into a temporary data folder: 12 files checked and installed from the 7.1.5-3 address; `ffmpeg -version` and `ffprobe -version` print 7.1.5.
- `tests/test_ffmpeg_fetch.py` and `tests/test_bundle_ffmpeg.py` pass.
- Not run: the APK (formcompiler builds it), macOS and Windows downloads.

The 2.37.0 lines below are as they were then; the Android FFmpeg was not yet published.

## Run here

- Frontend: `npm ci` and `npm run build` (tsc and vite) pass.
- Desktop engine: `backend/requirements.txt` installed in a Python 3.13 venv; `import app.main` and one start of `desktop_entry.py` on a free port answered `/api/health` and `/api/providers`, then stopped by its pid. A key given as `PEXELS_API_KEY` was listed from the environment and was not in the engine's environment after start (a child shell saw none).
- MCP: `mcp/formcut_mcp.py` against that engine answered `initialize` (serverInfo formcut) and `tools/list` (48 tools).
- Desktop shell: `cargo check` of `src-tauri` on Linux passes.
- Android engine, simulated on Linux: a Python 3.13 venv with the Android package set (`backend/requirements_android.txt`, no OpenCV, no ONNX Runtime), `formcut_android.start` with a random 32-byte data key: the engine served the window, sealed a provider key in `secrets.sealed` (0600) with no key file, imported a clip and rendered a preview frame with Gaussian blur, vignette and swirl through the OpenCV stand-in. The built window, loaded in headless Chrome as Android phone, Android tablet and desktop, showed the whole menu row (File, Edit, View, Extensions, Window, Help) and no console error.
- Android GPU frames: the same simulated engine with headless Chrome's WebGPU (SwiftShader, `FORMCUT_COMPOSITE=gpu`) ran a 640x360 frame with Gaussian blur, vignette and swirl in the window as one 11-step frame, matching the CPU path within a mean of 0.04 of 255 (max 1), with no console error.
- Android Kotlin: `setup/android_wheels.py` built pydantic-core 2.50.5 for Python 3.13 arm64-v8a; with the engine staged and `FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1`, `./gradlew --no-daemon :app:compileReleaseKotlin` passed (Chaquopy installed every Android requirement).
- `setup/android_binaries.py` without the override stops with "formai-binaries has no aarch64-linux-android release of ffmpeg 7.1.5-2 yet; publish it first".
- `ruff check` and `ruff format --check` on backend/app, mcp, setup and tests pass; the skills pass the C10 gates.

## Not run

- APK not built here; built by formcompiler (its `android` extra runs `setup/build_android`).
- No Android device or emulator: the app was not run on Android; the engine was run on Linux with the Android package set instead.
- The Android FFmpeg: formai-binaries has not published its `aarch64-linux-android` release yet, so no FFmpeg was placed in jniLibs here.
- macOS and Windows builds of the shell, and the macOS menu bar from the command list, were not run (Linux only).
- The test suite was not run (sprint rule: no test runners).

## Decisions

- Application id `ai.nodemode.formcut`: the registry's `catalog.identifier`, `app.formcut.desktop`, is the macOS bundle id and stays as it is.
- GPU effects on Android run in the window's WebGPU: wgpu-native has no Chaquopy build, so the frame recorder's executor is the window (`app/window_gpu.py`, `ui/gpu-frame.ts`) with the engine's own WGSL. WebGL2 is not ported (no compute shaders or storage buffers there); without WebGPU a frame takes the CPU path. Exports take the same path while the window is open.
- FormSlot is not bundled in formcut's APK (C8 lists the apps that carry it).
