---
name: android-providers-menus
description: >-
  formcut for Android (the Chaquopy engine, the WebView window, FFmpeg in the APK, the OpenCV stand-in, model runs in the window, the save sheet, Termux agents, the engine provider), the language model providers and the Assistant, the agent dock's entries, and the one command list behind the menus, the titlebar and the macOS menu bar. Use when changing android/, setup/build_android, backend/formcut_android.py, backend/android_shims, providers.py, keys.py, commands.ts, window-chrome.ts or the dock adapter.
---

# Android, providers and menus (2.37.0)

## Android

- `android/` is FormPDF's shell with formcut's names: application id `ai.nodemode.formcut`, minSdk 34, arm64-v8a, AGP 8.13.2, Kotlin 2.2.21, Chaquopy 17.2.0 with Python 3.13. `Termux.kt`, `EngineProvider.kt` and `SecretKey.kt` are the family's shared files; only their package line differs. Never edit them here.
- `Engine.kt` unwraps the data key with the Android Keystore (`FormSecretKey.load`), passes it to `formcut_android.start` and wipes it. A failed unwrap stops the start and shows its own message; nothing makes a new key. The engine provider is published on start and cleared on stop, on a failed start and when the engine thread ends.
- `backend/formcut_android.py` runs the desktop engine unchanged. `android_shims/` is first on `sys.path` on Android only: `cv2.py` answers the OpenCV calls the renderer, effects and grade make in numpy and Pillow, and raises "Not available on Android" for the rest; `onnxruntime.py` hands each model run to the window (`app/window_infer.py`, `frontend/src/ui/infer.ts`, onnxruntime-web on WebGPU, else WebAssembly).
- Effects and the compositor run in the window's WebGPU: on Android `gpu_frame.executor()` is `app/window_gpu.WindowFrame`, which sends each recorded frame (the engine's own WGSL, by hash) to `frontend/src/ui/gpu-frame.ts`. Keep that file's semantics identical to `gpu_frame.PyFrame`; never copy a kernel into the window. Without WebGPU, or with the window closed, a frame takes the CPU path.
- FFmpeg and ffprobe come from formai-binaries at build time (`setup/android_binaries.py`, triple `aarch64-linux-android`, every file checked against the SHA-256 record) and ship as `libffmpeg.so`, `libffprobe.so` and the FFmpeg libraries in `jniLibs/arm64-v8a`. The engine links them under their plain names in `files/bin`. Nothing downloaded is ever run.
- Every save goes through the save sheet: `frontend/src/android.ts` turns a download link into `FormcutShell.saveFile`, which writes the engine's file where the person chose (ACTION_CREATE_DOCUMENT). Shared and opened files come from `content:` addresses only, up to 4 GB, copied into the inbox.
- The window reads `window.__FORM_PLATFORM__` before the first paint (`html[data-platform]`, `html[data-form]`) and keeps the whole menu row on every form factor, scrolling sideways when narrow.

## Providers and the Assistant

- Settings, AI providers, Language models: OpenCode (`https://opencode.ai/inference/openai/v1`), OpenCode Go, Anthropic, OpenAI, xAI, Google, OpenRouter, Ollama, LM Studio and providers of your own. The setting lives in `providers.json` under `providers` and `assistant`; each key is in the key store under `provider:[id]` and never reaches the window.
- A turn goes through `POST /api/providers/models/chat`: Messages for Anthropic and Anthropic-compatible OpenCode models, Responses for OpenCode `gpt-` models, chat completions otherwise. The Assistant is off by default and offers the window's commands as tools.
- Keys: `keys.py` over the shared `form_secrets.py`. Keychain first, an AES-GCM file with its key elsewhere only without one, the Keystore key on Android. Keys given in the environment are taken out of it at start.

## Dock and menus

- The dock module is hash-locked: formcut's entries (OpenCode, Ollama, Grok Build) are registered from `dock_tabs.py` and `dock-adapter.ts`, never by editing `frontend/src/dock`. On Android the dock lists the Termux agents found, or the two setup steps, and the Assistant.
- `frontend/src/commands.ts` is the one command list. Menus (`ui/command-menu.ts`), the macOS menu bar (`menu_set` in `src-tauri/src/titlebar.rs`), the shortcuts shown and the Assistant's tools all read it. Add a command there, never a menu item alone.
- Linux and Windows draw their own titlebar (decorations off) with window controls and resize edges; Linux can keep the desktop's titlebar (Settings, Appearance). macOS keeps its menus in the system menu bar and never draws one in the window.
