# Automation

Use the running desktop engine's loopback URL, or the development engine at `http://127.0.0.1:8040`. The desktop port is assigned by the OS and appears in the engine startup log. POST JSON-RPC 2.0 with `Content-Type: application/json` and `x-formcut-local: 1`. Methods that change nothing answer at `/api/rpc/read` for any local program. Everything else at `/api/rpc` and every other write needs the per-launch window key, which only the formcut window holds; the header alone is not enough. A program outside the window asks first: `POST /api/agent-access/request` with `{"tool": "...", "agent": "..."}` follows the choice in Settings, Connections, Outside agents (Ask each time, the default, puts Deny, Allow once and Always allow in the window and waits up to two minutes, refusing at once when no window is open; Allowed answers at once; Blocked refuses) and answers with a pass for that task, sent as `x-formcut-agent-pass` and ended with `DELETE /api/agent-access/pass`. A pass cannot change that choice, answer the window's questions or open a terminal. A pass lasts fifteen minutes, and time the computer spends asleep counts toward them. A job started with it in those fifteen minutes (a render, a transcription, a download) keeps it after them until that job finishes, fails or is cancelled, six hours at most, but only for that job: `job.status`, `job.result` and `job.cancel` over `/api/rpc` and `DELETE /api/jobs/{id}`. Every other write is refused, starting another job included, so ask again for those. A program that keeps one pass for its whole connection can say so with `"session": true` and its process id as `"pid"`. When that id is the process at the other end of the request's connection, formcut finds it from the system's own list of connections, the question also offers `session`, Allow for this session, and that answer gives a pass with no fifteen-minute limit (`"session": true` and `"seconds": null` in the reply). A request from any other process, or one whose process formcut cannot find, is not offered it. The pass lasts until the program ends it with `DELETE /api/agent-access/pass`, that process is gone (a new process given the same id later does not count), or formcut quits; `GET /api/agent-access/pass` with the pass says whether it is still good. Choosing Blocked ends every pass at once. The MCP server asks this way and keeps a session pass until its client disconnects. The window's dialog, the family's shared dock (module 2.3.1), shows Deny, Allow once and Always allow only, so Allow for this session cannot yet be chosen there. The MCP server does all of this for each tool that is not read-only. The `/api/rpc/ws` websocket is the window's.

```json
{"jsonrpc":"2.0","id":1,"method":"capabilities"}
```

`capabilities` lists current methods, editable properties and command names. `catalogue` lists effect IDs. `project.list`, `project.create`, `project.get`, `project.edit`, `project.undo`, `project.redo` and `project.export` operate on persisted documents. `job.status` and `job.cancel` operate on jobs in the same engine process. `captions.export` writes a project track's captions as SRT or WebVTT text; `captions.import` turns SRT or WebVTT text into cues (start, end, text) for `clip.add`.

```json
{"jsonrpc":"2.0","id":2,"method":"project.create","params":{"title":"Example"}}
```

Use the returned project id and revision for subsequent changes:

```json
{"jsonrpc":"2.0","id":3,"method":"project.edit","params":{"id":"PROJECT_ID","revision":1,"commands":[{"op":"track.add","name":"Titles"}]}}
```

A command can add/update/remove/move/split clips, add/remove tracks, add timelines, update project settings, or add, update and remove markers on the active timeline (`marker.add` with `t`, `colour`, `note`; `marker.update`; `marker.remove`). `clip.update` accepts ordinary document properties. Multi-clip commands act on a set in one call with the interface's semantics: `clips.move` (clipIds, deltaStart, optional deltaTrack; refused whole when any member would land on a locked track or before zero), `clips.remove`, `clips.duplicate` (copies land after their sources), `clips.add` (entries of track and clip) and `clips.mute`; capabilities lists them. A batch of commands is committed as one undo step. Supply the current revision to detect conflicts. REST PUT `/api/projects/{id}` also checks revision. Undo history is retained for the engine session only.

## Orchestration

An external system can identify itself with `session.hello` and pass the
returned session id as `session` in later calls; every call is recorded against
that session and shown in the app under Settings, Connections, so the person in
front of the editor can see who is driving. `media.list` and `media.import`
move assets in (import copies the file rather than consuming it), and
`job.result` returns the finished render's path, name, media type and a URL to
fetch it.

`GET /api/orchestration/events` is a server-sent event stream carrying session
opens and closes, each orchestrated call, and job state with progress every five
percent through to done, cancelled or failed. It keeps a short backlog, so a
subscriber that connects mid-render still sees the job it cares about, and sends
a keepalive comment every fifteen seconds. Jobs can be cancelled from either
side: `job.cancel` over RPC, or the cancel control in the Connections tab.

Rendering: POST `/api/render/export` with `{ "project": DOCUMENT, "format": "mp4", "quality": "high" }`. The response contains `job_id`, not `id`. Over JSON-RPC, `project.export` returns the same `job_id`, and `job.status` and `job.cancel` accept it as either `id` or `job_id`. Poll GET `/api/jobs/{job_id}`, cancel with DELETE, and download GET `/api/jobs/{job_id}/file` after status `done`. WebM is also supported; qualities are high, medium and low. The old `/api/export` route remains a compatibility renderer; use `/api/render/export` for current features.

The backend CLI accepts one JSON-RPC request per line on stdin and emits responses on stdout. From `backend/`:

```sh
python -m app.cli
python -m app.cli --tcp 18051
python -m app.cli --unix /tmp/formcut.sock
python -m app.cli --grpc 18052
```

TCP binds to 127.0.0.1 and uses newline-delimited JSON. Unix sockets require OS support; remove a stale socket path after an interrupted server. The generic gRPC method is /formcut.Automation/Call, unary request/response with UTF-8 JSON bytes. It is not a generated protobuf service, and no compatibility with any other product's protocol is claimed. The frozen entry point accepts `--headless` before these CLI options.

WebSocket `/api/rpc/ws` sends the same JSON objects over a loopback connection. HTTP, stdin, TCP and gRPC have been exercised, most recently a full HTTP sweep that created a project, applied a four-command edit, rejected a stale revision, ran undo and redo, answered a batch, and drove an export to a finished file. WebSocket and Unix socket are implemented but still unverified. Do not use the GUI and a second standalone CLI process as concurrent writers to one data directory. Use HTTP RPC on the GUI's engine instead.


### v0.56.0
`project.edit` adds `clips.split`, `clip.rejoin`, `clip.freeze-insert`, `clip.reattach`; magnetic tracks settle after each batch; `clip_properties` includes `reversed` and `audioStream` (which of the media's audio streams a clip plays); per-timeline formats apply to `project.export`.

### v2.24.0
`project.edit` adds `clip.pin-corner`: one corner of a clip's applied corner pin moved on one frame, `{"op": "clip.pin-corner", "clipId": "...", "t": 1.2, "corner": 2, "x": 0.71, "y": 0.83}` (t in the clip's own seconds, corner 0 to 3 from the top left clockwise, x and y as fractions of the canvas), or put back with `"reset": true` in place of x and y. It is one undo step like any edit, refuses a clip with no pin, a mesh pin, and a move that would fold or cross the four corners, and reaches agents through the MCP server's `formcut_edit`.


### v2.25.0
Tracks carry an optional `kind`, `video` or `audio`, and `solo`. `track.add` takes `kind`: a video track goes on top and an audio track last. A clip added or moved onto a track with a kind must match it (audio on audio, everything else on video), checked by `project.edit` and by the document validator. `track.update` (`track` index, `patch` of `name`, `locked`, `hidden`, `muted`, `magnetic`, `solo`, `kind`) is new. `clip.link` and `clip.unlink` stop or restore a detached sound following its picture (`unlinked` on the sound); with `"follow": true`, `clip.move`, `clip.split`, `clip.remove`, `clips.move` and `clips.remove` carry the linked partner. While any track is soloed, only soloed tracks are heard in the export and in playback. A track without a kind takes the kind of its clips, then of its name, so older projects open and sound as before.

### v2.26.0
`project.edit` adds `timeline.nest` (`clipIds`, optional `name` and `follow`): the clips leave the open sequence for a new one, kept at their places relative to each other on copies of their tracks (name, kind, hidden, muted), and one clip of kind `timeline` plays it from where they began, on the highest of their tracks; it answers `clipId` and `timelineId`. `timeline.duplicate` (`index`, default the open one) copies a sequence beside it with new ids, its links kept inside the copy. `timeline.update` (`index`, `patch` of `name` up to 18 characters and `folder` up to 40, an empty folder removing it). A clip of kind `timeline` fits a track of either kind. A sequence may carry `folder`, which the validator holds to text of 40 characters at most.

### v2.27.0
`project.edit` adds the window's three-point edits: `edit.insert` and `edit.overwrite` (`track`, `clip` with `start`, `duration`, `mediaId`, `sourceIn`, and optionally `sound: {"track": n}`). Overwrite empties the range on the target track, cutting clips that cross its edges; insert cuts every unlocked track at `start` and moves what follows later by the clip's length. With `sound`, the picture lands muted on its track and its sound, a linked audio clip from the same media, on the named audio track (carved too, for an overwrite). Both answer `clipId` and `soundId`, and refuse a clip of the wrong kind for a track that has one.

### v2.28.0
Each sequence has a mixer. A track carries `gain` (dB, -96 to 24; -96 is silence), `pan` (-1 to 1), `inserts` (up to 8 audio processors, `{"id", "amount", "enabled"}`, in order), `sends` (`[{"bus", "level"}]`, taken after the fader) and `output` (a bus id; absent is the master). A sequence carries `buses` (up to 16, each `id`, `name`, `gain`, `pan`, `inserts`, `muted`, feeding the master) and `master` (`gain`, `pan`, `inserts`). `project.edit` adds `mixer.set` (`target` track with `track`, bus with `bus`, or master, and a `patch`; null removes a setting; an unknown setting is refused by name), `bus.add` (answers `busId`) and `bus.remove` (also drops outputs and sends to it). The validator holds every range and reference. The mix runs track strips (inserts, fader, balance), then buses, then the master; a sequence without any mixer setting mixes as the plain sum it always was. The preview's audio and every export come from this one mix. `project.meter` (and `POST /api/render/meter` with a document) is a job whose result is each strip's peak in dBFS (null for silence) and the master's EBU R128 `loudness` (integrated, range, true peak), measured on that same mix.

### v2.29.0
An audio effect entry (a clip's `audioEffects` or a strip's `inserts`) carries `params`, checked against the ranges the catalogue declares for it: the catalogue's `audio` entries now have `parameters` (the defaults) and `declarations` (key, label key, min, max, step, unit), as the video entries do. Six new audio effects build their chain from them: `parametric-eq` (low shelf, two peaking bands with Q, high shelf), `compressor` (threshold, ratio, attack, release, knee, makeup), `limiter` (input gain, ceiling, release), `gate` (threshold, range, attack, release), `multiband-compressor` (two crossovers, a threshold per band, ratio) and `delay` (time, feedback, wet level); the strength of the older adjustable ones is declared the same way. Five new video effects: `drop-shadow` (distance, angle clockwise from up, softness, opacity), cast from the placed layer in the frame so it falls beyond the layer's own edges; `crop-edges` (each edge and a feather, the edges made transparent); and the burn-ins `timecode` (the sequence's time at the project's rate), `clip-name` (the clip's label) and `text-burn` (the entry's own `text`, up to 200 characters), each with text size, place and a backdrop. Distances are shares of the frame, so a preview and its export draw them alike. `GET /api/catalogue/preview/audio/{id}` is a card for an audio effect: a test signal before and after the engine's own chain. `lowshelf` and `highshelf` join the package filter allowlist. MCP: `formcut_effect`.

### v2.30.0
A clip of kind `graphic` carries `graphic`: `layers` (1 to 32, drawn in order, the first at the back), `controls` (up to 24 exposed settings, each `{"id", "label", "layer", "prop"}`), and the `template` and `name` it came from. A layer has an `id` and a `type`: `text` (`content`, `x`, `y`, `size`, `weight`, `italic`, `color`, `align`, `wrapWidth`, `lineHeight`, `fontId`), `shape` (`shape` rect, ellipse, line, polygon or path, `x`, `y`, `w`, `h`, `fill`, `fillOpacity`, `stroke`, `strokeWidth`, `radius`, `sides`, `points`, `closed`) or `image` (`mediaId`, `x`, `y`, `w`, `h`, `fit` contain or cover); any layer may carry `opacity`, `hidden`, a `shadow` (`color`, `opacity`, `distance`, `angle`, `softness`) and a `pin` (`to` one layer id or several, `padX`, `padY`, `axes` both, x or y), which makes its box follow the measured bounds of the layers it names. Places and sizes are percent of the frame (x and w of its width, the rest of its height); a text box is measured at a 1080-line reference and scaled, so every size of render wraps and pins alike. `validate_document` holds every range and reference. `project.edit` adds `graphic.add` (`template` or `graphic`, `values`, `start`, `duration`, `track` or `newTrack`, optional `id`) and `graphic.set` (`clipId`, then `layers` patches with null removing a setting, `addLayer`, `removeLayer`, `controls`, and `values` by control id). `graphics.templates` (a read method) and `GET /api/graphics/templates` list the built-in templates (lower-third, headline, callout, badge) and saved ones; `POST /api/graphics/templates` with `name` and `graphic` saves one as a FormCut graphics template (`format` `formcut-graphic`, version 1, in the data folder's `graphics`), `DELETE /api/graphics/templates/{id}` removes a saved one, and `GET /api/catalogue/preview/graphic/{id}` is its card. Project packages carry an image layer's media and a text layer's font. MCP: `formcut_graphics` (read-only) and `formcut_graphic`.

### v2.31.0
CLAP and VST3 audio plugins run as effects. A plugin effect is an audio effect entry, on a clip's `audioEffects` or a strip's `inserts`, with the id `plugin:<format>:<uid>` and a `plugin` object: `format` (`clap` or `vst3`), `path` (the plugin file or bundle), `uid` (the CLAP plugin id or the VST3 class id), `name`, `state` (the plugin's own saved state, base64, up to 16 MB) and `params` (values by parameter id, in the plugin's own ranges; a VST3 parameter is 0 to 1). `amount` mixes it in like any other effect. The engine never loads plugin code itself: `formcut-plughost` (backend/native/plughost, a Rust executable that ships inside the engine) describes each plugin file in a process of its own when scanning, runs a render's plugins in a host it restarts when one crashes, and opens a plugin's own window in a third. A plugin that is not installed, refuses to load or takes its host down plays dry, and the plugin list names the problem; the render goes on. A plugin's latency is taken out, so it stays in time with the rest of the mix. The standard folders are searched (`~/.clap`, /usr/lib/clap, `~/.vst3`, /usr/lib/vst3 on Linux; `~/Library/Audio/Plug-Ins/CLAP` and `VST3` and their twins under /Library on macOS; `Common Files\CLAP` and `Common Files\VST3` on Windows), and any listed in `FORMCUT_PLUGIN_PATH`; `FORMCUT_PLUGHOST` names another host. RPC: `plugins.list` (a read method; `rescan` looks again, otherwise the last scan is answered, kept in the data folder's plugins/scan.json by file and modification time) and `plugins.describe` (an effect entry in, the plugin's `name`, `params` with id, name, min, max, default and stepped, and `latency` out). REST: `GET /api/plugins`, `POST /api/plugins/scan` (`force`), `POST /api/plugins/describe`, and the plugin window: `POST /api/plugins/editor` with an effect entry opens it and answers a `session`, `GET /api/plugins/editor/{session}` answers whether it is open with the plugin's current `state` and `params` (the interface asks once a second and writes them into the entry), and `DELETE /api/plugins/editor/{session}` closes it with a last reading. MCP: `formcut_plugins` (read-only) and `formcut_plugin_insert`.

### v2.32.0
LV2 audio effects and OFX video effects join CLAP and VST3, in the same host. An LV2 plugin is a `.lv2` bundle: its Turtle description is read by the host itself (no lilv), its `uid` is the plugin's URI, and its parameters are its control input ports by index, in the ranges the bundle declares. The host gives it a URID map and unmap, options (sample rate and block lengths), whole fixed blocks of a power of two, and a worker run in step with processing; a plugin that requires any other feature is listed as not usable with the feature named. Its state is what its state interface saves, kept with each key's and type's URI; its latency port is read and taken out; its own X11, Cocoa or Windows UI opens as a CLAP or VST3 window does, and values set there are written back. An OFX effect is a `.ofx.bundle`, whose `uid` is the plugin identifier; it goes in a clip's `effects` (never `audioEffects` nor a strip, which the validator refuses by name), with `plugin.format` `ofx`. It is described in the Filter context (General when it has no Filter) and renders each frame of the clip's picture, before the clip's placement, as the built-in effects do: the engine leaves the picture as straight RGBA floats in a mapped file in the data folder's `plugins` and the host gives it to the plugin at the deepest pixel depth it takes (float, 16-bit or 8-bit), rows bottom up as OFX has them. A preview at a smaller size tells the plugin the render scale when it supports more than one resolution. Its parameters are numbered by parameter and component (`4 × index + component`: a colour's red, green and blue are three ids); text parameters are kept in its state, which is every parameter's value by name as JSON. An effect that is missing, refuses to load or fails a frame leaves the picture as it was, and the plugin list names the problem. OFX effects are listed in the catalogue's `video` effects in a `Plugins` group, with the `plugin` object an entry needs, and `GET /api/catalogue/preview/effect/{id}` draws a card through the plugin. Folders searched besides those of v2.31.0: `~/.lv2`, /usr/lib/lv2, /usr/local/lib/lv2, /usr/OFX/Plugins on Linux; `~/Library/Audio/Plug-Ins/LV2`, /Library/Audio/Plug-Ins/LV2, /Library/OFX/Plugins on macOS; `%APPDATA%\LV2`, `Common Files\LV2`, `Common Files\OFX\Plugins` on Windows; and those in `LV2_PATH` and `OFX_PLUGIN_PATH`. `plugins.list` gives each plugin a `kind`, `audio` or `video`. MCP: `formcut_plugins` lists both kinds; `formcut_plugin_insert` puts an OFX effect on a clip's effects.

### v2.33.0
On macOS, AudioUnit effects (types `aufx` and `aumf`, version 2 and version 3) join the other audio plugins, in the same host. An AudioUnit has no file: its entry's `plugin.format` is `au`, its `path` is `audiounit`, and its `uid` is the component's type, subtype and manufacturer codes as 24 hexadecimal digits (AUDelay is `6175667864656c796170706c`). The scan asks the system for every registered AudioUnit effect in one pass (`formcut-plughost --scan-au`), again when a component folder changes. A unit processes through its render callback, in stereo where it takes stereo and mono where it does not; its parameters are its global parameters by id in their own ranges; its latency property is taken out; its state is its ClassInfo, kept as a binary property list. Its window is its own Cocoa view (version 2), the view controller it hands back (version 3), or Apple's generic AudioUnit view when it has neither. On Windows and Linux an AudioUnit entry plays dry and says AudioUnits run on macOS only. MCP: `formcut_plugins` and `formcut_plugin_insert` take AudioUnits like the other audio plugins.

### Next release: trims, fit to fill and interchange over the RPC
`project.edit` adds the Pro tab's trims, `edit.roll`, `edit.slip`, `edit.slide` and `edit.ripple` (`clipId`, `delta` in seconds, and for ripple `edge` `in` or `out`), computed by `trim_edits.py`, the window's `trim-edits.ts` twin: roll moves the edit point after the clip, slip its source In, slide the clip between its neighbours, ripple one edge and everything after it on the track. A trim that would leave a clip under 0.05 s, read before its source or run into another clip is refused with the reason. An audio clip's start, duration and source In land on the 48 kHz sample grid, every other clip's on the millisecond grid. `edit.lift` (`start`, `end`, optional `tracks`) empties the range on every unlocked track, leaving the gap. `edit.fit` (`track`, `clip` with `start` and `sourceIn`, `sourceOut`, `end`, `mode` `overwrite` or `insert`, optional `sound`) is a four-point edit: the clip's speed is set so its source range fills `[start, end)`, within 0.05 to 16. `timeline.export` (read-only: `id`, `format` `otio`, `edl`, `fcp7` or `fcpxml`, optional `timeline`, and `track` for an EDL) answers the file's `text`, `name`, `mediaType` and `report`; `timeline.import` (`id`, `revision`, `format`, `text`, `fps` for an EDL) adds the file's timeline as one undoable edit, opened, and answers `revision`, `timelineId`, `index`, `clips` and `report`. The window's Interchange and these methods share `interchange.export_document` and `import_document`. MCP: `formcut_trim`, `formcut_timeline_export` and `formcut_timeline_import`.

### Next release: clips lined up by their sound
Separately recorded cameras and sound recorders are lined up by what they heard, clip by clip, over their whole length.

- `sync.start` (`id`, `reference`, and optionally `revision`, `timelineId`, `clipIds`, `reach`, `drift`, `unmatched`) starts a job and answers `job_id` (the same again as `jobId`). `reference` lists the ids of the clips or tracks that stay. `clipIds` are the clips to move; without it, every other clip with sound that is not on a locked or gapless track. `reach` is the most a clip may move, in seconds (no limit without it). `drift` (default true) corrects a clock that ran fast or slow. `unmatched` is `leave` (default) or `track`, a track of their own.
- `sync.status` (`id`, the job's) changes nothing and answers `status`, `progress` from 0 to 1, `message` (the clip being heard), and when done `result`: `items`, `shift`, `tracks` (the ids of the tracks it made) and `revision`. `sync.cancel` (`id`) stops it with nothing changed.
- An item is `{clipId, matched, offset, confidence, driftPpm, corrected, reason, doubtful, suggested}`. `doubtful` marks a match that may be another playing of the same sound: under 0.65, or with the reason `loudness-only`, `repeats` or `through`. Such a clip is not moved; `suggested` is how far it would have gone, in seconds (null for every other clip, and for one already in its place), to be checked by ear. `offset` is how far the clip's sound moved against the reference, in seconds. When a clip belongs before zero, everything on the timeline and its markers go later by `shift`, a whole number of frames, which `offset` does not count. `driftPpm` is how many parts in a million the clip's clock ran fast (null when it could not be measured, which takes two minutes of shared sound), and `corrected` says the clip's `speed` was set for it. `reason` is a code: `matched`, `through` (by way of another clip), `loudness-only`, `repeats`, `with-group`, `with-reference`, `weak-match`, `no-match`, `silent`, `no-sound`, `too-short`, `unreadable`, `missing`, `reversed`, `live`, and for a match that was not moved `locked`, `magnetic` or `before-start`.
- A linked picture and sound move together. A picture starts on a frame and its `sourceIn` takes up the part of a frame that cost, so what it shows and its own sound stay at the exact time; a sound on a track of its own lands to the sample. Clips that would then lie over another clip on their track go to a new track. A retimed clip keeps the source it showed. A clip with a speed curve is placed and not corrected.
- It is one undo step (`project.undo`). An edit made meanwhile is kept, unless it changed the clips that were heard: then the job ends with an error and changes nothing.
- `project.edit` takes the same as `{"op": "timeline.sync-clips", "reference": [...], ...}`, waiting for the result: the reply is the project with `answers`, one entry a command. `timeline.sync-angles` (`timelineId`) still lines up the angles of a multicam timeline against its first track, each track as one, and answers `{"angles": [{track, name, offset, match, applied, reason}]}`; an angle whose match is doubtful stays, with `check by ear` as its reason and the found `offset`; it now hears the whole length, so `seconds` is ignored.

The listening is formsync's (`backend/app/clip_sync.py` calls it; [[Licences]]). From a checkout, `python3 setup/formsync.py` installs it when the launcher could not.


### v0.57.0
Title styles ride `clip.text` patches like any other style field, so the full property set is scriptable; `/api/presets/titles` lists the built-ins.


### v1.56.0 to v1.60.0 (the repository's own numbering, which diverged from the plan's)
`project.export` and `POST /api/render/export` accept `"gif"` beside mp4 and webm, rendered through a two-pass palette. `POST /api/media/capture` remuxes a browser screen or camera recording into the bin. A clip's `cutout.model` accepts `"auto"` (person when the person model finds someone, else object; needs both models); a cutout stroke may carry `region` (a normalized outline the matte shaper fills instead of the painted disc) and `t` (the source time it was resolved on), which is what `POST /api/render/smart-brush` returns for a stroke's points: `{project, clipId, time, points}` in, `{region, t}` out, 409 until `click-select` is downloaded. `clip.text` on a caption clip refits its words in place. `GET /api/models/runtime` names the active ONNX Runtime execution provider and the available list.

### v1.62.0 and v1.63.0
`POST /api/transcribe` runs Whisper in the engine as a job (`mediaId`, `sourceIn`, `duration`, `language`, `size` from tiny to large, `wordsPerCaption`, optional `audioStream`); the job's result carries `chunks` with word times, `byWord`, `model` and `provider`, the same shape the Captions panel consumes. `GET /api/transcribe/status` lists providers, sizes and which models are cached. `project.edit` adds `timeline.cut-range` (`start`, `end`): the span leaves every track of the timeline, clips inside it are removed, clips straddling it are cut into a head and a tail, and everything after moves back by the length; it is the command behind the timeline's Extract. `POST /api/speech/range` (`mediaId`, `start`, `end` in source seconds) answers the span someone speaks in near those times, found in the audio.

## MCP server

The app carries an MCP server (`formcut-engine --mcp`, module `backend/app/agent_mcp.py`) with 49 tools over stdio,
each a thin, documented wrapper over the RPC above; the full listing is generated into
`.claude/skills/formcut-mcp/sub-skills/mcp-workflows/references/tools.md`. By purpose:

- Engine and projects: `formcut_status`, `formcut_capabilities`, `formcut_catalogue`, `formcut_list_projects`,
  `formcut_create_project`, `formcut_get_project`, `formcut_edit`, `formcut_add_clip`, `formcut_set_frame`.
- Tracks and sequences (2.26.0): `formcut_tracks` (each track's V or A tag, kind, mute, solo, lock and the linked
  pictures and sounds), `formcut_sequences` (each sequence's folder, counts, length and the sequences it plays) and
  `formcut_nest` (RPC `timeline.nest`), `formcut_place` (2.27.0, RPC `edit.insert` and `edit.overwrite`: a source
  range at a time, its sound on a separate audio track when asked), `formcut_mixer` and `formcut_meter` (2.28.0: the
  mixer's strips, and every strip's peak with the master's loudness, a `project.meter` job), `formcut_effect` (2.29.0:
  a video or audio effect on a clip with its settings checked against their ranges, or taken off), `formcut_graphics`
  and `formcut_graphic` (2.30.0: the graphics templates and a project's graphic clips with their controls, read-only;
  a graphic added from a template or changed by its controls and layers), `formcut_plugins` and
  `formcut_plugin_insert` (2.31.0: the CLAP and VST3 plugins installed here and a plugin's parameters, read-only; a
  plugin put on a clip or a mixer strip with its parameter values, or taken off; 2.32.0: LV2 audio and OFX video
  plugins too, an OFX effect on a clip's picture only; 2.33.0: AudioUnit effects on macOS).
- Media: `formcut_import_media`, `formcut_list_media`, `formcut_media_proxy`, `formcut_find_scenes`,
  `formcut_transcribe` (sentences with their times; the small model by default), `formcut_speech_range` (RPC
  `speech.range`: `mediaId`, `start`, `end` in source seconds; answers `start`, `end` and `source`, the span someone
  speaks found in the audio, refused when there is none).
- Lining up recordings: `formcut_sync_clips` (RPC `sync.start` and `sync.status`: starts the job, then reads its
  progress and result with the job's id; `formcut_cancel_render` stops it).
- Rendering: `formcut_render` (format, quality, rate, size, codec, ten bit, exact, audio bitrate, a loudness target
  with a true-peak ceiling), `formcut_render_audio`, `formcut_render_status`, `formcut_cancel_render`.
- Delivery checks: `formcut_qc`, `formcut_frame_check`, `formcut_speech_check`.
- Music and cutdowns: `formcut_music`, `formcut_plan_cutdown`.
- Device library: `formcut_devices` (RPC `devices.list`, optional `id`; `GET /api/devices` and
  `GET /api/devices/{id}/model`): the ten device models with their screens (inner and cover, size, aspect, suggested
  pixels, cut-outs), the parts that pose (lid, fold, stand, ranges in degrees), backlight and finishes.
- Device clips: `formcut_device` adds one on a new track (a clip of kind `device`, through `clip.add`) or changes one
  (the `clip.device` edit: a patch merged into the clip's `device` block, `camera`, `pose` and `screens` key by key,
  null removing a key, the result checked against the library). The block: `id`, `finish`, `screens.inner` and
  `screens.cover` (each `mediaId` or `timelineId`, `offset` in seconds, `fit` cover or contain), `pose` (lid, fold,
  stand in degrees, within the device's ranges), `camera` (yaw, pitch, distance with 1 framing the device, fov, roll,
  panX, panY), `backlight`, `exposure`, `light`, `shadow`, `screenBrightness`. Each number is keyframable as
  `device.<name>` (device.yaw, device.fold, device.backlight); other `device.` names are refused.
- Camera moves: `formcut_focus_motion` (the `clip.focus-motion` edit: `areas` as `[x0, y0, x1, y1]` on the clip's
  picture in visiting order, `speed` fast, medium or slow, `loop`, optional `seed` and `margin`; the clip's scale,
  posX and posY keyframes replaced in one edit; `POST /api/focus-motion` returns the keyframes without applying them).
  On a device clip the areas are in stage fractions and the move drives the camera: device.yaw, pitch, distance
  (down to 0.1), panX and panY keyframes, each stop centred on the front-most device point under its area through the
  renderer's own camera, with an alternating turn; the route takes `mode` camera, `camera`, `device` and `pose`.
- Effect packages: `formcut_package_guide`, `formcut_add_package`, `formcut_preview_package`, `formcut_list_packages`,
  `formcut_remove_package`.

`formcut_render_status` opens every reply with `state:` and a numeric `progress:` (then `file:`, or `reason:` when a job
failed or was interrupted). Tools that need a measurement of a source first (the frame, speech and cutdown checks)
start a job on the first call and say so; poll `formcut_render_status` with its id, then call again. The `cutdown`
sub-skill in `.claude/skills/formcut-mcp` walks a whole cutdown through these tools, and the `remove-speech` sub-skill
removes the footage of sentences a person names (transcribe, `formcut_speech_range`, then `timeline.cut-range`).

### v2.5.7 to v2.6.2: delivery and cutdowns

`project.export` passes every export option: `codec`, `tenBit`, `exact`, `size`, `rate` (23.976 to 60), `audioBitrate`
(kbps), `loudness` (integrated LUFS) and `truePeak` (dBTP, default -1): the mix gets one measured gain that reaches the
target without passing the ceiling. A rate more than 0.2% from the project's is sampled from the timeline at that rate.
`project.export_audio` renders the mix alone. Jobs are kept in jobs.json in the data folder at each status change;
after a restart finished jobs are found again and an export caught mid-render is queued again under its own id
(`interrupted`, with the reason, when it cannot be). `job.result` carries a failed job's `error` and returns a finished
job's result whole when it is not a file.

- `media.qc` (`job` or `id`, optional `edits`, `loudness`, `truePeak`): duration, frames, rate, codecs; exact and
  perceptual (mpdecimate) repeats; freezes; black and flash frames; the first and last frame against the sharpest of
  their own shot's first and last second; loudness, range and true peak; clicks at the given edits; `passed` and
  `reasons`.
- `timeline.frames` (`id`, `rate`, `fix`): each video clip's predicted repeated frames from its source's measured
  cadence; with `fix`, the smallest change that removes them (an in-point shift up to 3 source frames and a speed-up
  up to 2%, else a push of 0.10% scale an output frame) as one edit.
- `timeline.cuts` (`id`): every sounding clip's in and out point checked against its source's voice map (Silero VAD,
  the `voice-activity` model): unsafe with speech on both sides within 100 ms, the nearest pause given.
- `media.transcribe` (`id`, `size`, `language`): a whole library item transcribed as a job.
- `media.music` (`id`, optional `outFrom`, `outTo`): tempo, beat, bar, first beat, final hit; with an out-point range,
  joins a whole number of bars apart whose ends are outside speech. `media.beats` takes its tempo from the same grid.
- `media.cutdowns` (`id`, `length`, `top`): ranked scripts of the length with their exact source segments, bars and
  pauses (whole sentences, an opener that can stand first, bar-aligned joins with natural pauses, music bridges, the
  call to action last on the button); one job first measures what is missing (sentences, voice map, music map).

## Form functions

`form-functions.json` at the repository root declares formcut's Form functions for NodeMode's hub (format
`form-functions`, version 1): typed files in, typed files out, no window and no engine server. Each `entry` is a
callable in `backend/app/functions/`, `fn(inputs, params, out_dir) -> dict`: `inputs` maps each input name to a local
file, the result maps each output name to a file written inside `out_dir`, and a refusal or failure raises
`FunctionError` with a short message. Params are checked against the manifest's schema first, defaults filled in.

- `transcribe` (`media`, a video or audio file) writes transcript.json (model, size, language, provider, duration,
  and segments of start, end, text and words, each word with start and end) and `subtitles.srt` (the caption chunks
  the Captions panel lays out). Params: `model` tiny, base, small, medium or large (default tiny), `language` en,
  auto or a language code (default en; anything but en runs the multilingual model). It is the engine's own
  transcriber (`transcribe.py`), with the model fetched once by the pinned hub fetcher into the models folder.
- `render_project` (`project`, a `.fc` package or a `.fmc` file) writes `video.<format>`. Params: `format` mp4, webm
  or gif (default mp4), `quality` high, medium or low (default high). It is the export behind `POST /api/render/export`
  (`render_api.export_media`) with no engine server. A `.fc` brings its media, LUTs, shaders and fonts; a `.fmc`
  brings only its clips' media, each read at its path relative to the `.fmc`, which must stay inside the `.fmc`'s
  folder (Collect Files makes such a folder). Any media, background image, LUT, shader or font the project names that
  did not come with it is refused, and an mp4 is refused rather than fetching OpenH264 when the FFmpeg has no H.264
  encoder.

From a shell, inside `backend/`:

```sh
python -m app.functions run transcribe --inputs '{"media": "talk.mp4"}' --params '{"model": "base"}' --out out
python -m app.functions run render_project --inputs '{"project": "cut.fc"}' --params '{"format": "webm"}' --out out
python -m app.functions manifest --write
```

`run` prints the result as one JSON line, or the error on stderr with exit status 1. Every call, from the shell or
through an entry, checks its params and inputs and then runs in a child process whose `FORMCUT_DATA_DIR` is a fresh,
empty temporary folder, removed afterwards: a function can neither read from nor add to a person's library, and the
caller's environment is left as it was. The models folder is shared, so a Whisper model is fetched once. After changing a function's declaration in
`backend/app/functions/contract.py`, run `manifest --write`; `tests/test_form_functions.py` fails while the file
drifts.
