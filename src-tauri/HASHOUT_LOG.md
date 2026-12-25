# HASHOUT_LOG · desktop shell and window

Reasoning behind the shell's startup, newest first.

## 2.38.2 · quitting stops FFmpeg, settings survive a reload (`src/main.rs`, `src/window_store.rs`, `src/win_job.rs`, `src/desktop_entry.rs`)

- On macOS and Linux the shell asks the engine to stop (SIGTERM), waits 3 seconds, then kills it and any FFmpeg or ffprobe left under it.
- A quit is marked before that wait, so the watcher that restarts a dead engine does not start a second one while the app is closing.
- The Windows job allows breakaway, and the engine's openers of outside programs ask for it.
- A second start brings the running window forward. FormCut has no file associations, so no arguments are passed on.
- Compile-checked for Linux, Windows and macOS; the built app was not run.

## 2.38.1 · no browser menu inside an extension's panel (`src/browser_menu.rs` new; `src/engine_lifecycle.rs` the main window; `src/main.rs`)

- An extension's panel is a sandboxed frame the page cannot reach. `initialization_script_for_all_frames` runs the family's one script in every frame of the window: it hides the browser's menu there except where text is typed, and does nothing in the window's own page, which has `browser-menu.ts`.
- No sandbox, capability or permission changes, and nothing is written into an extension's files. A right-click menu of the extension's own still opens.
- Not covered: a frame that may run no scripts, and the web view's own PDF viewer.

## 2.38.1 · closing the window asks while a recording is not saved (`src/close_guard.rs` new; `src/main.rs`; `src/titlebar.rs` `menu_set`; `build.rs`; `capabilities/default.json`)

- **Why the shell.** The close button, Alt F4 and the window manager close the window without running the page's `beforeunload`. The guard is FormWav's (its issue #48): the page arms it with `close_guard` "ready"; a close is then held, the page hears `formcut-close-requested` and answers "close" or "stay". With nothing recorded it answers "close" at once.
- **It cannot trap the window.** A page that never armed it closes at once, and a second request more than 8 seconds after an unanswered one closes too.
- **Reset on load.** `reset` runs when the main page starts loading, because FormCut can open a new window after an engine crash in the same run: that window's page has not armed the guard yet. The crash itself ends the old window with `destroy`, which asks nothing.
- **The window comes forward.** The page says "ask" when it puts the question, and the shell brings a minimised window back: someone who records the screen has FormCut minimised and would not see it.
- **Quit on macOS.** The system's own Quit item sends `terminate:`, which ends the app without a close request. The app menu has an item of ours in its place, with the same name and Cmd Q, and `quit` closes the main window, the app's last one. While no page can be asked it ends the app at once, as before. Quit in the Dock's menu and logging out still end the app unasked.
- **Checked here:** `cargo check` on Linux, `menu_set` for macOS in a copy with its platform condition turned round, and the page's side in Chrome with a stand-in for the shell. Not run in a real window.

## 2.38.0 · the window's own settings survive a new port (`src/window_store.rs` new; `src/engine_lifecycle.rs` the main window; `src/main.rs`; `build.rs`; `capabilities/default.json`)

- The engine takes a new port at each start and a web view keeps localStorage per port, so the look, the layout and the panel widths started again every time. The family's `window_store.rs` (from FormPath) copies the main window's localStorage to `window-store.json` in the config folder a quarter of a second after a change and puts it back before any script of the page runs, so the first frame already has it. Only the page at the engine's own address is served.
- No key or token is in it: those are the engine's. Not checked: a packaged app.

## 2.37.2 · the engine is started again when it stops while the window is open (`src/engine_lifecycle.rs` `restart`, `restarting`, `supervise`; `src/main.rs` `start_engine`, `RunEvent::ExitRequested`)

- **Before.** An engine that stopped while the window was open showed "Open FormCut again to go on", and the shell quit. A Windows user hit this on first run (an access violation in the engine, see the engine log) and was left with nothing open.
- **Now.** `supervise` hands that case to `restart`, which logs the failure and the engine's last lines to the shell's stderr, closes the window, kills what is left of the engine and starts a new one through `start_engine` (the same sidecar, environment and Windows job as at launch). A new `supervise` opens the window again with the new engine's port and window key. A new window, rather than reloading the old one, is needed because the window key is set by the window's initialisation script for one origin. While this happens, `RESTARTING` makes `RunEvent::ExitRequested` (with no exit code: the last window closing) keep the app running; it is cleared when the new window is built, or when the engine cannot be started, in which case the usual error dialog shows.
- **At most two.** `MOST_RESTARTS` is 2 per run. An engine that keeps crashing ends in the old dialog, with its log path, instead of a loop.
- **Checked here:** `cargo check`, `cargo clippy` and `cargo fmt --check` on Linux. Not run on Windows or macOS, and not with a crashing engine.

## 2.37.0 · the window's own titlebar and the macOS menu bar from the command list (`src/titlebar.rs` new; `src/engine_lifecycle.rs` the main window; `src/main.rs`; `build.rs`; `capabilities/default.json`)

- **Decorations when the window is built.** Linux and Windows build the main window with `decorations(false)` and the window draws its own titlebar; on Linux `titlebar.json` in the config folder (Settings, Appearance) keeps the desktop's. The kind goes to the page as `__FORMCUT_TITLEBAR__` with the window key, so the page decides before it paints. Changing the setting calls `set_decorations` at once too.
- **macOS menu bar.** `menu_set` rebuilds the bar from the window's command list (the system's app menu first, cut, copy and paste kept in Edit); an item's id is `cmd:[command id]` and running it evaluates `window.formcut.commands.run`. The hand-built menu stays as the bar until the window sends its list.
- **Checked here:** `cargo check` of the shell on Linux.

## 2.35.0 · the interface scale is the main window's page zoom (`src/ui_scale.rs` new; `src/main.rs` `on_page_load`, the View menu; `build.rs`; `capabilities/default.json`)

- **The module.** The family's `ui_scale.rs`: the scale is kept as `ui-scale.json` in the app's config folder, clamped to 50 to 200%, and applied with the web view's own zoom, so text stays sharp and each monitor's system scaling still applies on top. `on_page_load` applies it when the page starts loading, so a reload never paints at 100% first. Changed for formcut: it zooms the `main` window only, on load and on `ui_scale_set`, because the splash is a fixed 360 by 200 window that a larger zoom would clip.
- **Allowed.** `ui_scale_get` and `ui_scale_set` are listed in `build.rs` and allowed in the capability (which covers the window's `http://127.0.0.1` origin), with `core:webview:allow-set-webview-zoom`.
- **The Mac's menu bar.** View gets Zoom In, Zoom Out and Actual Size on Cmd with =, - and 0, each calling the window's action; elsewhere the native menu is not set and the window's own View menu carries them.

## 2.35.0 · the AppImage adds itself to the applications menu (`src/desktop_entry.rs` new; `src/main.rs` `DESKTOP`, `desktop_entry_status`, `desktop_entry_set`; `build.rs`; `capabilities/default.json`; `tauri.conf.json` `category`, `icon`)

- **Why it applies here.** An AppImage is one file the person runs from wherever they saved it, so nothing puts it in the applications menu. The deb (and the Flatpak formcompiler makes from it) installs its own entry, so the module does nothing there: it acts only when `APPIMAGE` names the running file.
- **The module.** The family's `desktop_entry.rs`, formatted by rustfmt for this crate. `sync` runs first in `setup`, after `system_wayland` has restarted the process when it needed to: it writes `app.formcut.desktop.desktop` (the bundle identifier as the id, the name FormCut, the catalogue summary, `AudioVideo;Video;AudioVideoEditing;`, `StartupWMClass` from the running program's file name) and copies the AppImage's hicolor icons, or rewrites it when the AppImage moved. A file `desktop-entry-off` in the app's config folder turns it off. `desktop_entry_status` and `desktop_entry_set(on)` are the window's (listed in `build.rs` and allowed in the capability with `app_ready`); elsewhere than Linux they answer `outcome: none`, `appimage: false`. `serde` and `serde_json` are now direct dependencies (both were in the lock through Tauri already).
- **The deb's entry.** `bundle.category` is `Video` and the icon list names 32x32, 128x128 and 128x128@2x PNGs, made by `tauri icon` from `icons/icon.png` (1024 px) with only those three files kept, so Tauri's deb carries hicolor icons at those sizes and formcompiler's Linux menu check finds a category and icons. `icon.png` stays last for the window icon.
- Checked: `cargo check`, `cargo clippy --all-targets`, `cargo fmt --check`. Not checked: a real AppImage run.

## 2.35.0 · the AppImage starts on Wayland desktops (`src/system_wayland.rs` new; `src/main.rs` `main`)

- **Why it applies here.** formcut's Linux release is a zip holding the AppImage (`setup/package_release.py`), with the deb beside it. The AppImage carries libwayland-client, -cursor, -egl and -server from the Ubuntu 22.04 builder, and on a newer system Mesa's EGL driver needs the newer libwayland-client: with the bundled one found first, WebKitGTK stops with `EGL_BAD_PARAMETER`, on X11 too.
- **The fix.** The family's `system_wayland.rs` (FormVis's, with `FORMCUT_BUNDLED_WAYLAND` and `formcut:` in its message), formatted by rustfmt for this crate's `cargo fmt --check`. It runs first in `main()` on Linux, before `reveal::mark_launch`, so the start time is taken in the process that stays: when `APPDIR` is set and the AppImage carries a Wayland library the system also has for this processor, it starts itself again with the system's copies in `LD_PRELOAD`. `FORMCUT_BUNDLED_WAYLAND=1` keeps the bundled copies. Outside an AppImage (the deb, the Flatpak, a development run) `APPDIR` is unset and nothing happens.
- Checked: `cargo check`, `cargo clippy --all-targets` and `cargo fmt --check`. Not checked: a real Wayland desktop.

## 2.35.0 · the Windows installer ends a running engine first (`windows/hooks.nsh` new; `tauri.conf.json` `bundle.windows.nsis.installerHooks`)

- **Why.** An update installed while formcut runs, or a leftover engine from a run that did not close cleanly, kept `formcut-engine.exe` open, and the installer stopped on a file it could not replace. The NSIS hooks run before files are written and before they are removed: `taskkill /F /T /IM formcut-engine.exe` from the system folder (so no other `taskkill` on the path is run), `Pop $0` so a "not running" answer is not an error, then 800 ms for Windows to let go of the files. `/T` also ends the engine's children, the plugin host and ffmpeg, which live in the engine's folder.
- Not checked: a Windows install. JSON parse of `tauri.conf.json` and `cargo check` here.

## 2.34.1 · a Linux .deb beside the AppImage, for formcompiler's Flatpak (`setup/build_release`, `setup/package_release.py`, `setup/release_manifest.py`, `setup/release_assets`)

- formcompiler 0.31.0 makes every Linux release's Flatpak from the platform's `.deb`. FormCut built only `--bundles appimage`, so its 2.34.0 release had no Flatpak (and the flatpak job reported failure through a formcompiler bug fixed in 0.31.1). `tauri.conf.json` already carried a `deb` section with its gstreamer recommends, so the Linux build now asks for `--bundles appimage,deb`.
- `package_release.py` copies Tauri's deb to `release-dist/formcut-<version>-linux-<arch>.deb` beside the zip, and says so when there is none instead of stopping, so a build that only made the AppImage still releases its zip. formcompiler's registry entry lists `release-dist/*.deb` from 0.31.1 and renames it `formcut-<version>-linux-x64.deb`; `release_manifest.py` knows both names (kind `deb`) and `release_assets` adds any deb to `SHA256SUMS`.
- Checked: the package and manifest scripts against a folder made to look like a Linux build (the deb copied and named, both names known), `ruff check setup`, the three release test files. Not checked: a real Linux build, installing the deb, or the Flatpak made from it.

## 2.34.0 · one menu bar, and files dropped from the file manager (`src/main.rs`, `src/engine_lifecycle.rs`)

- **The menu bar showed twice** on Linux (and would on Windows): the native menu was set on every system, and there it is a bar inside the window above the window's own File, Edit, View and Help. It is set only on macOS, where the system's bar is outside the window.
- **Drops.** The main window kept Tauri's own drop handler, which takes files dragged in from the file manager before the page sees them; with `disable_drag_drop_handler` they reach the page's drop zones.
- Checked: `cargo check` builds the shell. Not checked: a run on Linux, Windows or macOS.

## Unreleased · THIRD-PARTY-NOTICES.txt in every installer

- **Resources.** `tauri.conf.json` installs `THIRD-PARTY-NOTICES.txt` beside `LICENSE`, `NOTICE` and `Licences.md`, and `backend/freeze.py` puts the same file inside the frozen engine, which is where Settings, About reads it.

## 2.19.0 · the engine ends with the app on Windows, and a failed start says what the engine said

- **Which way.** FormVis's: the engine is still started through tauri-plugin-shell's sidecar, so `win_job.rs` takes it into the job by its process id (`hold_pid(child.pid())`, `OpenProcess` with `PROCESS_SET_QUOTA | PROCESS_TERMINATE`, then `AssignProcessToJobObject`). The job is made with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, so Windows ends the engine when the shell's last handle to the job goes, however the shell ends. `kill_backend` ends the job before it kills the child. `windows-sys` 0.61.2 is a Windows-only dependency; it was already in `Cargo.lock` through tauri, so the lock gains one line in formcut's own entry and no new package.
- **The failure text.** `engine_start.rs` holds the sentences, the engine's last twelve lines (control characters dropped, 300 characters a line, never a line with the window key), and the path of the newest `engine-*.log` under the data folder's `logs` (found the way `backend/app/paths.py` finds the data folder: `FORMCUT_DATA_DIR`, a `portable` folder beside the program, then the system's place). The exit code is said in words. Exit code 2, which the engine returns when another copy holds the data folder, has a sentence of its own in place of "The local engine stopped (exit Some(2))". An engine that stops while the window is open says so in its own sentence.
- **The order.** The dialog is shown first, then the splash is closed, the engine ended and the app left, as in the entry below. A start that fails before the engine runs (missing sidecar, spawn error) no longer panics in `setup`: the dialog is shown from a thread of its own so `setup` returns.
- **The wait.** 90 seconds for the address (the owner's choice for the family), 10 for the key after it, and one second after the engine stops so its last lines can still arrive.
- **Checked.** The two files in a scratch crate: `cargo check` and `cargo clippy` for `x86_64-pc-windows-msvc` clean, six tests of the plain functions pass, `cargo fmt --check` clean, `cargo metadata --locked` agrees. The shell itself was not compiled (no WebKit here).

## Unreleased · the engine is told who started it, and a failed start is said before the splash closes

- **The process id.** The engine is spawned with `FORMCUT_SHELL_PID` set to the shell's own process id (main.rs, one `.env` line beside its two twins). From this version a packaged engine that does not get it takes itself for one started alone, opens the app and serves nothing (`backend/desktop_entry.py`), so the app must set it; with it the engine also leaves within about two seconds of the shell ending, however the shell ended, and records the shell in `engine.owner` so the next start can tell a leftover engine from a live one. The 2.17.0 shell set no such variable, so there was none to keep.
- **The order.** After the loop in `supervise` (engine_lifecycle.rs) the splash was closed and then the failure was said. When no editor window exists yet the splash is the last window, and closing the last window can end the app before the dialog is seen, which is the silent exit a tester met in another app of the family. The dialog is now shown first and the splash is closed when it returns. Two statements in another order; when the editor window exists the splash is already gone and the second statement does nothing, as before.
- **Not compiled, not run.** No WebKit here, so the shell was not built on any system; `cargo fmt --check` is clean. Whether the dialog is in front of the splash on each system has not been seen.
- **Held.** The rest of the family's shell side: the Windows job object (`win_job.rs` needs a `std::process::Child`, and this shell starts its engine through tauri-plugin-shell), `engine_start.rs` with the failure text that carries the engine's last lines and the log's path, and a sentence of its own for exit code 2 (a second start now reads "The local engine stopped (exit Some(2))").

## 2.16.0 · the shell hands the window its key

- **The change.** The engine is spawned with `FORMCUT_WINDOW_KEY_STDOUT=1` (main.rs). `supervise` (engine_lifecycle.rs) keeps a second buffer for stdout only and takes the key from a whole line `formcut-window-key: <32 or more of A-Z a-z 0-9 _ ->` there. The address is read as before (stdout or stderr, then the health check); once it is healthy the port and the moment are kept. The window is built only when both the address and the key are known, with one `initialization_script` that sets `window.__FORMCUT_WINDOW_KEY` when `location.origin` is the engine's own `http://127.0.0.1:<port>` (tauri 2.11.5's `WebviewWindowBuilder::initialization_script(impl Into<String>)`).
- **How long it waits.** Before the address: the 40 s that main already had, unchanged. After the address: 10 s for the key, counted from the moment the address was found healthy; when they run out the loop ends and takes the existing failure path ("did not hand the window its key") with no window. An engine that exits, errors or closes its output takes the existing path at once. The failure path is the code after the loop, so it runs once.
- **Order seen.** Engine from source with the variable set: the key line first, on stdout, once; the address on stderr after uvicorn starts. Both orders are handled.
- **Checked.** Not compiled (no WebKit here); `rustfmt --check` clean. The loop was copied into a scratch crate (tokio 1.53.1 and regex 1.13.1 as pinned) with a channel for the events and run: key then address, window at 0.0 s; address then key 3 s later, window at 3.0 s; both in one chunk, window at 0.0 s; address then 11 s of silence with the output open, failure at 10.0 s and no window; 35 s of silence then key and address, window at 35.0 s; exit before the address, failure at 0.0 s; address then exit 2 s later, failure at 2.0 s; address then the output closed, failure at 1.0 s; 45 s of silence, failure at 40.0 s. A first copy set the key message when the address arrived, which then also showed when a running engine went away later; the message is now set only when the 10 s run out.

## 2.13.2 · splash parity with formvis

- **Why the main window is built hidden.** It is created only once the engine answers, so before that the person sees nothing; with the splash up first the launch shows a card at once. On macOS a hidden window's web view stops its animation frames and the page renders through them, so the window is built hidden and `conceal` puts it on screen at alpha 0 with clicks passed through; elsewhere it is built hidden and shown by `show_main`. Both carry the page's #0a0a0a background, so no white frame shows.
- **Timing.** `show_main` waits until 2600 ms since `mark_launch`, runs `formcutSplashDone` so the bar completes over 220 ms, shows the main window whole and closes the splash. A 20 s fallback shows the window if the page never reports, so a page that failed to load cannot leave only the splash.
- **Corners.** The splash window is transparent and its page draws the 16 px card. macOS still painted a square behind it, so `round_splash` makes the window non-opaque with a clear background and masks the content layer to the same radius, then shows it. Elsewhere it just shows.
- **Remote origin.** The main window shows the page the engine serves on 127.0.0.1, a remote origin to Tauri, so the capability gains a remote URL list and `app_ready` gets a generated allow permission through `build.rs`. The page calls it through `__TAURI_INTERNALS__`, since the frontend has no Tauri API dependency, two frames after its first content is mounted.
- **Failure paths.** If the engine never starts or the window cannot be built, the splash is closed before the error dialog so the dialog is not hidden behind it.
- **Differs from formvis.** No traffic-light placement, window-state memory or single-instance handling: formcut has none of them.
