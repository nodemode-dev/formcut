# Changelog

FormCut's releases from 2.37.0 on. Earlier releases are described on the Releases page, in their release commits and in the hashout logs.

## 2.39.1

A small fix release.

### Fixed

- FormCut decodes video and sound with PyAV 18.1.1. Its authors withdrew 18.1.0 over a memory fault while decoding sound with an unusual channel layout.

### Changed

- On Android the engine answers only FormCut's own window, paired devices, and agents you gave a pass.

## 2.39.0

FormCut lines up separately recorded cameras and sound recorders by what they heard.

### New

- Edit > Line up by sound moves clips to where their sound matches a clip or track you choose, however far apart they are. Take the selected clips or the whole timeline. It shows its progress, can be cancelled, and is one undo step.
- A recorder whose clock ran a little fast or slow no longer slides out of step by the end: its clip plays at a very slightly corrected speed. "Correct drift" turns this off. It needs about two minutes of shared sound to measure the error.
- The results list each clip with how far it moved, how strong the match is and its drift. Click a row to select the clip. Clips that match nothing stay, or go to a track of their own.
- A clip whose match may be the wrong place is not moved. Its row says to check it by ear and how far away it may belong.
- Right-click a clip on the timeline for its own menu.
- Agents: `formcut_sync_clips` lines clips up and reports each one.

### Improved

- "Sync angles by sound" on a multicam clip listens to the whole recordings, where it heard the first two minutes, and works to the sample instead of a hundredth of a second. An angle with a doubtful match stays and is named.

### Fixed

- A clip played at almost normal speed, such as 1.00008, keeps its sound in step. It slipped by 16 ms over 200 seconds.
- Pressing the right mouse button on a clip no longer starts a drag.
- "Sync angles by sound" says what went wrong when it fails. It said "Already lined up".
- The Track workspace's drawing tools wait until the clip's size and frame rate are known. A shape drawn in the first moment was lost.

### Known issues

- Sound that was played twice, such as a song or a recording played back again, can match the wrong playing, and not every such match is marked as doubtful. Listen to the result; one Undo puts everything back.
- A clip that only another clip hears, or that matches by its loudness alone, counts as doubtful and is moved by hand.

## 2.38.2

A fix release for saving, cuts, export, sound and agent edits.

### Changed

- A project file that differs from the project FormCut already stores now opens as a second project, so an older file no longer replaces your newer work.
- Clips you reversed before this version are rebuilt at full quality by themselves when FormCut starts, as long as the original footage is still there.
- Project packages in a sync folder now carry a short id in their name, so two projects with the same title stay apart. The old package stays there and is no longer updated.
- A transparent PNG export now includes the sound as audio.wav beside the frames.
- Starting FormCut while it is open brings its window forward.

### Fixed

- After a project is changed from outside, Keep my copy saves your version and saving carries on. Undo during a save no longer makes a second copy of the project.
- FormCut now tells you when the project file could not be written, also on the home screen, and the bar about an outside change says when it happened. An agent's undo no longer rolls back work you saved, and agents leave locked tracks and your frame size alone.
- Splits, trims, inserts and moves land on frames, cut pieces no longer copy fades or transitions to the cut, and Ripple delete takes the linked sound with it.
- Sound from phone and screen recordings stays in step, speed changes on nested clips change their sound, and Reverse keeps full quality and sound.
- Long exports use far less memory and disk and say when the disk is full. Transparent MOV and WebM exports include sound and use the size you pick.
- Caption files from Windows tools import with their accents, and symbols and blank lines survive export and import.
- Project backgrounds travel with packages, can be undone and can be set by an agent. A failing sync folder no longer fills your disk with copies.
- Agent questions, terminals, installs and chat hold up after a failure. Long pastes no longer freeze the app, and a refused keychain question no longer brings back an older key.
- Quitting on macOS or Linux stops video processing and leaves no half-built copies or temporary folders behind, and an export cut off by a quit goes on at the next start.
- On Windows, a browser opened for sign-in stays open after you quit, and Show in Explorer works with spaces in paths.
- A reload keeps your settings, and the desktop app no longer stores another copy of them at every start.
- Right-clicking selected text offers the system menu again. In a browser at other interface sizes, menus open where you click.
- In the installed Linux app, shell tabs use your own libraries and search path.
- On Android a shared file is imported once and keeps its name, a failed save says so, and a failed start is tried again when you reopen the app. Installing from source picks a supported Python.

## 2.38.1

A small fix release: right-click and recordings.

### Fixed

- Right-clicking the window no longer opens the browser's menu (Back, Refresh, Save as, Print) anywhere. Sliders, checkboxes, colour swatches, the start-up window and an extension's panel still showed it. Text fields and the terminal keep Cut, Copy and Paste, and FormCut's own right-click menus work as before.
- Refresh, F5 and Back, on the keyboard or on a mouse, no longer end a microphone, camera or screen recording: they do nothing until the take is on the timeline or discarded.
- Closing the window, or quitting from the menu bar on a Mac, asks first while a recording is not saved. Before, FormCut closed at once and the take was lost.

## 2.38.0

FormCut gets the family's looks, menus and Settings, remembers your window between starts, and starts more safely on Windows.

### New

- 26 looks, the same ones every form app has, come first in Settings > Appearance. FormCut's own are still there under More looks, and the look you chose does not change.
- Settings joins its sections to its window with a line. Move the window by its head, fold the sections to icons, and go through them with the arrow keys. Ctrl or Cmd with the comma opens and closes it.
- FormCut opens on a Start page: a card to begin from, your newest projects, the demos and the templates. Drop media or an exported project anywhere on it. A template opens ready for you to choose the media it needs.
- "Back to the project" takes you from the Start page to the project you were working on.
- The home screen's side panel can be made wider or narrower and hidden with the tab on its edge. It shows how many projects, media, templates and installed models you have, and has rows for Agents and Settings.
- Menus work from the keyboard on Windows and Linux: Alt or F10 to reach them, Alt and a letter to open one, then the arrow keys, or type the start of a name.
- `formcut run mcp` starts FormCut's tools for an AI agent, the same words in every form app. Older setups keep working. `formcut run mcp --check` says what the tools are and stops.

### Improved

- The look, the layout and the panel sizes stay as you left them. The desktop app used to forget them at each start.
- The agent dock's tour shows once. Settings > Connections has "Show agent dock tour again".
- Opening Settings no longer opens your computer's password store: FormCut reads a key only when it uses it.
- A menu near the bottom of the window opens upwards when there is more room there.
- The language of the interface is now chosen in Settings > Appearance, at the top. It used to be on the home screen.

### Fixed

- Windows: two ways a start could hang are closed. The engine no longer asks a Windows service (WMI) that may never answer, and nothing it loads or starts can wait on the pipe to its window, which stopped FormWav on one PC. Neither was reported for FormCut.
- Windows: the engine is installed as a folder of plain files instead of one file that unpacks itself at every start.
- In a narrow window, the editor's Media and Edit bar no longer covers the bottom of the home screen.

## 2.37.3

A fix release for agents connecting through FormPortal.

### Fixed

- FormMCP can load FormCut's tools again. FormCut's release said it had an MCP server but not which program to start, so FormMCP stopped with "FormCut did not start through formportal: the app's server exited while answering initialize" (issue #75). This release names `formcut-engine --mcp`. Update FormCut in FormPortal to get it.

## 2.37.2

A fix release for an engine crash on Windows.

### Fixed

- Windows: the engine could stop with code -1073741819 (an access violation) a few seconds after the first-run "How do you want to edit?" card, while the effect browser drew its cards. The cards are now drawn one at a time.
- An engine that stops while FormCut is open is started again and the window reopens, up to twice a run. Before, a dialog said to open FormCut again and the app closed.
- A crash inside the engine's native code now writes every thread's stack to the engine's log, so the log names the call that crashed.

## 2.37.1

A small fix release.

### Fixed

- Android: the app carries its own FFmpeg, so import, preview and export work on the device; before, the build found no Android FFmpeg to place in the app.
- Licences: the third-party notices name the FFmpeg release the app now uses, 7.1.5-3.

## 2.37.0

FormCut comes to Android, and gains language model providers, an Assistant and its own titlebar.

### New

- Android: an app with the same window and the same engine as the desktop app, for Android 14 or later on arm64: tablets and desktop mode first, phones with the narrow layout. The timeline, effects, grade, captions, import and export work on the device, and cutout and point to select run their models in the app.
- Android: effects and the blending of layers run on the device's graphics processor through WebGPU, for the preview and for exports, with the same shaders as the desktop; a device without WebGPU renders them on the processor.
- Android: every export and project file is saved where you choose through Android's save sheet, and videos, sounds, pictures and projects shared to FormCut open in it, up to 4 GB each.
- Android: the terminal panel starts Claude Code, Codex, OpenCode or Grok Build in Termux when Termux has them, and explains the two setup steps when it cannot yet.
- Providers: Settings, AI providers, Language models offers OpenCode, OpenCode Go, Anthropic, OpenAI, xAI, Google, OpenRouter, Ollama and LM Studio, and providers of your own, each with its address, model list and key.
- Assistant: an Assistant in the terminal panel that answers through the provider you chose and runs FormCut's own commands. It is off until you turn it on in Settings.
- Agents: OpenCode and Ollama join the terminal panel, and `./formcut agents install` sets OpenCode up too.
- Linux and Windows: FormCut draws its own titlebar with the menus in it, its own minimise, maximise and close buttons, and edges to resize from. On Linux, Settings, Appearance can keep the desktop's titlebar instead.
- A Window menu with minimise, maximise, full screen, the terminal panel and Settings.

### Improved

- Keys: every API key and sign-in token is kept in the system keychain, or, on a computer without one, in an encrypted file whose key is kept elsewhere. Keys an earlier FormCut kept in plain files are moved there on first start, and keys given in `.env` no longer reach the programs FormCut starts.
- Settings, Connections says when this FormCut was installed by FormPortal, and where, even in an apps folder you moved.

### Changed

- macOS: the menus are only in the menu bar at the top of the screen, never inside the window.
- Agents: Grok is called Grok Build everywhere.
- The phone companion that only opened a computer's FormCut is gone; the Android app replaces it.

### Fixed

- Releases: a release no longer fails when one of its files is missing, for example the Android app.
