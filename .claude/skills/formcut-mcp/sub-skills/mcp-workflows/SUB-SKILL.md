---
name: mcp-workflows
description: "Do real work in formcut through its MCP tools: assemble a cut from local files and render it, make precise edits with raw commands, and build a rough cut from detected scenes, with the recovery steps for stale revisions, failed renders and interrupted jobs."
---

# MCP Workflows

## Purpose

Turn a request like "cut these three clips together and give me an mp4" into the right sequence of tool calls, carrying each handle from the call that returns it to the call that needs it. The exact tool list, with parameters, limits and defaults, is `references/tools.md`; quote names from there, never from memory.

## Before any workflow

1. `formcut_status`. If it does not return a version, stop and load `../mcp-setup/SUB-SKILL.md`.
2. Paths are on the machine running the engine, and must be absolute. A path from the user's own machine is only valid if the engine runs there too.
3. Keep a running note of every id and revision returned. The server remembers nothing.

## Workflow 1: assemble a cut and render it

Trigger: "put these files together", "make a video from these clips", "export this as an mp4".

1. `formcut_import_media` with `path`, once per file. Each returns a media id, its kind and its duration. The file is copied into the library; the original is untouched.
2. `formcut_create_project` with `title`, and `width`, `height`, `fps` if the user named them (defaults 1920, 1080, 30). Returns the project id and its first revision.
3. `formcut_add_clip` for each clip, in order: `project_id`, the `revision` returned by the previous call, `media_id`, `start` on the timeline in seconds, `duration`, `track` (0 is the top track), and `source_in` to start partway into the source. Each call returns the revision the next one must carry. Place clips end to end by starting each where the previous one ends; a still image needs an explicit `duration`.
4. `formcut_get_project` to confirm the clips, the frame and the total duration match what was asked.
5. `formcut_render` with `project_id`, `file_format` (`mp4` or `webm`) and `quality` (`low`, `medium` or `high`). Returns a job id at once; rendering takes minutes.
6. `formcut_render_status` with the job id until it reports done, which carries the output path. Poll at a sensible interval, not in a tight loop. Report the path to the user.

## Workflow 2: precise edits with raw commands

Trigger: trimming, splitting, effects, keyframes, transitions, anything the named tools do not cover.

1. `formcut_get_project`: the current revision and the clip ids on each track. Commands address clips by id.
2. `formcut_capabilities`: the edit operation names and project properties the engine accepts. Build commands only from names listed here.
3. `formcut_catalogue` when the edit names an effect, transition or blend mode: `kind` is `video`, `audio`, `transitions`, `blendModes` or `all`, and `group` narrows it (for example Blur, Adjust or Voice). Use the ids it returns.
4. `formcut_edit` with `project_id`, `revision` and `commands_json`: a JSON array of commands, for example `[{"op": "clip.split", "clipId": "abc", "time": 2.0}]`. Send related changes in one call so they land at one revision.
5. `formcut_get_project` again to confirm the result.

## Workflow 3: a rough cut from detected scenes

Trigger: "split this recording into its shots", "keep the best moments", "cut out the dead air between scenes".

1. `formcut_import_media` for the long recording, if it is not already in `formcut_list_media`.
2. `formcut_find_scenes` with `media_id` and `sensitivity` from 0 to 1 (default 0.5; higher finds more cuts). It returns each cut's time and the segments between them, and changes nothing.
3. Choose segments with the user, then build the cut: `formcut_create_project`, and one `formcut_add_clip` per kept segment, with `source_in` at the segment's start and `duration` its length, placed end to end on the timeline. To cut an existing clip at the scene times instead, use `formcut_edit` with `clip.split` commands.
4. Render as in workflow 1, steps 5 and 6.

For large or awkwardly encoded footage, `formcut_media_proxy` with `build` true makes previewing fast. Exports always read the original, so a proxy never lowers render quality.

## Workflow 4: make an effect package

Trigger: "make a look", "create a filter", "design a preset", "a vintage film effect I can reuse", "add an effect package".

A video package is a stack of formcut's own effects and grades, run by the same renderer as everything else, so it previews and exports alike and needs no code. Audio packages are filter chains added through the interface as a .zip; the tools here add video packages.

1. `formcut_package_guide`: the manifest format, every effect id with its parameters and ranges, and every grade setting with its range. Pass `group` (Blur, Stylize, Distort or Texture) to list one group in full. Use only ids, parameter names and values it lists.
2. Design the stack, usually a grade first and a finish after it:
   - A `grade` step sets the colour: temperature and tint for warmth, lift and contrast for the tone, saturation, per-channel shadows and highlights for split toning, sepia. Settings not named stay neutral.
   - Then one to three effect steps for texture: grain, vignette, light-leak, dust, halftone and the rest, each with an `amount` from 0 to 1 and `params` for its controls. Amounts from 0.3 to 0.8 read as a finish; 1 is the full effect.
   - Every step costs render time on every frame. Four steps is plenty; the heavier effects (oil-paint, crt-screen, clarity, lens-flare, stained-glass) are best alone.
   - Give it a lowercase id with hyphens, a name, and a `category` to group it in the browser. `names` can carry the name in each interface language.
3. `formcut_add_package` with the manifest. A refusal names the exact problem, such as a setting a grade does not have or a value outside its range; fix that and add again.
4. `formcut_preview_package` with its id: the rendered picture, as the effects browser shows it. Judge it; to refine, change the stack and add again with the same id, which replaces it.
5. Use it like any effect: its id is in `formcut_catalogue` (group Packages), and workflow 2 applies it to a clip with `formcut_edit`.

`formcut_list_packages` lists what has been added and any that failed to load. `formcut_remove_package` deletes one; formcut's own looks cannot be removed, and a package a saved project uses is refused with the projects' names, since they would not load without it.

## Workflow 5: run an extension's command

Extensions (Form Extension Contract, API 1) run in the formcut window, not in the engine, so these two tools need the window open. They reach it through the engine's HTTP RPC; `python -m app.cli` cannot run extension commands.

1. `formcut_extensions_list`: each extension's id, version, source, state and commands. A row in state `refused` carries the reason (wrong product, newer API, `minimum_app`); it cannot run. With the window closed the list still comes back, marked as such, without permission state.
2. `formcut_extension_command` with the id and command from that list, and `args` if the command takes any. The first run of an extension version shows formcut's consent dialog to the person; the call waits for them, and Not Now fails it with code -32001. Say so to the user instead of retrying.
3. An extension changes the project through formcut's own commands, as one undo step, so re-read the project (`formcut_get_project` after a save, or ask the person) before further raw edits.

## Workflow 6: picture and sound on V and A tracks

Trigger: "put the music on an audio track", "add a V2", "split the sound off and keep it in sync", "solo the dialogue".

A track can be a video track or an audio track. `formcut_tracks` shows each track's V or A tag, whether its kind is set or read from its clips, its mute, solo and lock, and which pictures and sounds are linked. An older track has no kind and takes the kind of what it holds, so nothing changes for it.

1. `formcut_edit` with `{"op": "track.add", "kind": "video"}` puts a new V track on top (the next V number) and `"kind": "audio"` puts an A track last. A clip added or moved onto a track with a kind must match it: audio on A, everything else on V. A refusal says so; pick the right track index.
2. `clip.detach` with `clipId` and the sound's `mediaId` places the picture's sound on an audio track, linked to it. With `"follow": true`, `clip.move`, `clip.split`, `clip.remove`, `clips.move` and `clips.remove` move, cut or delete the linked partner too, as the window does in Advanced mode.
3. `clip.unlink` and `clip.link` with either clip's id stop or restore that. `clip.reattach` puts the sound back inside the picture.
4. `track.update` with `track` (its index) and `patch` sets `name`, `locked`, `hidden`, `muted`, `magnetic`, `solo` or `kind`. While any track is soloed, only soloed tracks are heard, in the export as well as in playback.

## Workflow 7: sequences and nesting

Trigger: "nest these clips", "make the intro its own sequence", "duplicate this timeline", "put the openers in a folder", "what does this sequence contain".

A project holds up to thirteen sequences (timelines); a clip of kind `timeline` plays one inside another.

1. `formcut_sequences`: every sequence's index, id, name, folder, counts and length, which one is open, and which sequences each one plays.
2. `formcut_nest` with the clip ids from `formcut_get_project`, an optional `name`, and `follow` true to take linked pictures and sounds along. The clips move into a new sequence at the same places relative to each other, and one clip plays it where they began, so the cut looks and sounds the same.
3. `formcut_edit` with `{"op": "timeline.duplicate", "index": 1}` copies a sequence, `{"op": "timeline.update", "index": 1, "patch": {"folder": "Openers"}}` files it in a folder (an empty folder removes it), and `{"op": "project.settings", "patch": {"activeTimeline": 1}}` opens one so edits apply to it.

## Workflow 8: three-point edits from a source

Trigger: "drop 4 seconds of the interview at 0:12", "insert this shot and push the rest later", "overwrite the middle with the B-roll", "put the sound on A2".

1. `formcut_tracks` to choose the tracks: a picture goes on a V track, a sound on an A track.
2. `formcut_place` with `media_id`, `at` on the sequence, `source_in` and `duration` in the source, `mode` (`overwrite` replaces that range on the track; `insert` makes room on every unlocked track, so the cut after it moves later), `track`, and for a video `sound_track` to put its sound on an audio track, linked and in sync, with the picture silent.
3. `formcut_get_project` to confirm; an insert changes the times of everything after `at`, so read the clip ids again before further edits.

## Workflow 9: mix a sequence

Trigger: "bring the music down under the dialogue", "add a reverb bus", "send the voice to the reverb", "what is the loudness", "make it -14 LUFS".

1. `formcut_mixer`: every track's strip (fader in dB, balance, mute, solo, inserts, sends, output), the buses and the master.
2. `formcut_edit` with `mixer.set`: `{"op": "mixer.set", "target": "track", "track": 1, "patch": {"gain": -8}}`. A track's patch takes `gain` (-96 to 24 dB, -96 is off), `pan` (-1 to 1), `inserts` (a list of `{"id", "amount"}` from `formcut_catalogue` kind `audio`, at most 8), `sends` (`[{"bus": id, "level": dB}]`, after the fader) and `output` (a bus id, or `"master"`); a bus's takes `name`, `gain`, `pan`, `inserts`, `muted`; the master's `gain`, `pan`, `inserts`. A value of null removes the setting. `{"op": "bus.add", "name": "Reverb"}` adds a bus (its id is in `formcut_mixer`), `{"op": "bus.remove", "bus": id}` removes it and any output or send to it.
3. `formcut_meter`: every strip's peak and the master's loudness and true peak, measured on the mix the export writes. For a loudness target on the file itself, `formcut_render` takes one.

## Workflow 10: an effect with its settings

Trigger: "EQ the voice", "cut the low end", "compress the dialogue", "limit the music to -1 dB", "gate the noise", "add an echo", "put a drop shadow on the picture-in-picture", "crop the sides", "burn in the timecode", "write DRAFT over it", "show the clip name".

1. `formcut_catalogue` with kind `audio` (group `Mix` holds `parametric-eq`, `compressor`, `limiter`, `gate`, `multiband-compressor`, `delay`) or kind `video` (group `Layer` holds `drop-shadow` and `crop-edges`; `Burn-in` holds `timecode`, `clip-name` and `text-burn`).
2. `formcut_effect` with the clip, the effect id and `settings_json`, for example `{"lowGain": -6, "mid2Gain": 3}` for the EQ, `{"threshold": -24, "ratio": 4}` for the compressor, `{"ceiling": -1}` for the limiter, `{"left": 10, "right": 10}` for the crop. A setting outside its range or a name the effect does not have is refused with the full list of its settings and ranges, so one call shows them. `text` is the words `text-burn` writes; `timecode` writes the sequence's time and `clip-name` the clip's name by themselves. `remove` takes one off. To set a bus's or the master's insert, use `mixer.set` (Workflow 9) with `{"id", "amount", "params"}` entries.
3. `formcut_render` or `formcut_frame_check` to see the result: the preview and the export draw these the same way.

## Workflow 11: a lower third or other graphic from a template

Trigger: "add a lower third for Dana Ortiz", "put a name title on the interview", "a headline card", "a LIVE badge in the corner", "change the bar to blue", "make the name bigger".

1. `formcut_graphics` (read-only): the templates (`lower-third`, `headline`, `callout`, `badge`, and the user's own, whose ids start `own-`) with the controls each exposes; with `project_id`, every graphic clip already on the sequences with its controls' values and its layers.
2. `formcut_graphic` with `template`, `start`, `duration` and `values_json`, for example `{"name": "Dana Ortiz", "title": "Producer", "bar": "#1f3a93"}`. It lands on a new top track unless `track` is given. The bar of a lower third follows the name and title it carries, so a longer name widens it by itself.
3. To change one later, `formcut_graphic` with `clip_id` and `values_json`. For anything not exposed, `layers_json` patches a layer by id: places and sizes are percent of the frame (`x`, `y`, `w`, `h`; text `size` is percent of the frame's height), colours are `#rrggbb`, and null removes a setting. A value out of range or a colour in another form is refused by name.
4. `formcut_frame_check` at a time inside the clip to look at it. The preview and the export draw graphics the same way.

## Workflow 12: a CLAP, VST3, LV2, AudioUnit or OFX plugin on a clip or a strip

Trigger: "put my FabFilter EQ on the dialogue track", "use the Valhalla reverb on the music bus", "which plugins do I have", "set the plugin's mix to 30 percent", "add the OFX glow to the intro clip", "use my LV2 compressor", "put AUDelay on the music", "take the plugin off".

1. `formcut_plugins` (read-only): the plugins installed on this computer with their ids (`plugin:clap:[plugin id]`, `plugin:vst3:[class id]`, `plugin:lv2:[plugin URI]`, `plugin:au:[type, subtype and manufacturer codes in hex]` on macOS, or `plugin:ofx:[identifier]`) and kind (audio, or video for OFX), effects first, and the plugin files that could not be used with the reason. `rescan` looks again after a plugin was installed. If it says the plugin host is not installed, plugins cannot run here: say so and stop.
2. `formcut_plugins` with `plugin_id`: that plugin's parameters, each with its id, name, range and default. Read them before setting any; a VST3 parameter runs from 0 to 1 whatever it means.
3. `formcut_plugin_insert` with `plugin_id` and either `clip_id`, or `target` track (with `track`), bus (with `bus`, from `formcut_mixer`) or master, and `params_json` by parameter id, for example `{"0": 0.5}`. `amount` mixes it in like any effect. The same call with the same plugin changes its values; `remove` takes it off. A video (OFX) plugin takes `clip_id` only: it draws on that clip's picture, and a mixer strip refuses it. Its parameters are numbered by parameter and component, so a colour's red, green and blue have three ids; read them from step 2.
4. `formcut_meter` or `formcut_render_audio` to hear or measure an audio plugin, `formcut_frame_check` to look at a video one. A plugin that is missing, refuses to load or crashes plays dry and does not stop a render; `formcut_plugins` then shows its last problem. The plugin's own window is opened from formcut's Mixer or Creator panel by the person, never by an agent.

## Workflow 13: trims, fit to fill, and timelines to and from other editors

Trigger: "roll that cut a few frames later", "slip the B-roll half a second", "slide the insert", "tighten the gap after the intro", "nudge the dialogue by 3 samples", "fit this shot into that gap", "send the timeline to the colourist as an EDL", "open this OTIO".

1. `formcut_get_project` for the clip ids and the revision.
2. `formcut_trim` with `operation`: `roll` (the edit point after the clip), `slip` (which part of the source plays, in place), `slide` (the clip between its neighbours) or `ripple` with `edge` `in` or `out` (that edge and everything after it on the track, no gap left). `delta` is in `unit` seconds, frames or samples; an audio clip lands on the 48 kHz sample grid, so a sample trim is exact. A refusal says why and changes nothing.
3. Fit to fill: `formcut_edit` with `{"op": "edit.fit", "track": n, "clip": {... "start", "sourceIn", "mediaId", "kind"}, "sourceOut": s, "end": e, "mode": "overwrite"}`; the clip's speed is set so the source range fills `[start, end)` (0.05 to 16). Lift a range, leaving the gap: `{"op": "edit.lift", "start": a, "end": b}`.
4. `formcut_timeline_export` (read-only) with `format` `otio`, `edl` (one track, `track`), `fcp7` or `fcpxml` returns the file's text and what the format could not carry; save it yourself.
5. `formcut_timeline_import` with the file's text, `format` and the revision adds it as a new, opened timeline; media is matched by name in the library, so `formcut_import_media` the footage first. Read the report it returns.

## Workflow 14: line up cameras and sound recorders by their sound

Trigger: "sync the two cameras", "line the recorder up with the video", "match the lavalier to the interview", "the sound drifts out by the end".

1. `formcut_add_clip` each recording whole, roughly anywhere, best with each device on its own track. `formcut_tracks` and `formcut_get_project` give the track and clip ids.
2. Choose the reference: the recording that ran longest and hears everything, usually the main camera or the mixer's recording. Ask the person when it is not clear.
3. `formcut_sync_clips` with `project_id`, `revision` and `reference` (a list of clip or track ids) starts the job. Leave `clip_ids` out to move everything else. `reach` limits how far a clip may move, which helps when the same music plays again and again. Leave `drift` on. `unmatched` `track` puts what matches nothing on a track of its own.
4. The same tool with the `job_id` until `state: done`. It takes some seconds for each few minutes of material. Report each clip that was not matched with its reason, and each one marked `check by ear`: its match may be another playing of the same sound, so it was left where it is, with how far it may belong from there. Move such a clip only after the person has listened.
5. Mute the camera sound that is no longer wanted with `clips.mute`. To take the whole thing back, tell the person to undo once.

A clip that matched but was not moved says why: a locked track, or a magnetic one, which closes its own gaps. Unlock it or switch that off with `track.update`, then run it again. For the angles of a multicam timeline, use `formcut_edit` with `{"op": "timeline.sync-angles", "timelineId": "..."}`.

## When something goes wrong

- **Stale revision.** The edit is refused and the reply carries the current revision. Call `formcut_get_project`, rebuild the command against what the project now contains (someone, or another agent, changed it), and retry once. Never retry with a guessed revision.
- **Engine not answering.** The reply names the address it tried. Stop and load `../mcp-setup/SUB-SKILL.md`; nothing in a workflow fixes a stopped engine.
- **A tool name does not resolve.** Compare with the host's listing and `references/tools.md`. There is no tool for a verb the list does not have; use `formcut_edit` with an operation from `formcut_capabilities`.
- **A package refused.** The reply names the step and the setting. Correct that one thing against `formcut_package_guide` and add again; do not guess other keys.
- **An edit refused as invalid.** Call `formcut_capabilities` and correct the operation name or property; do not invent operation names.
- **A render fails or is cancelled.** `formcut_render_status` gives the reason. Fix the cause it names, then call `formcut_render` again; `formcut_cancel_render` stops a render that is no longer wanted, and discards its partial output.
- **An interrupted, half-finished job.** Do not start over. `formcut_list_projects` and `formcut_get_project` show what already exists; `formcut_list_media` shows what was imported. Continue from the last step that landed, so nothing is imported or added twice.

## Is it the tools or this skill

When a step fails, call that tool directly, with this skill not loaded. If the direct call also fails, the fault is in the server or the engine, and no change to this skill fixes it: record it as such and load `../mcp-setup/SUB-SKILL.md`.

## Gate

The user has the output path from `formcut_render_status`, or a named, reported reason why not, and every id and revision used came from a tool's reply.
