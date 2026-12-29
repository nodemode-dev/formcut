# HASHOUT_LOG · Android shell

Reasoning behind the Android app, newest first.

## 2.39.1 · the engine answers its own window only (`backend/formcut_android.py` `OwnWindowOnly`, `MainActivity.kt`)

- **Why.** Every app on a device can reach 127.0.0.1. The check wraps the whole app in the start file, so a route added later has it, and the desktop engine is untouched. The network listener for paired devices is a server of its own and is not wrapped.
- **The cookie.** Films, pictures, sounds and downloads cannot carry a header. The shell sets the key as a cookie (HttpOnly, SameSite=Strict) before it loads the page, and the check takes it for GET, HEAD and sockets only; a change still needs the header.
- **Open.** `/api/agent-access/request` and `/pass` ask the person themselves, and a pass they gave is accepted. `/api/extensions/files/` serves sealed frames, which get no cookie. The Google and TikTok callbacks come from the browser after a sign-in and check their own state. `/api/rpc/read` is closed on Android: it answered without asking.
- **Run.** The engine started through `formcut_android.start` on Linux without FFmpeg, asked with and without the key, and the built window in Chrome with the cookie. No APK built, no device.

## 2.38.2 · a shared file is imported once and keeps its name (`MainActivity.kt`, `Files.kt`, `Engine.kt`)

- The share is not imported again after the process is restored, names keep letters of any alphabet (up to 240 bytes), and a failed engine start is not remembered: it is tried again when the app is next opened (`onStart`). A failed save says so and removes the empty or cut file; a save answered after Android ended the app is finished from the new engine. Kotlin type-checked; no APK built, no device.

## 2.37.1 · the FFmpeg record names 7.1.5-3, which has the Android build

- **Why.** formai-binaries published `ffmpeg-7.1.5-3`: the four desktop archives of 7.1.5-2 byte for byte under new names, plus `aarch64-linux-android`. The record named 7.1.5-2, which has no Android archive, so `setup/android_binaries.py` stopped unless `FORMAI_ANDROID_FFMPEG_RELEASE` pointed elsewhere.
- **The change.** `src-tauri/binaries/ffmpeg-licence.json` is replaced whole by the record published with the release (its SHA-256 is in the release's `SHA256SUMS`); it was already a verbatim copy of that file. It now pins the nine Android files itself, so the build no longer reads the release's record or needs the variable. Desktop pins are unchanged.
- **Side effect.** A desktop copy that fetched 7.1.5-2 itself sees another release and fetches again once; the files are the same.

## 2.37.0 · formcut for Android, the real build (CONTRACTS.md C5, C9, Termux)

- **Replaces the phone shell.** `mobile/` only opened a computer's formcut over the network; it is gone (the first commit of this branch). This shell is FormPDF's: Kotlin, Chaquopy running the engine's own Python, the window in a WebView. Application id `ai.nodemode.formcut`: the desktop identifier `app.formcut.desktop` is a macOS bundle id and stays as it is.
- **Programs from the APK only.** Android refuses to run a program from an app's writable storage, so FFmpeg and ffprobe are native libraries (`libffmpeg.so`, `libffprobe.so`, and every FFmpeg library under its own name) with `extractNativeLibs` and legacy packaging, so they exist as files in `nativeLibraryDir`. The engine links them under their plain names in `files/bin` and puts only that folder on PATH; `FORMCUT_FFMPEG_AUTO=0` keeps the desktop's first-run download from ever starting.
- **The key.** `FormSecretKey.load` unwraps the data key before Python starts; the engine gets it as an argument, the Kotlin copy is wiped in `finally`. A failed unwrap shows its own message and the engine does not start.
- **Engine provider.** Published when the engine serves, cleared when it stops, when the start fails, and when the watch (every 5 s) finds the engine thread gone. No permission is declared (`shared/CHANGES.md`).
- **Saves.** Every download link becomes `FormcutShell.saveFile`: the shell asks for a place with ACTION_CREATE_DOCUMENT and then reads the engine's file over loopback with the window key, so no file goes through a JavaScript string. A blob the window made is held by the engine first (`/api/save-sheet/hold`).
- **Shared files.** VIEW, SEND and SEND_MULTIPLE for video, audio, pictures and project files, `content:` only (a `file:` address is dropped), 4 GB at most, copied into the inbox; projects open, media are linked into the library.
- **Form factor.** `__FORM_PLATFORM__` is injected at document start: desktop at 1024 dp or wider with a mouse or keyboard, tablet from 600 dp, phone otherwise.
