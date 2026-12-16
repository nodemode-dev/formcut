# formcut for Android

The same window and the same engine as the desktop app. Chaquopy runs formcut's Python engine inside the app on
127.0.0.1, and an Android WebView shows the window. FFmpeg and ffprobe ship inside the APK and run as separate
programs. Android 14 (API 34) or later, arm64.

```sh
export ANDROID_SDK_ROOT=/path/to/android-sdk NDK_HOME=/path/to/ndk/28.2.13676358
setup/build_android            # -> release-dist/formcut-<version>-android-arm64.apk
```

| Path | What it is |
| --- | --- |
| `app/src/main/java/ai/nodemode/formcut/MainActivity.kt` | The WebView, the save sheet, the file picker, shared files and the Termux bridge for the window |
| `Engine.kt` | Starts the engine with the data key the Android Keystore unwraps, and publishes it to the engine provider |
| `Files.kt` | Shared and picked files from `content:` addresses (4 GB at most) into the inbox, and saves out through the save sheet |
| `Termux.kt`, `EngineProvider.kt`, `SecretKey.kt` | The Form family's shared files, copied unchanged except the package line |
| `../setup/build_android` | Builds the window, the pydantic-core wheel, places FFmpeg from formai-binaries and builds the APK |
| `../setup/android_binaries.py` | Fetches the `aarch64-linux-android` FFmpeg, checks every file's SHA-256 and places it in `jniLibs` |
| `../backend/formcut_android.py` | The engine's Android entry; `../backend/android_shims` holds the OpenCV and ONNX Runtime stand-ins |

What runs on Android: the editor, the timeline preview, effects and the compositor (the engine's WGSL passes run by
the window's WebGPU, `frontend/src/ui/gpu-frame.ts`; without WebGPU, on the CPU), the grade and masks (OpenCV's
calls answered in numpy and Pillow), import and export through FFmpeg, captions
(Whisper in the window), cutout and point to select (the models run in the window with onnxruntime-web, WebGPU else
WebAssembly), the language model providers and the Assistant, and agents in Termux. What does not: tracking
(Lucas-Kanade optical flow and template matching) and stabilising (feature tracking with a RANSAC fit) need OpenCV
routines the stand-in does not port, so they and the other unported routines say "Not available on Android"; plugins (CLAP, VST3, LV2, OFX)
and the local diffusion and speech runtimes are desktop programs.

The APK is signed with the release key when `FORMAI_ANDROID_KEYSTORE`, `FORMAI_ANDROID_KEYSTORE_PASSWORD`,
`FORMAI_ANDROID_KEY_ALIAS` and `FORMAI_ANDROID_KEY_PASSWORD` are set, and with Android's debug key otherwise. Without
an `aarch64-linux-android` FFmpeg release in formai-binaries the build stops, unless
`FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1`.
