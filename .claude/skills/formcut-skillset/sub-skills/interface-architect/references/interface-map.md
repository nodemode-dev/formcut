# Interface map

Contents: modules, engine commands, emitted names, tokens, stylesheet order.

The module list and the engine commands are generated from `frontend/src` by
`python setup/skill_maps.py`; the rest is written by hand.

## Contents

- Modules
- Engine commands
- Emitted names
- Tokens
- Stylesheet order in main.ts

## Modules

- `android.ts`
- `commands.ts`
- `demos/film-kit.ts`
- `demos/high-country.ts`
- `demos/index.ts`
- `demos/last-light.ts`
- `demos/woods-data.ts`
- `demos/woods-paths.ts`
- `demos/woods.ts`
- `dock/adapter.ts`
- `dock/agents.ts`
- `dock/chat.ts`
- `dock/consent.ts`
- `dock/dock.ts`
- `dock/dom.ts`
- `dock/icons.ts`
- `dock/keys.ts`
- `dock/placement.ts`
- `dock/state.ts`
- `dock/strings.ts`
- `dock/terminal.ts`
- `dock/tour.ts`
- `dock-adapter.ts`
- `dock-tour.ts`
- `engine/api.ts`
- `engine/audio-playback.ts`
- `engine/captions.ts`
- `engine/coordinates.ts`
- `engine/creator-commands.ts`
- `engine/demo.ts`
- `engine/graphics.ts`
- `engine/json-delta.ts`
- `engine/keyframes.ts`
- `engine/live-mix.ts`
- `engine/local-transport.ts`
- `engine/media.ts`
- `engine/mixer.ts`
- `engine/motion.ts`
- `engine/persistence.ts`
- `engine/pin-edit.ts`
- `engine/plugins.ts`
- `engine/project.ts`
- `engine/rates.ts`
- `engine/seed.ts`
- `engine/sequences.ts`
- `engine/timing.ts`
- `engine/tracks.ts`
- `engine/trim-edits.ts`
- `engine/types.ts`
- `engine/window-key.ts`
- `extensions/catalogue.ts`
- `extensions/host-bridge.ts`
- `i18n/index.ts`
- `i18n/language-pack.ts`
- `i18n/text.ts`
- `main.ts`
- `types/assets.d.ts`
- `ui/accordion.ts`
- `ui/appearance.ts`
- `ui/assistant.ts`
- `ui/browser-menu.ts`
- `ui/browser-view.ts`
- `ui/category-icons.ts`
- `ui/clip-menu.ts`
- `ui/clip-visuals.ts`
- `ui/cloud.ts`
- `ui/color-section.ts`
- `ui/comfyui-page.ts`
- `ui/command-menu.ts`
- `ui/compact.ts`
- `ui/creator-panel.ts`
- `ui/desktop-entry.ts`
- `ui/device-inspector.ts`
- `ui/device-stage.ts`
- `ui/devices-view.ts`
- `ui/editor-actions.ts`
- `ui/effect-parameters.ts`
- `ui/export-job.ts`
- `ui/extensions.ts`
- `ui/file-menu.ts`
- `ui/focus-moves.ts`
- `ui/font-tools.ts`
- `ui/gpu-frame.ts`
- `ui/graphics-pane.ts`
- `ui/help-menu.ts`
- `ui/home-panel.ts`
- `ui/home-start.ts`
- `ui/icons-lucide.ts`
- `ui/icons.ts`
- `ui/infer.ts`
- `ui/inspector-pane.ts`
- `ui/instagram.ts`
- `ui/interface-mode.ts`
- `ui/keyed-list.ts`
- `ui/keymap.ts`
- `ui/library-view.ts`
- `ui/media-pane.ts`
- `ui/menu-bar.ts`
- `ui/menu-fit.ts`
- `ui/missing-media.ts`
- `ui/mixer-pane.ts`
- `ui/mode-popout.ts`
- `ui/panels.ts`
- `ui/pin-corners.ts`
- `ui/planar-workspace.ts`
- `ui/plugin-controls.ts`
- `ui/preset-grid.ts`
- `ui/preview-manipulation.ts`
- `ui/pro-view.ts`
- `ui/recorder.ts`
- `ui/reload-guard.ts`
- `ui/remote-settings.ts`
- `ui/render-preview.ts`
- `ui/safe-text.ts`
- `ui/scopes.ts`
- `ui/settings-link.ts`
- `ui/settings-popout.ts`
- `ui/settings-wire.ts`
- `ui/start-screen.ts`
- `ui/studio-tools.ts`
- `ui/sync-dialog.ts`
- `ui/tiktok-dialog.ts`
- `ui/tiktok-settings.ts`
- `ui/timeline-pane.ts`
- `ui/timeline-structure.ts`
- `ui/title-speech.ts`
- `ui/titlebar.ts`
- `ui/tool-tray.ts`
- `ui/tour.ts`
- `ui/track-controls.ts`
- `ui/track-height.ts`
- `ui/track-keyframes.ts`
- `ui/tracking.ts`
- `ui/transition-name.ts`
- `ui/ui-scale.ts`
- `ui/upscale-dialog.ts`
- `ui/vfx-link.ts`
- `ui/viewer.ts`
- `ui/webhooks-settings.ts`
- `ui/window-chrome.ts`
- `ui/work-area.ts`
- `ui/workspace-layout.ts`
- `ui/workspaces.ts`
- `workers/transcription.ts`

## Engine commands

Every way a project can change. Anything outside this list is not a command,
and a UI module that mutates state directly is a defect.

- `captions.add`
- `captions.emphasise`
- `clip.add`
- `clip.angle`
- `clip.audiofx`
- `clip.colour`
- `clip.cornerPin`
- `clip.cutout`
- `clip.effect`
- `clip.effects`
- `clip.interp`
- `clip.key`
- `clip.keyframe`
- `clip.keyframes.replace`
- `clip.keyframes.set`
- `clip.lens`
- `clip.mask`
- `clip.mask-track`
- `clip.move`
- `clip.mute`
- `clip.pinCorner`
- `clip.planar`
- `clip.planarMatte`
- `clip.planarModule`
- `clip.remove`
- `clip.remove-range`
- `clip.select`
- `clip.select-all`
- `clip.select-set`
- `clip.select-toggle`
- `clip.smooth-slow`
- `clip.split`
- `clip.stabilise`
- `clip.style`
- `clip.text`
- `clip.timing`
- `clip.transform`
- `clip.transition`
- `clip.trim`
- `clips.add`
- `clips.duplicate`
- `clips.move`
- `clips.mute`
- `clips.remove`
- `clips.split`
- `edit.insert`
- `edit.lift`
- `edit.overwrite`
- `edit.ripple`
- `edit.roll`
- `edit.slide`
- `edit.slip`
- `history.redo`
- `history.undo`
- `media.relink`
- `media.replace`
- `project.adopt`
- `project.background`
- `project.load`
- `project.rename`
- `project.saved`
- `project.sync-folder`
- `range.clear`
- `range.set`
- `timeline.activate`
- `timeline.cut-range`
- `timeline.move`
- `timeline.rename`
- `transport.end`
- `transport.home`
- `transport.seek`
- `transport.skip`
- `transport.step`
- `transport.toggle`

## Emitted names

`clips`, `playhead`, `transport`, `timeline`, `project`, `clip-selection`, and
`noop` for a command the engine does not recognise.
A subscriber filtering on anything else never runs and reports no error.

## Tokens

`--ground`, `--inset`, `--pane`, `--float`, `--control`, `--control-hover`, `--control-press`, `--edge`, `--edge-strong`, `--ink`, `--ink-soft`, `--ink-faint`, `--cue`, `--cue-hover`, `--cue-wash`, `--on-cue`, `--fault`, `--fault-wash`, `--tag-video`, `--tag-video-shade`, `--tag-audio`, `--tag-audio-shade`, `--tag-image`, `--tag-image-shade`, `--tag-text`, `--tag-text-shade`, `--tag-filter`, `--tag-filter-shade`, `--tag-ink`, `--tag-plate`, `--track-bed`, `--track-bed-alt`, `--timescale`, `--now-line`, `--screen`, `--veil`, `--radius-s`, `--radius-m`, `--radius-l`, `--sp-1`, `--sp-2`, `--sp-3`, `--sp-4`, `--sp-5`, `--font-ui`, `--font-mono`, `--z-base`, `--z-clip`, `--z-handles`, `--z-ruler`, `--z-playhead`, `--z-sticky`, `--z-dropdown`, `--z-overlay`, `--z-toast`

## Stylesheet order in main.ts

tokens, creator, app, themes, containers, settings. The shared containering
sheet sits between the app's own styles and the popout's so the popout keeps the
last word about itself; moving it breaks the theme card previews, which lose a
specificity tie decided by source order.

## v0.56.0 delta

Inspector rows: Reverse (`row.reverse`, job-polled with Preparing and Could not prepare), Crop (`row.crop`, stage crop mode with four edge grips), Flip vertical (`row.flipv`). Canvas: alignment guides on the `--guide` token snap moves and corner scales to edges, centre, thirds and other layers within 6 px; Alt bypasses. Track headers gain a magnet toggle. Easy: `ui/tool-tray.ts` (feature id `easy.tray`, hidden in Advanced) drives the same code paths as the Advanced keys, menus, inspector toggles and creator page select through the `editorVerbs` registry; the inspector shows one column per selection kind from the profile's `inspector.views` map via an `easy-hidden` class channel; effect cards carry favourite stars persisted at `formcut.favourites` and a 300 ms hover audition on a throwaway render session. Menu additions: Freeze frame, Reattach audio (partner-probed).

## v0.57.0 delta

The inspector's text section gains eleven rows for the full title style, all on the `data-xkey` channel with per-property bounds; blanking a numeric row clears the property. Double-clicking a selected title on the canvas opens `.canvas-typing`, committing one `clip.text` patch per session. The Text tab gains the title style gallery (`/api/presets/titles`, thumbnails from `/api/catalogue/preview/title/{id}`), the caption sheet rows (model, words per caption, placement, size), a cancel chip, and the typed-captions box.

## v0.58.0 delta

`engine/live-mix.ts` adds `LiveMixer`: `warm` fetches each audible clip's processed buffer once from `/api/render/clip-audio`, `play` schedules one source per clip against the audio context clock with fades, volume and pan written as 50 Hz automation matching the export's gain law, and `retune` rewrites one clip's curve in place so a gain edit needs no render. Exposed as `window.formcut.liveMix`.

## v0.59.0 delta

Types gain `ColourPanel` with `COLOUR_NEUTRAL`, `ValueKey` for effect and volume keys, `ClipAnimations` with `IN_ANIMATIONS` and `COMBO_ANIMATIONS`, `lutIntensity`, `pitchFollowsSpeed`, and the linear mask shape with `angle` and `invert`. `clip.creator` may patch `colour`, `pitchFollowsSpeed`, `lutIntensity`, `volumeKeys` and `animations`.

## v0.60.0 delta

The inspector gains an Easy `section.removebg` with Off, Automatic, Brush and Chroma key plus feather and brush sliders and job progress, writing the same cutout and key fields Advanced writes. The export sheet gains codec choices filled from `/api/render/status`, size presets, a 10-bit toggle and a live estimate from `/api/render/estimate` that refreshes on open and on every option change; `exportProject` carries codec, tenBit, size and rate.

## v0.61.0 delta

`ui/appearance.ts` gains `AUTOMATIC` with `resolveTheme` and an OS media-query watch; `index.html`'s pre-paint block resolves Automatic too, so following the OS is applied before the first paint. `i18n/index.ts` gains `loadExtraLocales`, merging locale files dropped into the data directory over the built-in strings and listing them by their own `language.name`.

## v0.62.0 delta

`ui/workspace-layout.ts` carries a slot map (`slots` per pane, `front` per slot): panes live in the left, right or bottom slot, a slot holding more than one stacks behind a `.pane-stack-tabs` strip positioned like the dividers, and hidden members stay in the DOM so node identity survives a move. The layout persists per interface profile at `formcut.layout.[profile]`, falling back to the older single key.
