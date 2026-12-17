# Android

FormCut for Android is the same window and the same engine as the desktop app, inside a Kotlin shell. Chaquopy runs the engine's Python in the app on 127.0.0.1, an Android WebView shows the window with its whole menu row, and FFmpeg and ffprobe ship inside the APK as their own LGPL programs. It targets Android 14 (API 34) or later on arm64: tablets and desktop mode first, phones with the narrow layout. `android/README.md` is the short reference; `android/HASHOUT_LOG.md` records the reasons.

## Layout

| Path | What lives there |
| --- | --- |
| `android/app/src/main/java/ai/nodemode/formcut/MainActivity.kt` | The WebView, the save sheet, the file picker, shared files and the Termux bridge |
| `android/app/src/main/java/ai/nodemode/formcut/Engine.kt` | Starts the engine with the data key the Android Keystore unwraps, and publishes it to the engine provider |
| `android/app/src/main/java/ai/nodemode/formcut/Files.kt` | Shared and picked files from `content:` addresses (4 GB at most) into the inbox, and saves out |
| `android/app/src/main/java/ai/nodemode/formcut/Termux.kt`, `EngineProvider.kt`, `SecretKey.kt` | The family's shared files, unchanged except the package line |
| `backend/formcut_android.py` | The engine's Android entry |
| `backend/android_shims/` | `cv2.py` and `onnxruntime.py`: the OpenCV calls answered in numpy and Pillow, and model runs handed to the window |
| `backend/requirements_android.txt` | The packages the APK carries |
| `backend/app/window_gpu.py`, `frontend/src/ui/gpu-frame.ts` | Effects and compositing run by the window's WebGPU with the engine's own WGSL |
| `frontend/src/android.ts` | The window's view of the platform |
| `setup/build_android` | Builds the window, the pydantic-core wheel, places FFmpeg and builds the APK |
| `setup/android_binaries.py`, `setup/android_wheels.py` | FFmpeg from formai-binaries into jniLibs (every file checked against its SHA-256); the Rust wheel for Android |

## How the APK is built

`setup/build_android [VERSION]` writes `release-dist/formcut-<version>-android-arm64.apk`; VERSION defaults to the one in `src-tauri/tauri.conf.json`. It needs Java 17, the Android SDK (`ANDROID_SDK_ROOT` or `ANDROID_HOME`), Node 22, Python 3.13 as `python3.13` and Rust with the `aarch64-linux-android` target; it installs NDK 28.2 unless `NDK_HOME` names one.

- **Signing:** the release key when `FORMAI_ANDROID_KEYSTORE`, `FORMAI_ANDROID_KEYSTORE_PASSWORD`, `FORMAI_ANDROID_KEY_ALIAS` and `FORMAI_ANDROID_KEY_PASSWORD` are set (`FORMCUT_ANDROID_*` and `FORMPDF_ANDROID_*` as fallbacks), Android's debug key otherwise.
- **FFmpeg:** ffmpeg 7.1.5-3 for `aarch64-linux-android` from formai-binaries (since v2.37.1). Without it the build stops unless `FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1`.
- **In a release:** formcompiler's experimental Android extra runs `setup/build_android "$FORMCOMPILER_VERSION"` on Ubuntu 24.04 with Python 3.13 and Java 17 and attaches the APK; a failed extra does not block the desktop release ([[Releasing]]).

## What works on Android

The editor and the timeline preview; effects and the compositor (the engine's WGSL passes run by the window's WebGPU, or on the CPU without it); the grade and masks; import and export through FFmpeg; captions (Whisper in the window); cutout and point to select (models in the window with onnxruntime-web, WebGPU else WebAssembly); the language model providers and the Assistant; agents in Termux.

## What does not

These say "Not available on Android" where they are used: tracking (optical flow and template matching) and stabilising, and the other OpenCV routines the stand-in does not port; a custom WGSL shader on a clip; audio and video plugins (CLAP, VST3, LV2, OFX); the local diffusion and speech runtimes; File > Collect files (Android gives FormCut no folder to collect into, so save the project file instead).

## Saving: ACTION_CREATE_DOCUMENT

Every export and project file leaves through Android's save sheet. Each download link the window offers becomes `FormcutShell.saveFile`: the shell asks for a place and name with `ACTION_CREATE_DOCUMENT`, then reads the engine's file over loopback with the window key and writes it there, so no file passes through a JavaScript string. Opening files uses `ACTION_OPEN_DOCUMENT`; shared and opened files come from `content:` addresses only, up to 4 GB each.

## Agents through Termux

The terminal panel lists Claude Code, Codex, OpenCode or Grok Build when Termux has them and starts them there. It needs two steps once: allow FormCut to run commands in Termux (Android Settings, Apps, FormCut, Permissions), and add `allow-external-apps=true` to Termux's termux.properties file. Ollama is reached by its address.

## Gotchas

- No run on an Android device or emulator is recorded (BUILD_NOTES, v2.37.0): the engine was run on Linux with the Android package set, and WebGPU frames in headless Chrome.
- The engine does not start without the data key from the Android Keystore.
- An APK built with `FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1` has no FFmpeg, so no import or export of video.

## Related

[[Architecture]] · [[Manual-Android]] · [[Releasing]] · [[Packaging]]
