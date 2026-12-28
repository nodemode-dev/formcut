# HASHOUT_LOG · interface

Reasoning behind interface changes, newest first.

## 2.39.0 · the Track workspace waits for its media (`ui/planar-workspace.ts`, opening)

- The workspace shows at once and asks `/api/planar/media` for the size and frame rate. A shape drawn before the answer threw on `media.fps` and was lost, and its points were still in screen units. The tool row and the stage are `inert` until the first frame is asked for; nothing changes its look. When the media cannot be read they stay so, and the message says why.

## 2.39.0 · Line up by sound (`ui/sync-dialog.ts`, `ui/clip-menu.ts`, `styles/sync-dialog.css` new; `engine/project.ts`, `engine/persistence.ts`, `ui/editor-actions.ts`, `ui/timeline-pane.ts`, `ui/inspector-pane.ts`, the language tables)

- **One command.** `edit.sync-sound` is in the command list, so the Edit menu, the macOS menu bar and the Assistant have it. The clip's right-click menu is new and draws rows of the same list by id; a right press selects and no longer starts a drag or a blade cut.
- **What is sent.** `clipIds` always names the clips, the reference's among them, even for the whole timeline: clips on a locked or magnetic track are left out and the dialog says so, because a magnetic track packs its clips again and would undo the move.
- **Adopted, not reloaded.** `openProject` empties the undo stack and goes to frame 0, so after the job Undo would have done nothing. `project.adopt` takes the saved timelines as one undo step and keeps the playhead and the selection.
- **Autosave waits.** A save two seconds after the last edit would have raised the revision while the engine listened, or met the engine's own write as a conflict. `holdAutosave` waits for a save on its way, holds the next, and lets go when the job's result is in.
- **Modal, then not.** The question and the progress are modal, so nothing is edited under the job. The results are not: a row selects its clip, and the clip must be seen. The dialog keeps its place near the top, clear of the timeline.
- **Closing while it runs** cancels the job and waits for the engine's word. After any end the project is read again, so a job that saved just before a cancel is not missed.
- **Multicam's button** showed "already lined up" when the engine refused, because the reply's `error` was never read. It is read now.
- **Check by ear.** A match under 65 %, or one by loudness only, by way of another clip, or of sound that repeats, says so under its percentage. In a made-up shoot where the same recordings were played several times, a 14 second clip, a clip of something else that held one of the songs, and two takes the reference never heard were put on another playing at 26, 42, 34 and 53 %, and the row looked like any other. Right matches of whole takes were at 84 % or more there.
- **A doubtful match moves nothing.** In that shoot a second run moved a right 14 second clip 936 s. The results already list the clips that stay, with a reason, so a doubtful one is a row there: not moved, check by ear, and how far from its place it may belong. The engine takes the measure now (`doubtful` and `suggested` of each item), so an agent hears the same; the dialog's own copy is gone. A clip found where it already is keeps its percentage with "check by ear" under it. Multicam's note names an angle left for this reason. The price is that a clip which only another clip hears, or only its loudness places, is moved by hand.

## 2.38.2 · saving recovers, cuts land on the frame, the dock holds up (`engine/persistence.ts`, `engine/project.ts`, `engine/creator-commands.ts`, `engine/timing.ts`, `ui/titlebar.ts`, `dock/`)

- **Keep my copy** overwrites the outside edit; the bar says when the change was made and the title there if it differs, not which clips changed.
- **A missed `.fmc` write** is shown once, stays on the save state until a write works, and is kept per project for the home card.
- **Zoomed browser tab.** Menu positions, drag distances and window sizes are divided by the page zoom once (`rootZoom`).
- **Cuts and moves** use the frame grid (48 kHz for sound) in place of hundredth and millisecond rounding. A trim leaves an edge it did not move where it was.
- **Undo** now covers the project format, background and output colour.
- **Selected text** outside a field gets the system's right-click menu.
- **Dock** 2.4.2, copied whole; an agent's request is dropped only once the answer arrived or the request ended.

## 2.38.1 · Refresh, Back and closing no longer end a recording unasked (`ui/reload-guard.ts` new; `ui/recorder.ts`, `ui/window-chrome.ts`, the language tables)

- **What counts.** `recordingUnsaved` reads the state each of the three recorders already keeps: a running recorder, or a take that is neither on the timeline nor discarded. A take is let go once its clip is on the timeline; before, it stayed in memory and would have counted as unsaved for ever.
- **Keys and reload.** `holdPageWhile` (the family's file) stops Ctrl or Cmd R, F5, Alt Left and a mouse's Back button (at `mouseup`: in Chromium, so in WebView2 too, only that event stops it) and arms `beforeunload` only while that is true. It prevents the default and nothing else, so FormCut's own shortcuts still arrive.
- **Closing.** `guardClose` answers the shell's `formcut-close-requested` (see `src-tauri/HASHOUT_LOG.md`). The question is a `dialog`, so it lies over any other dialog; Cancel has the focus and Escape means Cancel. Its buttons use words that were already translated; the two new sentences are in all 16 languages.
- **Centred by hand.** `* { margin: 0 }` in `app.css` puts a native dialog in the top left corner, so this one sets its own margin.
- **Its keys stay in it.** The editor's one-key shortcuts listen on the document and only give way to `.modal-scrim`, so Space on Cancel would have played the timeline instead of pressing it.

## 2.38.1 · right-click never opens the browser's menu (`ui/browser-menu.ts` new; `main.ts`, `public/splash.html`)

- **Why a module.** Every form app is a web page in a window, so every one showed Back, Refresh, Save as and Print on a right-click. `browser-menu.ts` is the family's one rule for it, the same file in every app. It replaces the listener `main.ts` had, and is installed first, before anything is drawn.
- **Where the menu stays.** Only where text is typed. `closest("input")`, which the old listener used, also kept it on sliders, checkboxes and colour swatches.
- **The terminal keeps it.** xterm moves its text box under the pointer, so the menu there is Cut, Copy and Paste.
- **Android is skipped.** A long press selects text there and no browser menu exists.
- **Own menus.** The listener is on the document in the bubble phase, so the timeline marker's colour menu and the inspector's own right-click run first and are not affected.
- **Extension panels.** An extension's panel is a sandboxed frame without `allow-same-origin`, so the page cannot reach into it. The shell's script does it there (`src-tauri/HASHOUT_LOG.md`), and the sandbox is not loosened. In a plain browser, without the shell, such a panel keeps the browser's menu.

## 2.38.0 · a Start page arranged as the family's (`ui/home-start.ts`, `styles/home-start.css` new; `ui/start-screen.ts`, `settings-popout.ts`, `studio-tools.ts`, `icons.ts`, `containers.css`, `app.css`, the language tables; `tests/test_compact_layout.py`)

- **Order.** Back row, greeting with one line and two buttons, the start card, Recent projects, Demos, Templates, as FormDeck has it. The card holds New project, Open project file and Use your agent, so the two buttons at the top right are Demo project and Import files and nothing is offered twice. Projects, Media, Templates, Models and Storage are the pages they were; the demos moved from Projects to Start.
- **No jump.** The greeting is written while the page is built. The first card in Recent and in Templates is a blank of the same height until the list arrives, and becomes "No saved projects yet" if there is none. Recent gets five cards and container queries hide those past the first row, so a hidden card cannot take the focus. The unsaved-work bar has a row of its own that is always there.
- **One card, two lists.** `drawProjects` draws the same card with the same tools into Recent and into Projects, each with its own nodes; both read one record per project.
- **Counts.** Projects, media, templates and installed models. Storage has none: it would walk the whole folder at every start.
- **Templates.** Their pictures are drawn from the slots, because only the two without media have a poster. A card opens Studio's Templates page with that template's slots, and says so when the library has nothing that fits.
- **Moved.** The language list went to Settings, Appearance, first on the page so it is found without reading the rest. The version is in Settings, About, where it also was.
- **Row name.** "Start page", not "Start" or "Home": those words already mean the first frame and the Home key in the tables, and a switch of language would have translated the wrong one.
- **Narrow windows.** The editor's Media and Edit bar no longer lies over home, where it covered the Settings row. Under 720 px the strip keeps the gear in sight.
- **Test.** The compact condition is once in `containers.css`, not twice: home folds at 720 px since the side panel came, and the count in the test had not followed.
- **Checked.** The built window in Chrome, dark, Paper and Cocoa, at 1900, 1360, 720, 719 and 420 px, English, German, French and Arabic: every button, a drop, the keyboard, layout shift 0 at the start in the built-in languages. Not checked: Safari's engine, a packaged app.

## 2.38.0 · menus, Settings, looks, home and the dock's tour as the family has them (`ui/menu-bar.ts`, `ui/settings-wire.ts`, `ui/home-panel.ts`, `dock-tour.ts` new; `ui/menu-fit.ts`, `command-menu.ts`, `titlebar.ts`, `settings-popout.ts`, `appearance.ts`, `start-screen.ts`, `icons.ts`; `setup/gen_appearance.py`)

- **Menus.** `menu-bar.ts` adds keys and pointer rules to the menus as they are: it presses the menu's own button and watches its `hidden`, so each menu keeps its open and close code. Press opens, moving along the bar with one open switches, Alt or F10 reaches the bar, Alt and a letter opens a menu, the arrows, Home, End and typed letters move, Escape returns the focus. The same keys work in every other `.dropdown`. The terminal keeps its keys. `openUnder` takes the line above the opener, and a menu that does not fit below opens over it.
- **Settings.** The pair stays; `settings-wire.ts` adds the line, the port, moving by the head (`formcut.settings.spot`), the remembered fold (`formcut.settings.fold`), arrow keys and Mod+comma. Studio uses the same `.set-pair` classes, so everything new is scoped to `.set-wired`. Pages are still switched, not scrolled: they are long and load their state when shown. Between 641 and 940 px the rail shows icons and the line stays; a phone keeps the strip.
- **Looks.** The family's 26 come first. Nine of its names already meant colours of FormCut's own (`light`, `sand`, `mist`, `slate`, `graphite`, `github-dark`, `forest`, `ember`, `aurora`), and a saved choice must not change, so the family's version of those is `family-[name]`. Soft and faint text is moved towards the main text until it reads at 4.5:1, which `tests/test_theme_contrast.py` checks for all 54 (its count changed from 31). The accent is FormCut's amber in the dark ones and a dark orange in the light ones.
- **Home.** The side panel is 232 px, resized on the seam from 180 to 420 (`formcut.homeNav`), hidden and shown by the tab on it (`formcut.homeNavHidden`); Agents and Settings are rows in it. Under 720 px it is the strip it was.
- **Tour.** `startDockTour` is the dock's `firstRun`: it marks the tour seen in the engine as it starts, so closing the dock in the middle counts. No file in `src/dock` changed.
- **Gear.** The family's gear replaces the outline one, so it left the generated Lucide table.
- **Checked.** The built window in Chrome at 1360, 860, 420 and 1280 by 420: every item above, Paper and Cocoa, no console error. Not checked: Safari's engine, a packaged app.

## after 2.37.1 · 2026-12-17 · Vite 7.3.8, no version change (`package.json`, `package-lock.json`)

- GHSA-p4f5-76q4-ffq7 (critical): Vite 7.0.0 to 7.3.7 lets a dev server exposed to the network run code sent to it, and `npm audit` failed CI on 7.3.7. Vite moves to 7.3.8, now an exact pin (`npm install --save-exact vite@7.3.8`) in place of `^7.3.7`; it is the fixed release on the 7 line, so the interface stays on the major it was built and checked with. The dev server was never exposed (`server.host` is false) and Vite does not ship in the app.
- The lockfile is npm's output; only Vite's own entry moves.
- Checked: `npm ci`, `npm audit --audit-level=low` (0 vulnerabilities), `npx tsc --noEmit`, `npm run build`, the locale key counts and the language pack rows, `python setup/notices.py --check`.

## 2.37.0 · the frame executor in WebGPU, on Android (`ui/gpu-frame.ts` new; `main.ts`)

- Loaded only on Android, after the window has painted, so nothing flashes and the preview keeps its reserved space: the canvas shows the engine's frames as before, whichever executor drew them. It asks for a high-performance adapter with the adapter's own storage-buffer limits (a 4K float frame is more than the default 128 MB binding), says what it found, then long-polls the engine for frames.
- It mirrors `gpu_frame.PyFrame` exactly: one bind layout, five bindings, a 32-float parameter block, a 16-byte aux when none is given, uploads through the unpack kernels, one command buffer, one readback. A validation error or a lost device answers the frame with the reason and starts a new session, so the engine resends the kernels.
- `@webgpu/types` gives the types; it is build-time only.

## 2.37.0 · one command list, the titlebar, the Assistant, the dock's new entries and Android (`commands.ts`, `ui/command-menu.ts`, `ui/window-chrome.ts`, `ui/assistant.ts`, `ui/infer.ts`, `android.ts`, `dock-adapter.ts`, `ui/settings-popout.ts`, `index.html`)

- **Commands (C4).** Edit and View were arrays inside `editor-actions.ts`, File was a switch on `data-act` in `titlebar.ts`, Help a list of demos. Each is now a command in `commands.ts` where its code is, and `bindCommandMenu` draws a menu from the list, keeping each row by id and writing only what changed. The macOS menu bar is sent the same list (`menu_set`); only the commands the old native menu carried keep a native accelerator, because a native Cmd+C would take copy from every text field.
- **Titlebar before the first paint.** The desktop shell injects `__FORMCUT_TITLEBAR__` and the Android shell `__FORM_PLATFORM__` at document start; the boot script turns them into `html[data-titlebar]`, `[data-platform]` and `[data-form]`, so macOS never shows the in-window menus and Android never flashes the desktop layout. Window controls and resize edges are added only for `own`; the Linux setting changes decorations at once and is read again when the window is next built.
- **The Assistant.** A dock chat pane (`DockChatPane` with the dock's ask line), offered only while the Assistant is on; switching it in Settings refreshes the dock's tabs. Tool names are command ids with dots made underscores.
- **Dock.** The module stays byte for byte; OpenCode and Ollama are extra kinds and Grok Build a string override. On Android the dock has no shell: an own tab asks Termux through the shell which agents are on its PATH.
- **Android saves.** Rather than finding every download in the code, a link with `download` is caught once: in-page clicks in the capture phase and detached links through `HTMLAnchorElement.prototype.click`. An engine URL goes to the save sheet as it is; a blob is posted to `/api/save-sheet/hold` first.
- **Model runs.** `ui/infer.ts` loads onnxruntime-web's WebGPU build (`onnxruntime-web/webgpu`) only on Android, at the first model run; WebGPU when the WebView gives an adapter, else WebAssembly, one thread.

## 2.36.0 · issue #66: plugin sliders, a window that cannot open, the effects list, plugin cards (`ui/effect-parameters.ts` `current`, `paintFill`; `ui/plugin-controls.ts` `pending`, `latest`, `failures`; `engine/plugins.ts` `PluginListing`, `pluginsScanned`; `ui/media-pane.ts` `addPluginCards`, `pluginTrouble`; `styles/creator.css`; `styles/app.css` `.fx-tree`)

- **The slider bug (Chorus video).** A row's listeners are made once and kept the first call's `update`, whose plugin settings were the row's first ones, so each move was written over them and every other slider moved since went back. The latest call's callbacks are kept per panel in a WeakMap and the listeners read them. A plugin row also gathers the values moved within its 250 ms rest and sends them together onto the row's settings as they are when it fires, so two quick moves on two sliders both stay. Checked in the window on MVerb (VST3): three sliders moved within 0.2 s kept 0.9, 0.1 and 0.75.
- **Where a value starts.** A value the project has not set shows what the plugin holds (`describe` answers `value`), not the parameter's default.
- **Drawn by hand.** WebKitGTK's range put the thumb inside the track at both ends and ran the fill past it. The parameter slider is `appearance: none` with a track gradient that ends at `thumb / 2 + (100% - thumb) * share`, `--share` set on input and on sync, and no border or padding of its own (with the inspector's input frame its padding shifted the pointer: 90% set 1 before that was found).
- **A window that does not open says so.** The error was written into the note and the `finally` repaint cleared it at once; failures are kept per row until the next try.
- **The effects list.** `.fx-tree` had no overflow and no height limit; it now fills the column and scrolls. Plugin cards come from `listPlugins()` too, because the catalogue reads only a scan already made, so on a first run the Plugins category was empty. Audio plugins get a category of their own under Audio effects, a plug for a card (drawing 300 plugins through the host to make cards is not affordable, and an LV2 URI cannot be a path segment of the preview route). An empty plugin category names the first unusable plugin or unloadable file and the scan's reason.

## 2.36.0 · transitions on the timeline: the band, and centred on a cut (`ui/timeline-pane.ts` `paintTransitionBand`, `cutUnder`; `engine/project.ts` `clip.transition` `align`; `ui/media-pane.ts` `applyTransition`, Place; `ui/transition-name.ts` new)

- **The band.** A clip's transition was a 9 px diamond; it is a hatched band over the seconds it runs, with the name on a plate, below the 20 px name bar (measured) so the clip's name stays readable. Made once per clip and patched: width, name, hidden. Zoom runs the same patch, so the band follows it.
- **Centred.** The renderer's transition runs over the incoming clip's head while the outgoing clip plays on beneath (`render_document.flatten`, `extendOut`), so centring is an edit, not a render change: the incoming clip starts `shift` earlier from `shift * speed` earlier in its source, the outgoing clip ends `shift` earlier, with `shift = min(d/2, source before In, outgoing length - 0.1)`; keyframes move with the content. Only when the clip had no transition, so changing the type does not move clips again; a speed curve keeps the start placement. Removing a transition does not move the clips back.
- **Where it is chosen.** Place in the Transitions panel (Centred on the cut by default, remembered in localStorage). A drag within 14 px of a cut marks the cut (a separate drag type, `application/x-formcut-transition`, so dragover can tell) and centres there whatever Place says.

## 2.35.0 · the Home side panel opens with the mark, the name and "by nodemode.ai" (`ui/start-screen.ts`; `styles/containers.css`)

- formcut's Home already had a side panel whose head was the mark and the name; it now reads like FormDeck's (`fd-home-brand`): the FormCut mark, "formcut", then "by nodemode.ai" in the faint text colour at 12 px, kept from translation and from wrapping. In the narrow layout, where the panel becomes a row and the name is hidden, the line is hidden with it. The text fits the 248 px rail at 100%, and at any interface size the rail scales with it.
- About (Settings, About) already shows `formcut v` with `__APP_VERSION__`, which Vite reads from `package.json`, and the Home panel's foot shows the same version; both follow the release bump with no change here.

## 2.35.0 · Interface size in Settings, Zoom In, Zoom Out and Actual Size in View (`ui/settings-popout.ts` Appearance; `ui/editor-actions.ts` the View menu and the keys; `i18n/*` `scale.*`)

- **Settings, Appearance, Interface size**: the presets 75, 90, 100, 110, 125 and 150% as one segmented row, and a custom size from 50 to 200%. The chosen preset and the number follow `formai:ui-scale`, written only where they changed, so a change from the menu or the keys shows here too.
- **View** (the window's own menu) gets Zoom In, Zoom Out and Actual Size with Ctrl or Cmd and =, - and 0, shown in each system's key style. No editor key uses those chords (the timeline zooms with its buttons and the wheel), so `scaleChord` takes them everywhere, inputs included, and stops the browser's own zoom. In the Mac app the menu bar's accelerators run the same actions, so the window's listener stands aside there and a key never zooms twice.
- **Words.** Six new keys in en, de and es and their English in the language pack for the other nine.

## 2.35.0 · the interface scale, applied before the first paint (`ui/ui-scale.ts` new; `main.ts` `bootScale`, `syncScale`, the zoom actions; `index.html`)

- `ui/ui-scale.ts` is the family's file. In the desktop app the shell zooms the window as the page loads and `syncScale` copies the shell's saved value into `formai.uiScale`, so Settings shows it; in a browser tab the pre-paint script in `index.html` sets CSS `zoom` on the root from `formai.uiScale` before the first paint, and `bootScale` runs first in `main.ts` for the same case. `window.formcut.actions` gains `zoomIn`, `zoomOut` and `zoomReset` for the Mac's menu bar. formcut had no interface size of its own, so nothing older is carried over.

## 2.35.0 · 26 themes with FORM-DARK, true-black AMOLED, FORM-DARK and the FormCut accent for new people, black or white text on any accent (`setup/gen_appearance.py`; `styles/themes.css` regenerated; `ui/appearance.ts` `PROFILES`, `OFFERED`, `DEFAULT_THEME`, `accentInk`, `derive`; `ui/settings-popout.ts`; `index.html`; `tests/test_theme_contrast.py`)

- **The count.** formcut offered 32 profiles: 30 palettes and the two Crazy behaviours. The family asks for exactly 26 with FORM-DARK, AMOLED Black and at least five light ones, keeping an app's own extras. formcut's own extras are kept whole: formcut Dark, High Contrast (its own, beside the family's idea of one), Obsidian, Crimson, Copper, Amber, Olive, Arctic, Indigo, Plum, Linen, Pearl, Dove Grey and the two Crazy profiles. Of the family's set it already had Studio, AMOLED Black, Graphite, Mono Ink, GitHub Dark, Slate, Rose Noir, Ember, Forest, Terminal Green, Aurora, Deep Ocean, Midnight Blue, Violet Haze, Light, Sand and Mist. FORM-DARK is added, so seven family dark themes leave the picker, taken from the end of formcut's dark list: Ember, Forest, Terminal Green, Aurora, Deep Ocean, Midnight Blue and Violet Haze (`kept: true`). Their palettes stay in `themes.css` and `PROFILES`, so anyone who chose one keeps it exactly; only `OFFERED` (the Settings grid) leaves them out. Six light themes are offered.
- **FORM-DARK** is FormPortal's AMOLED surfaces as the family gives them (black page, panels and menus, #141414 fields, #262626 and #3a3a3a edges, #ededed text) with FormCut's hue #ffae2b as its accent, written as a fixed block in the generator like Studio, so `themes.css` is still generated, not hand-tuned. `data-oled` is set for it as for AMOLED.
- **AMOLED Black is true black.** Its raised surface (menus, popovers) and its time ruler were #141414; they are #000000 now, like the page and the panels, and the family's #1f1f1f and #333333 edges and #f2f2f2 text replace the grey ones. Fields are #0d0d0d so they still read as fields, and faint text stays #858585 so it keeps 4.5:1 on them (`tests/test_theme_contrast.py`, now 31 blocks, passes).
- **Defaults for new people only.** With nothing stored, `read()` answers FORM-DARK (theme and the dark half of Automatic), and the pre-paint script in `index.html` sets `data-theme="form-dark"` and `data-oled` before the first paint, so a first start shows no Studio frame. The accent stays "the theme's own", which for FORM-DARK is #ffae2b. A stored appearance is read exactly as before (no new store version), so a saved theme and accent do not change; only places that picked a default dark theme (a store without its dark half, an unknown theme id, Reset appearance) now pick FORM-DARK.
- **Text on the accent.** `--on-cue` was already the colour every accent-filled control writes its text in; a chosen accent's `--on-cue` now comes from `accentInk`, black or white by WCAG contrast (the family's rule), instead of a fixed luminance cut that gave white on some mid-light accents.

## 2.35.0 · the applications menu notice and its switch (`ui/desktop-entry.ts` new; `ui/titlebar.ts` the toast; `ui/settings-popout.ts` Appearance; `main.ts`; `styles/app.css` `.toast-act`; `i18n/*` `desk.*`)

- **The notice.** After the window's first paint, `announceEntry` asks the shell for `desktop_entry_status` (only in the desktop app; a browser tab asks nothing). When the outcome is `added`, the app's own toast says so once with a Remove button. The toast gained an optional action through its `formcut:toast` event: a text span and a button made once with the toast, the button shown only when an action comes, so a plain toast looks as before; with an action it stays 12 s.
- **The switch.** Settings, Appearance gets an Applications menu group with "Add to the applications menu (AppImage)", hidden until the status says the window runs from an AppImage; the status is asked once and shared with the notice.
- **Words.** Three new keys in en, de and es, and their English in the language pack for the other nine; Remove was already in the pack.

## 2.35.0 · Install buttons in the dock (`dock-adapter.ts` `install`)

- The adapter gives the dock's optional `install(kind, {cols, rows})`: it posts to `/api/terminal/install` and returns the tab's record, so a missing program gets an Install button in More agents and Claude Code's not-installed note gets one too. formcut has no command palette and its window menus hold editing commands only, so there are no separate Install menu items; the dock's rows are the one place, as in the family's module.

## 2.35.0 · Grok is the fifth agent tab (`dock-adapter.ts` `Extra`, `KINDS`, `tabs`, `agentStatus`)

- The adapter's further kinds are `antigravity` and `grok` (one `Extra` type for the dock's type argument), `tabs().builtin` lists `grok` last, and `agentStatus()` reports it from `GET /api/terminal/agents`. The dock then gives Grok its button, its More agents row and its tab like the others. `agents/manifest.json` lists the tab, and `tests/test_dock_module.py` checks that the manifest and the adapter agree.

## 2.35.0 · the panel is module 2.3.0 (`frontend/src/dock/`, copied; `setup/agents.py` `DOCK_VERSION`)

- **The change.** Every file of `frontend/src/dock/` copied unchanged from the family's 2.3.0, `MANIFEST.json` and `CONTRACT.md` included; `DOCK_VERSION` and the version `tests/test_dock_module.py` expects are 2.3.0. The module adds Grok as a kind an adapter may offer, an Install button for a program that is missing when the adapter gives `install`, and Claude Code as the tab the dock opens on when it is installed. An adapter written for 2.2.x compiles unchanged, so this commit changes nothing else in the window; the Grok tab and the install route follow in their own commits.
- **Words.** formcut does not translate the panel's own sentences (the adapter's `t` falls back to the English the module gives), so the new and changed sentences need no table rows.

## 2.34.0 · issue #63: Import, drops and right-click fixed; tools column, markers, shortcuts, bin list, effects tree, dragged effects, audio scrubbing, plug-in folders, render queue (`main.ts`; `ui/media-pane.ts`; `ui/timeline-pane.ts`; `ui/editor-actions.ts` `chord`; `ui/settings-popout.ts` the Plug-ins page; `ui/titlebar.ts` the render queue; `engine/audio-playback.ts` `scrub`; `styles/app.css`, `settings.css`, `tokens.css` `--mark-1` to `--mark-8`; `i18n/*`)

- **Import did nothing** in the Linux desktop app. The first press awaited `/api/system/dialogs` before calling `fileInput.click()`, and the system web view drops a file input's click that is no longer inside the press. The answer is now fetched when the pane is built, the input is clicked inside the press whenever the system dialog is not known to work, and a dialog that fails to open says so and turns the window's own picker on for the next press.
- **Right-click showed the web view's Back, Forward, Stop and Reload.** One document listener prevents it everywhere except text fields and the terminal; the menus formcut draws itself (markers, the inspector) still open.
- **Files dropped from the file manager did nothing** in the editor: only the home screen took files, and the lanes took only media from the bin. The media pane imports dropped files as Import does; a drop on a track imports them and lays them end to end from where they fell. The lanes' own handlers are untouched, the new ones are delegated on the pane so lanes added later take drops too.
- **Effects dragged onto clips.** Effect, look, mask, cutout and transition cards (and the tree's rows) are draggable; the clip under the pointer is outlined, and the drop selects it and sends `formcut:apply-effect`, which clicks the matching card, so a drop does exactly what a click with that clip selected does, with the same undo.
- **The effects tree.** Grid or Tree beside the search: folders by kind (video effects by category, audio effects, colour looks, masks, cutout, transitions) as native `details`, built once from the cards and filtered in place by the search, which opens every folder that still holds a match.
- **The tools column** beside the tracks: Select, Ripple edit, Rolling edit, Slip, Slide, Blade, Hand, Type, with V, R, Y, U, C, H, T. Ripple, roll, slip and slide drag a clip and apply `edit.ripple`, `edit.roll`, `edit.slip` or `edit.slide` once on release (one undo step), the half of the clip pressed choosing the In or the Out edge, with a readout of the distance while dragging. Rolling edit has no key: N is the work area's. The Select and Blade buttons in the corner stay and follow the column.
- **Markers** move by dragging (one `marker.update` on release; a press that does not move still seeks) and take a colour or are deleted from a right-click menu. The eight colours are tokens; a marker stores `var(--mark-n)`, which its existing `--marker` property paints. The marker's hit area is now 12 px wide.
- **Shortcuts on the menus.** Edit and View entries carry the key that runs them (`chord` writes it as the system does: symbols on a Mac, Ctrl+ elsewhere); only keys that are bound are shown. Select all, Add marker and Play or pause were added to the menus.
- **The bin as a list** with Name, Frame rate, Frame size and Duration, from the same cards (their columns are hidden in the grid), remembered in `formcut.binView`.
- **Track heads** show the track's whole name on the first line and its switches on the second; a row too short for two lines keeps the first.
- **Audio scrubbing.** Dragging the playhead plays a 90 ms grain of the mix at each new place, faded in and out, at most one every 40 ms, never while playing; the press makes the mix ready if it is not.
- **Plug-in folders** in Settings > Plug-ins: per format (VST3, CLAP, LV2, OFX) the folders added (removable) and the standard ones (shown, marked when missing), a field or the system's folder chooser to add one, and Scan again with the count found.
- **Render queue** in the export sheet: Add to queue keeps the project and the sheet's settings as they are then; Render all runs the waiting entries one after another through the same export job, each row saying where it stands; Clear finished removes all but the one rendering.
- Checked in Chromium: a dropped WAV imported into the bin and, dropped on the audio track, added as a clip; right-click blocked on a lane and kept in a text field; Gaussian Blur dragged from the tree onto a clip applied (`effects: [{id: "gaussian"}]`); a marker dragged from 8.2 s to 9.533 s with the playhead left at 1 s, then coloured; the menus, the list view, the tools column and the track heads seen. Not checked: the desktop app on Linux itself (no display here), drops from a real file manager, the render queue run to the end, audio scrubbing by ear, a CPU-throttled pass.

## Next release · ripple trims, a sample step, three-point placement and fit to fill in the Pro tab (`engine/trim-edits.ts` new; `engine/project.ts` `edit.roll`, `edit.slip`, `edit.slide`, `edit.ripple`; `ui/pro-view.ts`; `i18n/*`)

- **The trims moved out of the engine's switch.** `trim-edits.ts` computes them as pure functions, the twin of the engine's `trim_edits.py`, and `project.ts` only pushes history and swaps the track's clips; a refused trim throws inside the helper and the command changes nothing, which the Pro tab already reads as Refused.
- **Ripple In and Ripple Out** are two more rows of the same Earlier and Later buttons, carrying `data-edge`, so the trim section is still one delegated click handler.
- **Marks that were set.** Insert and Overwrite used the source In and Out as defaults (0 and the source's length) and always placed at the playhead, so a timeline range could not choose where or how long. The tab now remembers whether In and Out were marked, and `resolvePlacement` takes any three marks; Append keeps its own place at the end. Fit to fill needs all four and sets the clip's speed. An edit placed by timeline marks clears them, as a lift does, so a range left from an earlier edit cannot move the next Insert away from the playhead.
- **The sample step** is offered for every clip but refused, with its own line, for a clip that is not audio, rather than hidden, so the select does not change under the person as the selection moves.

## 2.32.0 · OFX effects in the effects browser, LV2 beside CLAP and VST3 (`ui/media-pane.ts`; `ui/creator-panel.ts`; `ui/plugin-controls.ts`; `engine/plugins.ts`; `engine/types.ts`; `ui/category-icons.ts`; `i18n/*`)

- **Plugins as a category.** OFX effects come from the catalogue like any effect, in a Plugins group, so the browser makes their cards, the search finds them and the hover preview shows them without a second list; each catalogue entry carries the plugin, which the card, the Creator panel and the preview copy into the effect entry.
- **One control set again.** A plugin's row on a clip's picture uses the same `pluginControls` as a sound plugin's, minus the window button, since an OFX effect has no window here; a row that held a built-in effect hides its declared settings while a plugin is in it, rather than being rebuilt.
- **Kinds kept apart.** The plugin list says whether each plugin works on sound or on the picture; the mixer and the audio processor list offer the sound ones only.

## 2.31.0 · CLAP and VST3 plugins in the Mixer and Creator panels (`engine/plugins.ts` new, `ui/plugin-controls.ts` new; `engine/types.ts` `PluginRef`; `ui/mixer-pane.ts`; `ui/creator-panel.ts`; `styles/app.css`; `i18n/*`)

- **Plugins follow the built-in processors** in a Plugins group of the same select, in the mixer's insert list and the Creator panel's processor list, so there is one way to add an effect whoever made it. The list is asked for once; the insert select is rebuilt only when the number of effects or plugins changes.
- **One set of controls for both places.** `pluginControls` makes a plugin row's notice line, its window button and its parameter sliders once, then patches them. The parameters come from the plugin itself (`/api/plugins/describe`), read once per plugin, and use the same sliders as declared settings; a drag is sent when it rests, as audio settings are, since each change renders sound again.
- **The plugin's own window** opens in its own process from the button. While it is open the engine is asked once a second for the plugin's state and values, and a change is written into the entry, so what is set in the window is saved, undone and exported like any edit. Closing reads them a last time; a window that died says so on the row.
- **Missing is said, not hidden.** A plugin entry from another computer whose plugin is not installed here keeps its row and its settings, and the row says it plays dry; the window button is off for it. The notice waits for the plugin list, which is asked for when the panels are built, so it does not appear and vanish.

## 2.30.0 · the Essential Graphics panel (`ui/graphics-pane.ts` new, `engine/graphics.ts` new; `engine/types.ts` `GraphicSpec`; `engine/creator-commands.ts` `graphic.set`; `ui/panels.ts`; `ui/workspace-layout.ts`; `ui/workspaces.ts`; `ui/timeline-pane.ts`; `ui/titlebar.ts`; `main.ts`; `styles/app.css`; `i18n/*`)

- **A panel, not an inspector section.** Essential Graphics is a panel of its own (the registry of 2.27.0 takes it as an entry), so the Graphics workspace can show it beside the preview while the inspector keeps the clip's transform and timing.
- **Two levels.** Edit shows only what the template's author exposed, which is the whole point of a template for the person filling it in; Layers, folded by default, is for the author: every layer, every setting, and an eye that exposes one. Both write through `graphic.set`, which the engine applies the same way (`apply_edit`), so the window and agents edit the same document.
- **Rows made by shape.** The control rows are made when the set of controls changes, the layer rows when the layers change, the setting rows when the chosen layer changes; every other paint writes values into the existing inputs, and an input with focus is never written. A text control commits on change, so a name is one undo step.
- **Adding** puts the graphic on a new top track at the playhead, as a device mockup does, so it draws above the footage.
- **Seen.** The built window in Chrome at 4x CPU and slow network: the Graphics workspace showed the panel on the right; the four template cards loaded as engine images; the lower third added with its five controls; its name typed as Dana Ortiz and its bar set to blue showed in the preview; a rectangle layer added and its fill exposed added a sixth control; Save as template listed it as yours. No layout shift beyond the known load-time one; the first run found a selector matching the inputs as well as the setting rows (a console error when a layer was chosen), fixed by selecting the rows alone.

## 2.29.0 · audio effect settings, insert settings in the mixer, text burn-in, audio cards (`ui/creator-panel.ts`; `ui/mixer-pane.ts` the insert editor; `ui/media-pane.ts` the Layer, Burn-in and Mix groups, audio cards; `ui/category-icons.ts`; `engine/types.ts`; `styles/app.css`; `i18n/*`)

- **One control row for both.** The audio stack now passes its catalogue declarations to `effectParameters`, the same rows the video stack has, without keying (audio parameters are not keyed yet). An audio change re-renders the sound, so a drag is committed 250 ms after it rests rather than at every step.
- **Insert settings above the strips.** A strip is 96 px wide, too narrow for a slider row, so a click on an insert chip opens one editor above the strips with the effect's settings and Remove insert; a second click, the cross, or the insert going away closes it. The editor is made once and its rows patched; it opens and closes only on a click.
- **Text burn-in's text** is an input made once per effect row and hidden unless the row's effect is `text-burn`, so rows never rebuild when the effect in them changes.
- **Cards.** Audio cards use the engine's `/api/catalogue/preview/audio/{id}` image in place of the speaker glyph, in the same reserved thumbnail box, so nothing moves when they arrive.

## 2.28.0 · the mixer panel, buses and a master, strip effects, a live master meter (`engine/mixer.ts` new, `ui/mixer-pane.ts` new; `engine/types.ts` `Track.gain`, `pan`, `inserts`, `sends`, `output`, `Timeline.buses`, `master`; `engine/creator-commands.ts` `mixer.set`, `bus.add`, `bus.remove`; `engine/audio-playback.ts` `level`, `audioSignature`; `ui/panels.ts`; `ui/workspace-layout.ts`; `ui/workspaces.ts`; `styles/app.css`)

- **One mix.** Playback already plays the engine's own mix (`/api/render/audio`), so the panel only edits the document: every strip setting goes through `mixer.set` and `audioSignature` carries the track fields, the buses and the master, so a change re-renders the preview's sound the same way a clip edit does. Nothing is mixed twice in the browser.
- **The commands mirror the engine.** `mixerCommand` checks the same ranges and references as `check_mixer` in Python (fader -96 to 24, balance -1 to 1, 8 effects, 16 buses, 16 sends, an output that exists), so the window refuses what the export would.
- **Strips are keyed.** One strip per track, bus and master id, built once and patched on `timeline` events; a strip whose track or bus is gone is removed by itself and a new one appended. The fader commits on `change`, not `input`, so a drag is one undo step and one re-render; its dB text is updated on `input` in place.
- **Meters.** A live peak per track would need a second graph per track in the browser; the master's is read from an analyser between the mix's source and the speakers (`AudioPlayback.level`) by rAF and drawn as a `scaleY` transform, so it moves no layout. Every strip's peak and the loudness come from Measure, the `mixer-meter` job, as text in a reserved box.
- **Audio workspace** now shows the mixer on the right in front of the inspector.

## 2.27.0 · panels, floating and docking, workspaces, a Scopes panel, Sound to (`ui/panels.ts` new, `ui/workspaces.ts` new, `ui/scopes.ts` new; `ui/workspace-layout.ts`; `ui/color-section.ts` `drawScope`; `ui/pro-view.ts`; `engine/project.ts` `edit.insert`, `edit.overwrite`; `styles/tokens.css` `--z-float`; `styles/app.css`)

- **Extended, not replaced.** The slot model of P7 (left, right, bottom, a front pane per slot) already did most of a dock. The hard-coded list of three panes became `PANE_IDS` in `panels.ts`, every loop in `workspace-layout.ts` reads it, and a pane that is not built by `main.ts` is built and mounted there before the layout first reads the workspace. Adding a panel is an entry and a build function.
- **Sides follow slots.** A divider resized the media or the inspector by name; with any pane in any slot it now resizes the slot shown on that side (swap exchanges them) and hides when the slot is empty, and the row divider follows the bottom slot's front pane.
- **Floating.** `float` is a fourth slot: the pane is placed absolutely over the grid at `settings.floats[pane]` (clamped into the workspace on every apply), under a bar and with a corner grip that live beside it in the workspace like the dividers, so no pane markup changes and the pane node is never recreated. Dropping by the bar within 12 percent of the left or right edge or 16 percent of the bottom docks it, and `.pane-drop-hint` shows the edge first. `--z-float` (550) sits between the grid's sticky parts and the menus.
- **Workspaces** are layouts with an optional media tab and inspector group, kept per interface profile under `formcut.workspaces.[profile]`. The five built-ins are functions of the defaults, so choosing one is also its reset. They are applied through the layout's own `apply`, and the tab and group are brought forward by clicking their existing buttons, so no second path changes them.
- **Scopes panel.** The scope drawing moved from `color-section.ts` into `scopes.ts` unchanged and both call it; the panel draws on the preview canvas's `frame` event only while it is shown.
- **Sound to.** The Pro tab's Insert and Overwrite take an optional second placement: the picture lands muted on the target track and a linked audio clip of the same media on the chosen A track, carved for an overwrite; both checked by `fitsTrack`.
- **Seen.** The built window in Chrome at 4x CPU and slow network: the five workspaces listed; Color put scopes on the left, hid media and brought the Color group forward; scopes floated with a bar; dragging the bar to the right edge lit the right hint and docked it there; a saved workspace came back after switching to Editing and back; the Pro tab listed With the picture and A1; layout shift 0 across these steps and no console errors.

## 2.26.0 · Nest, step into a sequence and back, duplicate, sequence folders (`engine/sequences.ts` new; `engine/creator-commands.ts` `timeline.nest`, `timeline.duplicate`, `timeline.update`; `engine/tracks.ts` `fitsTrack`; `engine/types.ts` `Timeline.folder`; `ui/timeline-pane.ts`; `ui/media-pane.ts` the sequence chips; `ui/studio-tools.ts` Sequence folder; `modes/*.json` `tl.nest`; `styles/app.css`)

- **Nest moves, it does not copy.** The selected clips leave their tracks and land, keeping their ids, on new tracks of a new sequence (one per source track, in the same order, with its name, kind, hidden and muted), shifted so the earliest starts at 0. Keeping the ids keeps every `detachedFrom` link inside the nest working, and ids stay unique across the project because the originals are gone. One clip of kind `timeline` takes their place on the highest of their tracks, starting where the earliest began and lasting to the latest end. With `follow` (Advanced mode's links) a picture's sound goes in with it. A locked track refuses the nest.
- **A nested clip fits any track.** It carries both picture and sound, so `fitsTrack` lets it onto a V or an A track; a nest of sounds alone stays on its A track.
- **Stepping in.** A double-click on a nested clip opens its sequence and pushes the one it was in onto a stack held by the timeline pane, not the document, since it is a way back rather than part of the project. The back button sits before the tabs, always mounted, disabled with nothing to go back to, and names the sequence in its title, so its state changes move nothing. A sequence that is removed drops out of the stack.
- **Folders.** `Timeline.folder` is a label, not a container, so a sequence can be filed or unfiled without moving anything; the media pane sorts the sequence chips by folder and shows the folder in a small prefix made once per chip and patched. It is set from Studio, Project, Timeline structure, Sequence folder, for the open sequence.
- **Duplicate** copies a sequence beside it with new ids for it, its tracks, clips and markers, and maps `detachedFrom` inside the copy to the copied pictures.
- **Seen.** The built window in Chrome at 4x CPU and slow network, Advanced mode: Nest disabled with nothing selected; a picture and its sound selected and nested gave a second tab and one nested clip in their place; a double-click opened it, Back named Timeline 1 and returned to it; Duplicate added a copy beside it; the bin listed both other sequences; layout shift unchanged across all of it; no console errors.

## 2.25.0 · V and A tracks, linked picture and sound, solo (`engine/tracks.ts` new; `engine/types.ts` `Track.kind`, `Track.solo`, `Clip.unlinked`; `engine/project.ts` `followLinks`, `partnerOf`, `splitWithPartner`; `engine/creator-commands.ts` `track.add`, `track.update`, `clip.link`, `clip.unlink`, `clip.detach`; `engine/live-mix.ts`, `engine/audio-playback.ts`; `ui/track-controls.ts`, `ui/timeline-structure.ts`, `ui/timeline-pane.ts`; `modes/*.json` `tl.av`; `styles/app.css`)

- **No migration.** A track's kind is read, not written: `trackKind` takes `kind` when set, else audio when every clip is audio, else video; an empty track goes by its name. An older project is untouched on disk and sounds as before. Only Advanced's Add track and Add audio track, `track.add` with a kind, or `track.update` write a kind, and only a track with a kind refuses the wrong clip (`fitsTrack`, in `clip.add`, `clips.add`, `clip.move` and `clips.move`). A refused move between tracks still applies its time change, as a locked target does.
- **Numbering.** V1 is the lowest video track, so the top track carries the highest V; A1 is the first audio track counting down (`trackLabels`). Add track in Advanced puts the new video track at index 0, which keeps every existing tag: the new one is V(n+1), as in Premiere. Add audio track appends.
- **The link.** The pair is the one `clip.detach` already made (`detachedFrom` on the sound); `unlinked` on the sound stops it following. The engine follows only while `followLinks` is on, which the timeline sets from the `tl.av` feature at boot and on every mode change, so Easy mode keeps today's free detached sound. Partners follow in `clip.move`, `clips.move` (time only, never across tracks, since their kinds differ), `clip.trim` (the same edge deltas, skipped when the partner would run before its source or under 0.1 s), `clip.split` and `clips.split` (the partner is cut at the same moment and the tails are relinked), `clip.remove` and `clips.remove`. A partner on a locked track is left alone.
- **Solo.** `LiveMixer.audible` drops unsoloed tracks while any is soloed, and `audioSignature` carries `solo` so the full mix re-renders; the export applies the same rule in `flatten`.
- **DOM.** The tag and the solo button are created once per track head in `trackControls` and patched by text and attribute; `data-feature="tl.av"` hides them in Easy through `applyInterfaceProfile` and its observer. The A/V line is an inset box shadow toggled on the head and lane, so it moves nothing. The link button in the tab row is icon-only so its label change cannot shift the row; it swaps title, `aria-pressed` and the accent class.
- **Seen.** The built window in Chrome at 4x CPU and the test's slow network, Advanced mode, a project with a picture and its detached sound: tags V1 and A1, the line on A1 only, both solo buttons shown; the link button pressed for the picture, unlinked and relinked by click; solo pressed; layout shift 0 across link and solo; Add audio track gave V1, A1, A2 and Add track gave V2, V1, A1, A2; Easy mode after reload hides the tag, solo, Add audio track and link; no console errors. The engine's follow, trim, split, guard and solo were driven through `ProjectEngine` in Node.

## 2.24.0 · Edit corners on an applied pin (`ui/pin-corners.ts` new, `engine/pin-edit.ts` new; `engine/project.ts` `clip.pinCorner`; `ui/render-preview.ts` the mount; `ui/inspector-pane.ts`, `ui/tracking.ts` the toggle; `styles/creator.css`, `styles/app.css`)

- **Where it is.** The inspector's Track section has Edit corners, shown only while the selected clip has a corner pin that is not a mesh. The inspector is built once at boot, so the button is always mounted and `tracking.ts` shows or hides it on `clips` and `clip-selection`; the pin's other buttons there (Remove, motion blur, matching) are still written from the selection at boot and so do not appear for a clip chosen later, which is left for the owner.
- **The grips.** `.preview-pin` sits over the stage at `--z-handles`, absolutely placed in percent of the stage (the canvas's own box), built once and patched: an outline polygon and four grips at the pin's corners on the current frame, read with the renderer's own interpolation. A drag moves the grip live and dispatches `clip.pinCorner` once on release (one undo step); a corner moved by hand on this frame is filled with the accent; a double-click puts it back. A move that would fold or cross the corners is checked before dispatch and said in a toast. The transform handles are hidden while the grips are on (`.stage[data-pin="on"]`), as they are for crop.
- **Strings.** Eight phrases in every language: the button, its hint, the grip hint, the four corner names and the fold message.
- **Seen.** `frontend/tests/window/test_pin_link_controls.py` in Chromium: the button hidden with nothing chosen and shown for the pinned clip; turning the grips on and off adds 0 to the layout shift; the bottom right grip on the pin's corner within 3 px; dragged 30 by 20 px it moves and is marked, and Ctrl or Cmd+Z puts it back within 2 px.

## 2.24.0 · Track workspace: When the track is lost, and Perspective by default (`ui/planar-workspace.ts` `DEFAULTS`, `fourCornered`, `paintSettings`, the settings change handler, `loadTrack`, `paintStrip`, `render`)

- **When the track is lost.** A select in the track settings: Stop (the default; nothing is written) or Hold last position (`settings.lost = "hold"`). Changing it does not ask to start the track afresh, since the engine leaves it out of the track's signature. A finished track with held frames says how many.
- **Confidence strip.** Held frames are drawn over in `--ink-faint` across the bar, frames the engine refitted in perspective as a 2 px line in `--cue` along its top; its title explains the colours. The strip's own green, amber and red are the existing literals.
- **Perspective.** `perspective` left out of `DEFAULTS`: a new layer leaves it unset, the engine decides (four corners: on), and the box shows that, kept in step in `render` as the shapes change; ticking or unticking it sets it for good.
- **Seen.** In Chromium: a rectangle drawn shows Perspective ticked, the select offers Stop and Hold last position with Stop chosen, and Hold is taken without a prompt.

## 2.24.0 · a FormVFX live comp in the bin (`ui/vfx-link.ts` new; `ui/media-pane.ts` import and the card; `ui/timeline-pane.ts`; `engine/project.ts` `media.replace`; `engine/media.ts`)

- **Import.** The Import chip takes a `.fvxlink`: through the system dialog its path goes to the engine, through the browser's file input its contents do. Other files go the way they always have.
- **The card.** A live comp's card says Live from FormVFX in its badge and has Render and replace where a video's proxy button is; proxy, upscale and posting are left off until it is rendered. Render and replace runs the job, shows its progress in the badge, then `media.replace` points every clip on the comp at the new movie, one undo step (unlike `media.relink`, which keeps no history). A failure says so in the badge, with the engine's reason as its title.
- **Seen.** In Chromium with FormVFX's address on a closed port: the card's badge and button, no proxy or post button, and Render and replace ending in "Render and replace failed" with FormVFX named in the title, no console error from it.

## 2.23.0 · Studio, ComfyUI (`ui/comfyui-page.ts` new; `ui/studio-tools.ts` the tab, the empty section, the mount after `reconcileOptions`, `showPage`; `i18n/language-pack.ts`, `text.ts`; `public/locales/ar`, `fa`, `he`, `hr`)

- **Where it is.** A ComfyUI tab beside Local models, with the grid icon. Its section is empty in the Studio markup and filled once by `mountComfyPage`, which keeps studio-tools.ts from growing and owns its own `data-cf-*` names.
- **Check** saves the address (`PUT /api/formbridge`) and asks the handshake. A failure shows the engine's sentence in the page's note; success shows the ComfyUI and pack versions and the device, then loads the workflows. Opening the page checks once per window; after that only Check asks again.
- **Fields from the slots.** A workflow's slot rows are made the first time it is chosen and kept, keyed by workflow and slot, then shown or hidden with the workflow select: nothing is rebuilt when the choice changes, and a typed prompt survives switching away and back. Media slots are selects of the bin's items of the kinds the slot takes, kept current through `bin.subscribe` and `reconcileOptions`; an optional one starts at None. Numbers carry the slot's min, max and step, a seed starts at -1, text is a textarea, choice a select, bool a checkbox.
- **Run in ComfyUI** is disabled for a workflow that is not ready (the note lists what is missing and where it goes) or that requires points, keyframes or a size, which this page does not send yet (the note names those slots). It goes through the page's `job`, so the footer shows progress and Cancel, then `bin.load()`; the note names what was added, and a caption appears in a read-only box.
- **Strings.** Ten phrases, each in the language pack (nine languages), in `text.ts`'s German and Spanish, and as `phrase:` entries in the four shipped locale files. "ComfyUI" is a name and is not translated.
- **Seen.** `tsc --noEmit` and `npm run build` pass; the locale key counts and the language pack's column check pass. The page was not opened in a window, so its layout and the throttled no-flicker check are still to do.

## 2.22.0 · Studio, Local speech: Voice app on this computer (`ui/studio-tools.ts` the speech page's markup, ENGINE_NOTES, appChoices, saveVoiceApp, loadVoiceApp, loadSpeechEngine, speech-create; `i18n/language-pack.ts`, `text.ts`; `public/locales/ar.json`, `fa.json`, `he.json`, `hr.json`)

- **Where it is.** The Engine list gains **Voice app on this computer**. Choosing it shows four rows that are otherwise hidden: Address (default `http://127.0.0.1:8080`), Key if the app asks for one (a password field, never filled back; its placeholder shows dots while a key is kept), Check, and Model. Voice is the panel's own Voice select. Language, Clone, consent and Expression are hidden; Speed stays.
- **No wrapper.** Each new row carries `data-speech-app` and is shown or hidden on its own, so the rows sit on the panel's existing gap without a nested `.panel-rows` adding padding. The Language label gained `data-speech-language-row` so it can be hidden.
- **Check** saves the address, the model and voice selected, and the key when one was typed (`PUT /api/speech/app`, which clears the field), then asks `POST /api/speech/app/check`. Its models and voices fill the two selects through `reconcileOptions`, with "The app's default" first and the saved choice kept selected even when the app does not list it. Its error, if any, goes to the status line as the engine wrote it.
- **Generate** saves the same way, then runs `/api/speech/app/speak` with the text and speed through the page's `job`, and the result goes down the existing path: `bin.load()`, then `clip.add` on the first audio track at the playhead.
- **Opening the engine does not call the app**: it reads the stored settings only, so a closed app costs nothing until Check or Generate.
- **Strings.** Seven phrases, each in the language pack (nine languages), in `text.ts`'s German and Spanish, and as `phrase:` entries in the four shipped locale files.
- **Seen.** `tsc --noEmit`, `npm run build`, and the page in headless Chromium at 4x CPU and a slow network against a scratch engine and a stand-in app: the rows for each engine, Check filling Model and Voice, Generate sending the chosen model, voice and speed and adding the clip at 0 on the Audio track, a LAN address refused in words, and back to Kokoro. With keyboard and click input, no layout shift through Pocket TTS, Chatterbox, the voice app and Check. Not seen: a real voice app, the Tauri window, the translated rows on screen.

## 2.21.1 · Storage chooses the models folder (`ui/start-screen.ts` renderStorage, modelsLine, the storage branch of show; `i18n/en.json`, `de.json`, `es.json`)

- **What it adds.** The home screen's Storage view gains a line under the usage summary, `Models folder: <folder> · <free> free on disk`, with `used after formcut restarts`, `set by FORMCUT_MODELS_DIR` or `cannot be reached, so the default folder is in use` after it when that holds. Three chips in the view's actions row: **Choose models folder** (the engine's own folder dialog through `/api/system/choose` with `kind: "folder"`, then `PUT /api/storage/models-folder`), **Use the default folder** (`{"folder": null}`), and **Copy downloaded models** (`POST /api/storage/models-folder/copy`, followed with `waitJob`, progress in the status line).
- **No re-render.** `modelsLine` writes one `p.models-line` made once by `child()` and changes its text only when it differs, as `emptyNote` does; the chips are made once per visit to the view and only their `disabled` changes. The chips start disabled until the first answer, so nothing can be pressed against a folder not yet read. Seen in Chromium at 4x CPU and a slow network: no layout shift from opening Storage through Choose, Copy and Default.
- **While copying** all three chips are off, and a copy finishing after the person left the view does not write into another view's status line.
- **Strings.** Eleven `home.models*` keys in English, German and Spanish. `home.modelsArea` matches the engine's area label `models folder` for `text()`.
- **Seen.** `tsc --noEmit`, `npm run build`, and the view in headless Chromium against a scratch engine: the line, the three chips' states before and after a folder is set, a copy that lands the file, and the default again. The system folder dialog cannot open headless, so the folder was sent with the same request the chip sends. Not seen: the Tauri window, Windows' folder dialog, the German and Spanish lines on screen.

## 2.21.0 · Blend mode and Timeline height menus take the same cap and hint

- **Why.** The two other menus that open at a point, under a button inside the window (Blend mode in the inspector, the timeline's height chip), had the same uncapped `.dropdown` card; Blend mode, opened low in the inspector of a short window, ran off the bottom. Both now `fitMenu` once and open through `openUnder(menu, box.left, box.bottom + 4)`, so they keep their place under the button, take `menuCap` from that top while hidden, and show the hint. They do not flip above the button. `aria-expanded` follows open and close as before.
- **Removed.**

```ts
    const box = blendBtn.getBoundingClientRect(); blendMenu.style.left = `${box.left}px`; blendMenu.style.top = `${box.bottom + 4}px`; blendMenu.style.minWidth = `${box.width}px`;
    blendMenu.hidden = !blendMenu.hidden; blendBtn.setAttribute("aria-expanded", String(!blendMenu.hidden));
```

```ts
      const box = size.getBoundingClientRect(); heights.style.left = `${box.left}px`; heights.style.top = `${box.bottom + 4}px`;
      heights.hidden = !heights.hidden; size.setAttribute("aria-expanded", String(!heights.hidden));
```

## 2.21.0 · the title bar's menus keep under the bar, take a cap and show a more-below hint (FORM-MENU-OVERLAP-FIX 1.2.0)

- **The fault.** File (titlebar.ts), Edit and View (editor-actions.ts), Extensions (extensions.ts), Help (help-menu.ts) and Panels (workspace-layout.ts) each set `top` to their button's bottom and showed the `.dropdown` card, which had no `max-height` and no overflow. The button's bottom is 8 px above the title bar's bottom edge (32 against 40), so every one opened over the bar's lower edge, and a menu taller than the room below ran off the bottom of the window with its last rows out of reach.
- **One helper (ui/menu-fit.ts).** `openUnder(menu, x, y, fromRight)` takes the larger of `y` and the `.titlebar` bottom as the top, sets `max-height: menuCap(top)` (three quarters of the window, never past `innerHeight - top - 4`) while the card is `visibility: hidden`, resets the list's scroll, measures the width, clamps `left` into the window, sets the hint with `showMore(menu, true)`, then shows it. Panels passes `fromRight` with `innerWidth - 12`, the same place its old `right: 12px` gave. On `resize` an open menu's `max-height` is worked out again from the top it opened at; no row is rebuilt.
- **The hint.** `fitMenu(menu)` moves the rows once, where each menu is built, into `.dropdown-list` (the scroller, which carries the mask) and adds `.dropdown-more` (the pill) to the card, so the rows fade into the card's own `--float` and the card's border and shadow stay whole. The list's `scroll` runs `showMore`; the Extensions menu runs it again after `paintMenu` adds command rows. The File menu's recent projects are written into the list (`fileMenu(rows, ...)`). The CSS is FormVis 2.8.4's with this app's names: `.dropdown-list`, `.dropdown-more`, `has-more`, `no-fade`, the registered `--menu-more`, and the card's own `--float`, `--edge-strong` and `--ink-soft` for the pill. The `#000` in the mask is an alpha stop, not a colour on screen.
- **Nothing else reads these cards' children or `scrollTop`**: every lookup is a `closest` or a `querySelector`, which still finds the rows inside the list. formcut has no right-click menu: the one `contextmenu` listener (inspector-pane.ts, the keyframe button) sets an interpolation and opens nothing.
- **Removed.** The placement each menu had:

```ts
    menu.style.left = `${rect.left}px`;
    menu.style.top = `${rect.bottom + 4}px`;
    menu.hidden = false;
```

```ts
    button.addEventListener("click", () => { const rect = button.getBoundingClientRect(); menu.style.left = `${rect.left}px`; menu.style.top = `${rect.bottom}px`; if (menu.hidden) for (const probe of probes) probe(); menu.hidden = !menu.hidden; });
```

```ts
    menu.style.left = `${rect.left}px`;
    menu.style.top = `${rect.bottom}px`;
    menu.hidden = !menu.hidden;
```

```ts
  panels.title = "Panels"; panels.addEventListener("click", () => { const box = panels.getBoundingClientRect(); menu.style.right = "12px"; menu.style.top = `${box.bottom}px`; menu.hidden = !menu.hidden; });
```

The third block was in both extensions.ts and help-menu.ts; titlebar.ts also passed `menu` to `fileMenu(menu, projects)`.

## Unreleased · Settings, About, Third-party notices

- **The button.** About gains Third-party notices, which reads `GET /api/notices` once and shows it in the scrolling snippet style the OpenH264 licence already uses (`.notices-text`, 240 px high). A build without the file says so in place of the text. The About line now says NOTICE holds the media and model credits and the licences are below, in English, Spanish and German and in the Arabic, Persian, Hebrew and Croatian locale files.

## 2.20.0 · every FormVis token name resolves here, from formcut's own tokens

- **Names only (styles/tokens.css, one `:root` block after the others).** formcut keeps its own palette, its own names (`--ground`, `--pane`, `--cue` and the rest) and its 30 generated profiles. The 154 names of FormVis's `tokens.css` all resolve now: 6 were already declared here and keep formcut's values (`--font-ui`, `--font-mono`, `--z-base`, `--z-raised`, `--z-overlay`, `--z-toast`); the other 148 are new. No value of an existing name changed and no rule was touched.
- **From formcut's tokens where one corresponds, so every profile carries them.** Each alias is a `var()` of the formcut name, so a profile's block and a chosen accent (written inline on the root) reach the FormVis name too. Surfaces by value in the default profile: `--bg-primary` is `--pane` (both `#111111`), `--bg-secondary` and `--bg-node` are `--float`, `--bg-tertiary`, `--bg-input` and `--surface-field` are `--control`, `--border-light` and `--line-2` are `--control-press` (both `#34333a`). By role: `--surface-0` the ground, `--surface-1` the inset, `--surface-raised` the raised pill (`--raise`), `--group-head` the tab strip (`--head`), `--line-0` the rim, `--line-1` and `--border-color` the edge, `--line-3` `--raise-edge` (the same mix FormVis makes), text to `--ink`, `--ink-soft`, `--ink-faint`, the accent family to `--cue`, `--cue-hover`, `--cue-soft`, `--cue-soft-hover`, `--cue-line`, `--cue-ink`, `--cue-veil` and `--on-cue`, `--danger` to `--fault`, `--bg-scrim` to `--veil`, spacing and radii to `--sp-*` and `--radius-s/m/l` where the pixel values are the same, the four media handles to the clip tag colours, `--z-chrome` to `--z-sticky` and `--z-menu` to `--z-dropdown`. Every other name has FormVis Studio Dark's value; FormVis's own `--accent-intensity` formulas are not repeated, since formcut has no intensity setting.
- **Two names were already read here with a fallback, and keep what they drew.** `app.css` reads `var(--warn, #e0806a)` (an export warning, a failed proxy) and `var(--surface-2, rgba(255, 255, 255, 0.03))` (the planar workspace's dope sheet and curves). Defining them with FormVis's values would have recoloured those; they are declared with the fallbacks' values, so nothing on screen moves. `--glass-bg`, which FormVis mixes from `--surface-2`, mixes from `--float` here.
- **Checked.** Before and after builds of the window and of the browser demo, screenshotted at 1440 by 900 in the default dark (Studio), Light, Deep Ocean and AMOLED Black: all 16 pictures byte-identical. The computed values of formcut's 62 own names are the same before and after in all eight; all 154 FormVis names resolve after, in all eight.

## 2.19.0 · the panel is module 2.2.1

- **The change.** Every file of `frontend/src/dock/` copied unchanged from FormVis commit 23b01889, `MANIFEST.json` included; `DOCK_VERSION` in `setup/agents.py` and the version `tests/test_dock_module.py` expects are 2.2.1. Only `CONTRACT.md` and `strings.ts` differ from 2.2.0: the guide's two sentences for a computer with Claude Code now say that Codex, Cursor and Antigravity each get a button when they are on the computer. formcut does not translate the panel's sentences, so there was nothing more to translate. `tests/test_dock_module.py`, `tests/test_dock_tabs.py` and `setup/agents.py sync --check` pass.

## 2.19.0 · the agent sentence names all four programs

- **The change.** The one sentence in the window that lists the agent programs (`conn.agents.hint` in Settings, Connections) now reads "Claude Code, Codex, Cursor, Antigravity or any MCP client", in the order the family uses, in `en.json`, `es.json`, `de.json` and the nine languages of `language-pack.ts`, whose row is keyed by the English sentence and so changed with it. `tests/test_runtime_locales.py` passes. No native speaker has read the twelve translations.
- **Program path.** formcut has no Preferences field for where Claude Code is; each program is overridden only by its own variable (`FORMCUT_CLAUDE_BIN`, `FORMCUT_CODEX_BIN`, `FORMCUT_CURSOR_BIN`, `FORMCUT_ANTIGRAVITY_BIN` in `backend/app/dock_tabs.py`), all four already given to the finder first, so there was nothing to add.

## Unreleased · the panel is module 2.2.0, and Antigravity is its fourth agent tab

- **Why.** The family's panel now takes its agent kinds from each app's adapter, which is what lets an app offer a fourth program. formcut's engine already starts `agy` in a tab (see the engine log), so the panel gets the tab.
- **The folder (`src/dock/`).** Copied byte for byte from FormVis: 16 entries with `MANIFEST.json`, `agents.ts` is new. `setup/agents.py` expects 2.2.0 and the test holds the count. Nothing in the folder is edited here.
- **The adapter (`src/dock-adapter.ts`).** Typed `DockAdapter<"antigravity">`; `tabs().builtin` ends with `antigravity`; `agentStatus()` returns the `antigravity` key; a tab row of that kind keeps its kind. For a program that is not found, or is found and does not start, the engine's own sentence is passed on as the status `note`, so the panel says where formcut looked.
- **Studio, Agent terminal.** A third button, Connect Antigravity, beside Connect Claude Code and Connect Codex; it posts `antigravity` to the same route and shows the same line. The sentence has no entry in the seven language tables yet, so it shows in English.
- **Checked.** `tsc --noEmit` with formcut's flags (clean except `@huggingface/transformers`, which this machine does not have) and the dock folder under the strict set of `CONTRACT.md` (exit 0), both through FormVis's `node_modules`. The engine side was run with a stand-in `agy` (engine log).
- **Not checked.** Nothing was looked at in a browser in this pass: not the new tab's button and row, not the note, not the Studio button. No production build, no desktop shell, no `npm install`.

## Unreleased · the terminal is the family's panel, at the bottom or the right of the window

- **Why.** Every Form app shows the same terminal panel from one shared module. formcut had one shell on a page of Studio, bound to one socket, and its own outside-agent dialog. Both are replaced by module 2.1.0 (`frontend/src/dock`, 15 files copied byte for byte from FormVis at 8bbdf61b and never edited here; `setup/agents.py sync --check` fails, naming the file, when one differs from `MANIFEST.json` or imports from the app).
- **Where it sits (styles/dock-tokens.css, main.ts).** The panel is a third in-flow child of `#app`, after `.workspace`, and its row or column is a track of `#app`, not of the workspace: `workspace-layout.ts` rewrites the workspace's own grid on every pane change and stores it per interface profile, so a fourth member there would have to be taught to all of that. The title bar keeps the full width; the right column runs from under it to the bottom edge. The `#app` rule is written `:root #app` because the adapter is imported by modules that load before `app.css`, so source order cannot be relied on. In the compact layout the tracks are zero and the panel is not shown. With a right-to-left language `#app` itself is left to right and its other children are set back, so the column stays physically on the right, where the module's grip and drag expect it. The panel sits on `--z-range`, above the workspace's dividers (`--z-handles`): in a right-to-left window one of them lay over the panel's left edge and took the grip's drag.
- **Limits.** `keepHeight: 440` and `keepWidth: 940` (the width `compact.ts` says the three panes need), `maxHeightShare: 0.45`, `maxWidthShare: 0.4`. When the window cannot give 320 px beside 940 the panel stays at the bottom.
- **Before the first paint (index.html).** A second function in the boot script reads `formcut.dock` and writes `data-ft-dock`, `data-ft-dock-side`, `data-ft-dock-h`, `data-ft-dock-w`, `--ft-dock-size` and `--ft-dock-wsize` with the same limits, so the track is there in the first frame. It is its own function because the appearance one returns early when no appearance is stored.
- **The adapter (dock-adapter.ts).** Tabs by id through `/api/terminal/tabs`; each socket buys a one-time ticket first and is reopened up to five times, with the screen reset before a second replay. Kinds offered: shell, Claude Code, Codex, Cursor. No Chat: the engine has none, so the ask line opens Claude Code with the sentence. `storage.key` is `formcut.dock`, unused before, and there is no older key to move. The chord is Ctrl+J or Cmd+J on every platform, as formcut's own `mod` is; neither did anything before. It is refused while a modal, Studio, Settings or the start screen covers the editor and in the compact layout, formcut's rule for its own shortcuts. `passKey` names no key.
- **Keys.** The module stops keys at its roots in the bubble phase. `keymap.ts` listens on `window` in the capture phase, so its target test now names `.ft-dock, .ft-consent, .ft-tour`.
- **The question.** `agentLoop` in ui/extensions.ts hands a `consent` request to `agentQuestion` and no longer answers it itself; the family's dialog answers at the same route. Waiting questions are read at load from `/api/agent-access/waiting` and again 13 s and 27 s later: seen in the window, a question asked within 25 s after a reload did not always arrive through the request loop, and the second or third read showed it (11 s and under 28 s in two runs). The withdrawal long poll runs only while a question is open. `offers`, `always`, `expires` and `notes` are the engine's. Always allow is stored by the engine, so the adapter never calls `storedChoice.set` for it.
- **Studio's Agent terminal page** keeps its paragraph, the status line and Connect Claude Code and Connect Codex; Open shell closes Studio and opens the panel on a shell. A title bar button (`titlebar.dock`, off in Easy, on in Advanced) toggles the panel.
- **xterm** 5.5 to 6.0.0 and the fit addon 0.10 to 0.11.0, pinned, as the module expects; the two lockfile entries were written by hand from the registry's published integrity values.
- **Removed.** ui/agent-access.ts (70 lines, the scrim dialog), its four rules in extensions.css, the three `.term-*` rules in app.css, and the page's terminal:

```ts
function show(tool: string, agent: string, notice: string): Promise<Answer> {
  dialog ??= build();
  const parts = dialog;
  const note = t("access.dialog.note").replace("{agent}", agent || t("access.someone")).replace("{tool}", tool);
  ...
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") { event.stopPropagation(); done("deny"); } };
    parts.deny.onclick = () => done("deny");
    parts.once.onclick = () => done("once");
    parts.always.onclick = () => done("always");
```

```ts
      term = new Terminal({ cursorBlink: true, fontFamily: ..., fontSize: 13, theme: { background: styles.getPropertyValue("--ground").trim() || "#121617", foreground: ..., cursor: ... } });
      term.onData((data) => { termSocket?.send(data); });
      term.onResize(({ cols, rows }) => { termSocket?.send(JSON.stringify({ resize: [cols, rows] })); });
    const socket = new WebSocket(`${protocol}://${location.host}/api/terminal/ws?cols=${term.cols}&rows=${term.rows}&ticket=${encodeURIComponent(ticket)}`);
    socket.onmessage = (event) => { term?.write(String(event.data)); };
    socket.onclose = () => { if (termSocket === socket) closeShell(); term?.write("\r\n[" + text("shell closed") + "]\r\n"); };
```

```css
.term-pane { height: min(60vh, 480px); background: var(--ground); padding: var(--sp-2); }
.agent-access .modal-panel { width: min(420px, 90vw); border: 1px solid var(--edge); }
.agent-access-notice { color: var(--fault); }
```

- **Slip.** The commit that added the module folder also carried the staged removal of ui/agent-access.ts, one commit before the code that stopped importing it; the two commits belong together.
- **Not here.** The module's sentences are in no language table and show in English. The strings `access.dialog.title`, `access.dialog.note`, `access.someone`, "Close shell", "shell closed" and "The shell could not be opened" are no longer used and are still in the tables.

## Unreleased · the window holds the key, and answers outside agents

- **The key (engine/window-key.ts, engine/local-transport.ts).** `keyReady` is made once when `local-transport` is imported: the shell's `window.__FORMCUT_WINDOW_KEY` first (then deleted); else the key kept in `sessionStorage`, kept only if `POST /api/window/ticket` accepts it; else `POST /api/window/key` once, kept in `sessionStorage`. The page already sent every same-origin `/api/` write through one `window.fetch` wrapper (it added `x-formcut-local`); the wrapper now waits for `keyReady` and adds `X-Formcut-Window-Key` to every same-origin `/api/` request, so the raw `fetch` calls across the interface and `api()` all carry it, including the window's request queue. A search of `frontend/src` finds no `XMLHttpRequest` or `sendBeacon`; the one `EventSource` (`/api/orchestration/events`) is a plain read; the one `WebSocket` (the Agent terminal) now asks `socketTicket()` and opens with `&ticket=`. A paired phone gets no key (the bootstrap is 404 through the network listener) and keeps writing with its device cookie.
- **The question (ui/agent-access.ts).** The consent dialog is built once, hidden, when the extensions view is built, and shown by removing `hidden`; the answer clears it. It reuses the modal scrim and panel (`--z-overlay`, `--pane`, `--veil`), an inline SVG in `currentColor` tinted `--cue`, buttons Deny, Allow once, Always allow (focus on Deny, Escape denies), one question at a time. The window's request loop (`agentLoop` in ui/extensions.ts) answers the engine's new `consent` action with it. The engine's one-sentence notice for a choice changed outside the app shows in `--fault` under the question.
- **Settings, Connections, Outside agents.** One select (Ask each time, Allowed, Blocked) through `PUT /api/agent-access`, and a status line for the notice, for a missing keychain, or for the engine's refusal. Strings in en, de, es and the four shipped locales.
- **Checked.** Engine on 30200 and Vite on 30210 (a throwaway config outside the repo proxying to the engine and stamping the dev Origin), headless Chrome 1440 by 900, empty project folder: the page booted, the global was gone, the key was kept (43 characters), `project.create` from the page's `fetch` gave 200; a load and two reloads made one bootstrap request (200) and two tickets, no 403 anywhere, every page write carried the key. Two stdio MCP calls under ask: the dialog opened each time with "mcp wants to run formcut_create_project.", focus on Deny, z-index 700; Deny refused, Allow once created the project; 7077 elements before, during and after, the same dialog node throughout. Under AMOLED Black the panel is `#000000` with text `#ededed` and a `#262626` edge (screenshot looked at). No console errors. `tsc --noEmit` clean. A long-poll left by a page that was reloaded can take a question in the 25 s after the reload; the question is then refused when nobody answers (seen once in this run, avoided by waiting 27 s).

## Unreleased · AMOLED Black, a true-black profile for OLED screens

- **Profile (setup/gen_appearance.py, themes.css).** `amoled`, "AMOLED Black", the 30th palette, after High Contrast. It is a second `FIXED` row beside Studio, because the ladder cannot give black ground with grey fields. Ground, inset, pane, track beds and screen are `#000000`, since a black pixel is off on an OLED screen and panes are told apart by their rims. `--control`, `--float` and `--timescale` are `#141414`: fields, menus and the ruler have that fill as their only outline and would vanish at black. Hover and press are `#1f1f1f` and `#2a2a2a`, one step above the field. `--edge` `#262626`, `--edge-strong` `#3a3a3a`, ink `#ededed`, `#a6a6a6`, `#858585` (17.9, 8.6 and 5.7 to 1 on black; faint is 5.0 to 1 on `#141414`). The accent is Studio's orange, unchanged. themes.css was regenerated by the script; the other 29 blocks came out byte for byte the same.
- **The flag (appearance.ts).** `Profile.oled`; `paint` sets `data-oled` on the root for an oled profile and removes it for every other, touching the attribute only when it changes, so a switch is one attribute and no node is rebuilt.
- **Pre-paint (index.html).** The boot script sets `data-oled` beside `data-theme` from its own one-row table of oled ids, so a reload is black from the first frame. A one-rule style paints the root black when `data-oled` is set: in the dev server the stylesheets arrive with the module, and until then the window was white for about 27 s under a 4x CPU and slow network profile.
- **True-black exceptions (tokens.css, app.css), on `data-oled`, never the theme id.** `--rim` takes `--edge`: it mixes the ground with black, which on black hides every pane outline. The title bar's gradient from `--float` to `--pane` drew `#141414` across its top; it takes `--pane`. Measured in the window (every element over 12,000 px2 with a non-black fill, start screen and editor): after these two rules only the ruler (`#141414`, kept), effect thumbnails while their pictures load, and chosen tabs and the accent tints remain.
- **Checked.** Engine and Vite dev server on loopback, headless Chrome 1440 by 900, 4x CPU, 150 ms and 1.6 Mbit/s, cache off. Cold load and hard reload with `amoled` saved (both land on the start screen): 70 corner and centre samples at the window and the places of the title bar, rail, panes, timeline tabs, ruler and lanes; every frame after the navigation is `#000000` at all 70 (the cold load's one white frame, 0.04 s after the request, is the blank page before the first byte could arrive). Live switch in a new project, Studio to AMOLED Black and back through `setTheme`: 0 nodes added or removed, 7308 elements with the same identity, 0 bounding boxes moved, `data-oled` on and then off; of 65 editor samples under AMOLED, 60 are `#000000` and the rest are the ruler and a field (`#141414`), the playhead marker and a tab label. `tsc --noEmit` clean; tests/test_theme_contrast.py passes with 30 profiles. Hover contrast was not looked at in a screenshot.

## Unreleased · review fixes in the window

- The Project page of Settings refilled its frame-rate field with the raw number each time it was shown (29.97002997002997); it now shows the rate's label, as the field does when Settings is built. The card's `data-proxy-action` attribute is escaped like every other value put into the card's markup.

## Unreleased · 23.976, 29.97, 59.94 and 119.88 in the format sheet

- **What changed.** The engine now takes the four NTSC rates as exact ratios (engine log), so the format sheet offers them beside the whole rates: 23.976, 24, 25, 29.97, 30, 50, 59.94, 60, 100, 119.88, 120. Each button carries the nearest number to the ratio (30000 / 1001) and is labelled by `rateLabel` in the new `engine/rates.ts`. `project.settings` in `creator-commands.ts` took only whole rates; it now reads the value through `exactRate`, which turns 29.97 typed in the Settings or Studio frame-rate field into 30000 / 1001 and refuses anything that is neither a whole rate up to 120 nor an NTSC rate. Both fields take decimals (`step="any"`) and show the label, and the preview's header reads "29.97 fps", not the long float. No strings were added: the rates are their own labels.
- **Checked.** The window test now makes projects at 100, 29.97 and 119.88 from the sheet and waits for the preview's header to read that rate; `tsc --noEmit` clean, `npm run build` passes.

## Unreleased · Make proxy on a media card, Proxies in Settings, and the proxy badge shows

- **What was missing.** The engine has built proxies since P1 to P4, but a person could neither ask for one nor switch them off: `POST /api/media/{id}/proxy` and `/api/proxies/settings` had no caller in the window. The P9 badge on video cards never showed either: `cardFor` appended it, then set `card.innerHTML`, which removed it, so `paintProxies` found no badge and never asked the engine (a session with a video card and a proxy built made no `GET /api/media/{id}/proxy` at all).
- **What changed.** The badge is appended after the card's markup, starts hidden, and is clipped with an ellipsis so it stops short of the duration chip on a 96 px card. Video cards gain a `bin-proxy` button (the layers icon, under the view button, shown on hover as the others are). Its title is Make proxy, or Rebuild proxy once a proxy is ready, stale or failed; it is disabled while one is queued or building; a click posts to the card's proxy route with no size, so the engine builds at the size chosen in Settings. A refused request marks the badge failed with the engine's message as its title. Settings, Playback gains a Proxies group (the `proxy.title` and `proxy.hint` strings that were already translated): Preview from proxies (a checkbox) and Proxy size (960, 1280 or 1920 px, listed from the engine's `sizes`). Both are read from the engine each time Settings opens and posted on change; a refusal shows its message under them and re-reads the engine's values.
- **Strings.** `proxy.make`, `proxy.rebuild`, `proxy.use` and `proxy.size` in en, de, es and the four shipped locale files (ar, fa, he, hr), and language-pack rows for the other nine languages, with rows for the Proxies title and hint, which had fallen back to English there.
- **Checked.** `frontend/tests/window/test_review_controls.py` against the built window and a real engine: Make proxy posts and answers 202, the badge reaches `ready` from the engine's polling, the button then reads Rebuild proxy; unticking the box and choosing 1920 in Settings leave the engine at `{"enabled": false, "size": 1920}`; no console error in either. Looked at in screenshots at 1440x900. `tsc --noEmit` clean, `npm run build` passes, locale key counts match.

## Unreleased · 100 and 120 fps in the format sheet

- **What changed.** The new-project format sheet offers 100 and 120 beside 24, 25, 30, 50 and 60, the rates a high-frame-rate camera records at; the numbers are their own labels, so no strings were added. The Project settings frame-rate field stopped at 240 while the engine refuses anything over 120, so it now stops at 120.
- **Fractional rates.** Not in this change; added in "23.976, 29.97, 59.94 and 119.88 in the format sheet" above.
- **Checked.** `test_a_project_made_at_100_fps_previews_at_100` in the window test picks 100 in the sheet, creates the project and waits for the preview to read 1080 x 1920 · 100 fps. Playback and export at 100 and 120 are checked in the engine's tests.

## unreleased (after 2.15.8) · input colour and LUT sampling in the Color section

- **What changed.** The Color section opens with "Input color": a "Shot in" list (Rec.709 as decoded, then Canon Log 3 and Canon Log 2 with Cinema Gamut, S-Log3 with S-Gamut3.Cine, V-Log with V-Gamut, LogC3 with ALEXA Wide Gamut) that sets the clip's `inputColour` through `clip.creator`. When the media record carries `inputColourSuggestion` (the engine read a Log name in the file's metadata) and the clip is not already set to it, a line says "The file says it was shot in ..." with a "Use it" button; nothing is applied until it is pressed, because none of the camera makers documents those tags and a wrong guess would grade every frame. A "LUT interpolation" row (trilinear, tetrahedral) shows when the clip has a LUT and sets `lutInterpolation`; trilinear stays the default, so existing projects render as before.
- **Strings.** Thirteen keys under `color.input*` and `color.lut*` in en, es and de and in the four shipped locale files, and eight rows in the language pack for the other nine; the five camera names are the same in every locale (they name recording formats; NOTICE lists the marks).
- **Mounted DOM.** The new rows are part of the section's one `innerHTML` at build; `refill` sets their values and `hidden` in place, and the section also refills when the media bin changes, so a suggestion that arrives with the bin shows without reselecting the clip.
- **Checked.** `tsc --noEmit` clean, `npm run build` passes, en/es/de key counts 1523 each, the language pack has no row of the wrong width, `tests/test_runtime_locales.py` passes. Not looked at in a browser.

## 2.15.6 · a duck or a volume key is heard on the next play

- **What was wrong.** `audioSignature` decides when playback asks the engine for a new mix, and it named neither `volumeKeys` nor the clip's volume keyframes. Pressing Duck (which writes `keyframes[].props.volume` onto the music clip) or editing a volume key left the old mix playing until some other audio field changed.
- **What changed.** The signature carries `volumeKeys` and, for each keyframe that sets `volume`, its time, value, easing and handles. Keyframes on the picture alone still cost no mix. The engine's mix now applies those keyframes (engine log, 2.15.6), so the window plays what the export writes.
- **Checked.** `tsc --noEmit` clean and `npm run build` passes; not looked at in a browser.

## 2.15.5 · ruler ticks sit on frames whose timecode ends in :00

- **What was wrong.** With `formatTimecode` counting frames at the exact rate, the ruler's ticks, placed every 2.000 s of clock time, fell inside the last frame of each labelled second at fractional rates: at 29.97, 23.976 and 59.94 fps they read 00:00:01:29, 00:00:03:29 and so on (00:00:01:23 and 00:00:01:59 at the others).
- **What changed.** `project.ts` gains `RULER_TICK_SECONDS` (2) and `rulerTickTime(index, fps)`, the start of the frame `index * 2 * rounded rate` on the exact grid (`index * 2 * round(fps) / fps`), so each tick sits on the first frame of an even second of non-drop timecode and reads :00, 0.1 % right of the clock second at fractional rates. The pane builds every tick, including those added when the timeline grows, through it, keeps each tick's time in `data-t`, and zoom places ticks from that time instead of `index * 2`. Integer rates are unchanged.
- **Checked.** `tests/test_timecode_grid.py` lifts `formatTimecode` and `rulerTickTime` from `project.ts` into Node: 1900 ticks (over an hour) at 23.976, 29.97, 59.94, 24, 25 and 30 fps each read HH:MM:SS:00 for their even second, and a source check that no tick in `timeline-pane.ts` is placed at `i * 2` or `index * 2`. Red on the previous commit (`rulerTickTime` did not exist, and the pane placed ticks at `index * 2`). `tsc --noEmit` clean; not looked at in a browser.

## 2.15.5 · the timecode counts frames on the grid a frame step moves on

- **What was wrong.** 2.15.4 made `transport.step` move on the exact frame grid (`floor(playhead * fps + 1e-6) + n`, divided by fps) but counted the timecode's frames at the rounded rate. At 29.97, 23.976 and 59.94 fps the two grids part by one frame every thousand frames, so one step in about a thousand showed a two-frame jump (steps 1000, 2000, 3000 and on).
- **What changed.** `formatTimecode` takes the frame index at the exact rate, as the step does, and still labels it in non-drop-frame hours, minutes, seconds and frames of the rounded rate. The project has no drop-frame display, so none was added; at fractional rates the label runs behind the clock by 0.1 % as non-drop-frame timecode does. A rate of 0 or less falls back to the rounded one.
- **Checked.** `tests/test_timecode_steps.py` lifts both functions from `project.ts` and runs them in Node: 18000 steps forward and 18000 back at 24, 25, 30, 60, 23.976, 29.97 and 59.94 fps. Before the change the three fractional rates each had 36 jumps; after it none do, and 1.2 s and 4.1 s at 30 fps still read :06 and :03.

## 2.15.4 · an undone audio edit cancels the mix it started

- **What was wrong.** During playback an audio edit starts a mix render for the new signature B while the old buffer A keeps playing. Undoing before B finished brought the signature back to A, so `needsMix` said no and `prepare` was never asked; B then finished, was still `pending`, and was installed and played while the timeline was A, until the next edit or transport change.
- **What changed.** `needsMix` also answers yes while a render for another signature is in flight, and `prepare`, called with the signature already loaded, aborts that render and clears `pending`. Buffer A keeps playing.
- **Checked.** A copy of `audio-playback.ts` under `node --experimental-transform-types` with the API, fetch and AudioContext stubbed, driven the way `render-preview.ts` drives it (prepare only when `needsMix`): render A, edit to B, undo to A, let B's job finish. Before the change B's buffer was played; after it only A's.

## 2.15.4 · removing or adding a timeline applies the active one's format

- **What was wrong.** With more than one timeline each can keep its own width, height and frame rate. `timeline.activate` applies the active one's format, but `timeline.remove` did not: removing the active 1080x1920 60 fps timeline made timeline 0 active while the preview, exports and timecode kept 1080x1920 at 60 fps. `timeline.add` and `timeline.import` likewise kept the previous timeline's format, and all three kept clip ids from the old timeline in `selection`.
- **What changed.** After those three creator commands the engine sets width, height, fps and aspect from the new active timeline, falling back to the project's base format, as `timeline.activate` does, and clears `selection`.
- **Checked.** A copy of the engine under `node --experimental-strip-types`: after activating a 1080x1920 60 fps timeline, adding one gives 1920x1080 30 with an empty selection, and removing the 60 fps one while active gives 1920x1080 30, aspect 1920:1080.

## 2.15.4 · a tab drag released off the strip ends

- **What was wrong.** The timeline tab drag listened for `pointerup` and `pointercancel` on the strip only, without pointer capture, so a press on a tab released below the strip never ran `release`. The `pointermove` listener stayed, and moving across the tabs afterwards with no button pressed dispatched `timeline.move` and reordered timelines.
- **What changed.** The move handler releases the drag as soon as it sees a move with the primary button up.
- **Checked.** `tsc --noEmit` is clean. Not verified in a browser.

## 2.15.4 · easing grips follow the pointer and can be undone

- **What was wrong.** In the graph's grip drag, `const index = list.findIndex(...)` shadowed the lane `index`, so `rangeOf(block.prop, clipsOn(index))` read the clips of the track whose number was the keyframe's position, and the handle's y mapping was wrong. Every move dispatched `quiet: true`, including the first, so no history step was pushed and the reshape folded into the previous undo step or could not be undone.
- **What changed.** The key's position is `keyIndex` (and the drag returns when the key is not found), so the range uses the lane's own clips; the first move dispatches without `quiet`, as `dragAlong` does, and later moves stay quiet.
- **Checked.** `tsc --noEmit` is clean. Not verified in a browser.

## 2.15.4 · Delete on box-selected keyframes deletes only the keyframes

- **What was wrong.** `timeline-pane.ts` and `track-keyframes.ts` both listen for Delete and Backspace on the window in the bubble phase, and the timeline's listener was registered first, so with keyframes box-selected and a clip selected (the usual case) Delete removed the clip and then the keys. The keyframe selection was also never cleared, so a later Delete meant for a clip also stripped stale keys.
- **What changed.** The keyframe listener runs in the capture phase and stops the event once it has deleted keys; it still returns early when no keys are selected, so the clip Delete is unchanged then. The selection is cleared on "clip-selection" and "timeline" events.
- **Checked.** `tsc --noEmit` is clean. The timeline pane is built in `main.ts` before `installEditorActions` installs the key layouts, so this listener also runs before a layout that binds Delete or Backspace (the Final Cut Pro layout's ripple delete). Not verified in a browser.

## 2.15.4 · a left trim stops at the start of the media

- **What was wrong.** Dragging a video or audio clip's left edge had no lower bound from its source, and `clip.trim` clamped the new source in to 0 instead of refusing. A fresh clip (source in 0) dragged 2 s left started 2 s earlier and was 2 s longer, so every frame played 2 s earlier than before and the tail read past the end of the media. The browser demo (`demo/src/timeline.ts`) already bounds this.
- **What changed.** The drag records `minStart = start - sourceIn / speedAt(clip, 0)` for video and audio clips and clamps the dragged and snapped start to it. `clip.trim` refuses, with nothing recorded, a video or audio trim whose new source in would fall below 0 (`sourceIn + sourceDelta(clip, offset)`). Text, image and other clips without a timed source are not bounded, as before.
- **Checked.** `tsc --noEmit` is clean. A copy of the engine under `node --experimental-strip-types`: trimming a 5-10 s clip with source in 0 to start at 3 is refused; with source in 4 at speed 2, a start of 3 is accepted (source in 0) and 2.9 refused; a text clip extends freely. The drag itself was not run in a browser.

## 2.15.4 · keyframe sampling eases the way the renderer does

- **What was wrong.** `samplePoints` in `engine/keyframes.ts` used the old `easeProgress` (smoothstep or a quadratic for three names, linear for every other mode) and ignored dragged handles, while the renderer (`backend/app/timing.py` `ease`) and the graph (`timing.ts` `easeAt`) use the cubic-bezier handles. At p 0.3, ease sampled 0.216 against 0.513 rendered, overshoot 0.300 against 0.907, snap 0.300 against 0.018. The inspector's values, the preview's move, scale and crop handles, and lanes-mode "add key here" (which writes the sampled value) all used the wrong curve.
- **What changed.** `samplePoints` calls `easeAt(progress, interp, handles)`; the hold early return stays.
- **Checked.** A copy of the engine under `node --experimental-strip-types` against `property_at` from `backend/app/timing.py` under `python3`: every named mode, hold, a `bezier` with handles and a named mode with handles past the 0 to 1 range, at p 0.1, 0.3, 0.5, 0.7 and 0.9, give identical values to six decimals (60 of 60).

## 2.15.4 · timecode shows the frame the playhead is on

- **What was wrong.** `formatTimecode` took the frame as `floor(fraction of the second * fps)`, which floors values such as 5.9999999, so 1.2 s at 30 fps read 00:00:01:05 and 4.1 s read :02. Frame steps added `n / fps` to the playhead without snapping, so stepping drifted off the frame grid: 22 of the first 90 frames showed the wrong number.
- **What changed.** The timecode counts whole frames once, `floor(seconds * fps + 1e-6)` at the rounded frame rate, and takes frames, seconds, minutes and hours from that count. `transport.step` moves from the frame the timecode shows (`floor(playhead * fps + 1e-6) + n`) and divides back, so every step lands on the grid. Floor rather than round keeps a mid-frame playhead on the frame being shown.
- **Checked.** A copy of the engine under `node --experimental-strip-types`: 1.2 s reads :06 and 4.1 s :03; 3000 steps forward and 3000 back at 30 fps give 0 wrong readouts; every frame time `i/30` over ten minutes reads correctly.

## 2.15.4 · range edits cut tails the way a split does

- **What was wrong.** Lift, Extract, Overwrite, Insert, `clip.remove-range`, and Roll and Slide on the clip after the edit moved a cut clip's source by timeline seconds (`sourceIn + offset`) and copied its keyframes and speed curve unchanged. `clip.split` and `clip.trim` already use `sourceTime`, `shiftedCurve` and `retimedKeys`. On a clip at speed 2 from 0 to 10 s, Lift 2-4 gave the tail source in 4 (a split at 4 gives 8), so the tail replayed footage the head had shown, and its keyframe at 8 stayed at 8 instead of 4.
- **What changed.** One helper, `tailOf(clip, offset, duration)`, beside `carveRange`, returns the clip with source in, speed curve and keyframes moved on by `offset` the way `splitOne` does. Every tail and head-trim in those paths uses it; Roll and Slide apply it to the clip after with the delta, and their "source before its start" check uses `sourceDelta` instead of the raw delta.
- **Checked.** A copy of the engine under `node --experimental-strip-types`, speed-2 clip with a key at 8: Lift 2-4, Extract 2-4 and 0-4, Insert at 4 and remove-range 2-4 all give the tail source in 8 and the key at 4, as `clip.split` at 4 does; with a speed curve from 1 to 3, Lift and split both give source in 5.6. Roll +1 on a speed-2 clip after gives source in 6 and the key at 7, Roll -1 gives 2 and 9, and Roll -1 with only 1 s of source before is refused.

## 2.15.4 · range edits leave locked tracks alone

- **What was wrong.** The dispatch lock guard covers only commands that start with `clip.`. Lift, Extract (`timeline.cut-range`), Insert and Overwrite loop over every track, so a locked track was carved, split or moved by them, from the timeline toolbar, the Pro tab, a key layout or the extension command.
- **What changed.** Lift, Extract and Insert's ripple skip locked tracks, and Insert and Overwrite do nothing when their target track is locked. Extract therefore leaves a locked track where it is.
- **Checked.** A copy of the engine under `node --experimental-strip-types`, a locked 10 s clip beside an unlocked one: Lift, Extract and Insert change only the unlocked track, and Insert or Overwrite aimed at the locked track change nothing.

## 2.15.4 · opening a project starts from a clean slate

- **What was wrong.** `project.load` merged the payload into the state with `Object.assign`, so optional fields the payload did not carry (background, sync folder, output colour) stayed from the previous project, and the engine's marked range (`engine.range`, not part of the document) stayed set: opening B after marking a range in A showed the band on B, and Extract or Lift would cut that span out of B.
- **What changed.** `project.load` removes `background`, clears `syncFolder`, `outputColour` and the marked range before it applies the payload.
- **Checked.** A copy of the engine under `node --experimental-strip-types`: after a sync folder, a background and a range in A, loading B gives no background, sync folder undefined and range null.

## 2.15.4 · a relink is not undone with the edit before it

- **What was wrong.** Undo deltas are computed when the next step starts, as a diff of the current document against the copy taken before the step. `media.relink` changed clip media ids without closing the step in flight, so the next Ctrl+Z after (say) a move also put the old, missing media ids back.
- **What changed.** `media.relink` settles the pending step and clears the fold key before it changes anything. The relink itself stays unrecorded, as before, and no undo reverts it.
- **Checked.** A copy of the engine run under `node --experimental-strip-types`: move a clip, relink "old" to "new", undo, gives start 0 and media id "new" (before the change: "old").

## 2.15.4 · a save clears the recovery journal it replaces

- **What was wrong.** The journal is keyed by the project id, or "unsaved" for a new project. Autosave cleared `journalKey(engine)` after the save, by which time `project.saved` had set the new id, so a new project's "unsaved" journal stayed and the home screen offered to recover a project that was saved (Restore then made a duplicate). The manual save cleared no journal at all, so with autosave off every saved project was offered again at an older revision.
- **What changed.** Both save paths read the key before saving and, on success, clear it and also the post-save key when it differs. The manual save clears only when the document was not edited while the save was in flight.
- **Checked.** `tsc --noEmit` is clean. Not verified against a running backend.

## 2.15.4 · closing Missing media reloads only after a save that worked

- **What was wrong.** Closing the Missing media dialog ran `saveProject` and then `openProject` on the same id without looking at the save's result. When the save failed (a conflict with a newer server copy, or the backend down), the reload replaced the document with the server copy, dropping unsaved edits and the undo history without a word.
- **What changed.** The project is reopened only when the save returns a record; otherwise the titlebar toast says the action did not work and the document stays as it is.
- **Checked.** `tsc --noEmit` is clean. Not verified in a browser.

## 2.15.4 · saves keep the background, sync folder and output colour

- **What was wrong.** `saveProject`, `saveProjectChecked` and the recovery journal sent a fixed field list (title, format, timelines, active timeline, revision). The backend keeps extra fields but replaces the whole record on a save, so a background set in the inspector was lost on the next save, a `syncFolder` or `background` set over RPC was wiped by the next interface save, and the opt-in sync folder never reached the backend from the app.
- **What changed.** The three bodies also carry `background`, `syncFolder` and `outputColour`, and `openProject` and `restoreJournal` read the same keys back into `project.load`. The backend is unchanged.
- **Checked.** `tsc --noEmit` is clean. Not verified against a running backend.

## 2.15.4 · the work area follows the opened project

- **What was wrong.** The work area reloaded only on a "project" event, and `project.load` never emitted one. At start-up it was set from the seed project (0.1 s long), so `{0, 0.2}` was handed to the engine, and after opening a real project from the home screen Space looped over the first 0.2 s. Opening any project also kept the previous one's work area. With no saved area the default was frozen at the duration seen when it loaded.
- **What changed.** `project.load` now emits "project" after its other events. `work-area.ts` keeps no area when none is saved for the project, so the engine plays the whole timeline; the bar draws the whole project span in that case (and repaints on clip and timeline changes), and a drag starts from that span. Double-click still clears back to the whole.
- **Checked.** `tsc --noEmit` is clean. Not verified in a browser.

## 2.15.3 · the last two raw z-index values take a token

- **What moved.** `.fav-star` and `.fx-remove` in `styles/app.css` wrote `z-index: 1`. The scale in `styles/tokens.css` starts at `--z-base: 0`, so `--z-raised: 1` is added and both rules use it. The number is the same, so stacking is unchanged; only the property value was touched.
- **Checked.** `tsc --noEmit` is clean. Not verified in a browser.

## 2.15.0 · the three demo films open in the app

- **What was missing.** The start screen's Demo project chip builds a short project from the four engine sample files in examples/demo; it is not any of the repository demos. High Country (demo/), Last Light (demos/grade) and the Walden talk (demos/deliver) existed only as file:// pages. Now each opens in the app; the old chip stays as it was.
- **One builder per film.** The browser demos' project builders moved into `frontend/src/demos/` and the demos import them by path (they already imported the engine, tokens and icons that way). `film-kit.ts` takes the three helpers the builders need from page modules (caption parsing, word timing, crop keyframes); the demos' own modules re-export them, so their other importers are untouched. The app's tsc and the three demos' tsc all pass on the same files.
- **Media ids.** The builders name media by the demo's ids (film-01, grade-music, talk-voice). The engine seeds a demo's files once and answers with a map from those ids to library items, and `openRepoDemo` swaps each clip's id before `project.load`, with `projectId: null` and `saved: false`, so the film is a new project and nothing of the person's is replaced. It seeks to the time the browser demo opens at and selects the same clip.
- **Where they appear.** A Demos row above the projects (mounted once at build time, so the grid below it never moves), cards reusing `.home-card.is-project`, with the poster in a fixed 16:9 art box so nothing shifts when it loads. A Help menu after Extensions in the titlebar, built like the Extensions menu, and Demo items in the native Help menu calling `window.formcut.actions.openDemo`. Cards and items are found by `data-open-demo` and `data-demo`, never by text.
- **Not carried over.** Page code in the browser demos that is not part of the project stays in the pages: the Grade demo's Compare split and the Deliver demo's ducking, loudness and export presets. The Walden music bed opens at its builder's levels, not ducked.

## 2.14.0 · extension host (Form Extension Contract, API 1)

- **Where things live.** formcut has an in-page titlebar menu bar, so the Extensions menu is a fourth `.menu-item` after View, static in the titlebar markup and so laid out with it before the first paint. It has no command palette; contributed commands are in the menu and as Run chips on each row. The panels formcut keeps are the left pane's tabs, so the Extensions panel is a tab there, built as a library-style view (`{ el, tab, load, pause }`) like Devices and Pro, and contributed dock panels open inside it under the list, one at a time with a tab row when there are several. Dialog panels use `.modal-scrim` and `.modal-panel`.
- **Kit vendored unchanged.** `extensions/host-bridge.ts` is the kit's host file; the app passes handlers to `ExtensionHost` and never edits it. Grants and storage use the kit's own `localStorage` keys (`formext.grants`, `formext.store.<id>`), shared by every formcut window on the origin.
- **One undo step.** History records a snapshot before each mutating command. `ProjectEngine.transaction` sets that snapshot once, makes every `pushHistory` inside the call only count, and settles one delta at the end; if any op throws, the document is put back from the snapshot and nothing is recorded. The touch count also tells `applyOps` when a command silently did nothing (a split outside the clip), which becomes -32004 instead of a false success. History steps have no names in formcut, so `label` is accepted and not shown.
- **An allowlist, not the dispatcher.** `extensions/catalogue.ts` lists 22 edit, 7 view and 3 analysis commands with their argument checks. `engine.dispatch` takes any name, including `project.load` and raw clip objects, so extensions never reach it directly: `clip.add` builds the clip from a library item, captions are built the way the Text tab builds them, patches are filtered to known keys. No transcript or speech command is offered (CLAUDE.md's transcript rules). Analysis commands call the engine's own RPC methods (`media.beats`, `media.scenes`, `media.ducking`).
- **Stable DOM.** Rows are keyed by id and patched field by field; their chip and action rows rebuild only when their key (permissions, panels, commands, state) changes. A reload that finds an extension unchanged leaves its row node and its open dock frame alone; a changed one (new version, or any development extension on Reload) has its frames disposed and its docks reopened. Rows already on screen keep their place when the list changes and new ones are appended (sorted by name only at the next start): inserting a row in sorted position pushed the rows below it down, measured CLS 0.0026 under 4x CPU, and 0 after the change. Opening a dock scrolls it into view, since it sits under the list. The list and the empty state stay hidden until the first answer, inside a tab that is itself hidden at start, so nothing shifts on load.
- **Theme.** formcut's tokens map onto the contract's (`--ground` to `--bg`, `--pane` to `--panel`, `--ink` to `--text`, `--ink-soft` to `--muted`, `--cue` to `--accent`, `--edge-strong` to `--border`, `--radius-m` to `--radius`) plus a few extras. A `MutationObserver` on the root's theme attributes and inline style (where a chosen accent lives) recomputes once per frame and calls `setTheme` only when a value changed.
- **Events.** Engine emits are coalesced per frame: clips, timeline and project become `document.changed`, clip-selection becomes `selection.changed`, transport and a paused seek become `transport.changed`. Playback's per-frame playhead is not forwarded.
- **Toasts.** The toast belongs to `titlebar.ts`; a `formcut:toast` document event lets the extension host use it without a second toast element.
- **Files.** In the desktop app the engine's system dialogs are used (`/api/system/dialogs` says whether they exist). Without them, `files.open` uses `<input type=file>` (the browser's own picker) and `files.save` shows formcut's Save to Downloads dialog with the name selected up to its extension, then the engine writes into Downloads (`name (2).ext` when taken). The first cut used an `<a download>`, which a Tauri webview may ignore and which never told the extension where the file went; the contract's 07:47 wording asks for the confirm-and-downloads fallback.
- **Consent before the frame (integration pass).** Panels open through the kit's `open()`, which awaits consent and only then mounts. The dock's body element is made first and stays detached until consent is given, so Not Now leaves no frame, no dock tab and no row change; the earlier code mounted even after Not Now. A command with a panel goes through the same path and answers -32001 on Not Now. If two opens of the same dock race through consent, the second disposes its frame and selects the first.
