# Creator workflow

Import media in Media, drag it to a track, then select a clip. The Creator panel under the inspector exposes speed curves, motion presets, visual effects, audio processing, transitions, cutout and advanced assets. Preview and Export use the shared backend renderer.

Choose a speed preset, then edit individual time/rate points. The curve expresses source speed over timeline time; changing it does not automatically change the clip's timeline duration. Use trim to choose duration. A motion preset creates ordinary editable keyframes.

Visual/audio stacks process top to bottom. Each has an amount control; a visual entry's declared parameters render below it as sliders carrying the catalogue's minimum, maximum, step and unit, with a localized label and a reset to the declared default. The renderer clamps incoming values to the same declarations, so out-of-range values from any caller render clamped. Audio volume ranges from zero to four; pan ranges from left to right. Detach audio creates an audio clip preserving timing, then mutes the source video.

Select several clips with Shift or Cmd click, a marquee drag on empty lane space in the select tool, or Cmd+A; Esc clears. Moving, deleting, duplicating, pasting or muting a multi-selection acts on the whole set as one undo step, keeps relative offsets, and a move is refused whole if any member would land on a locked track. New projects start from a format sheet (9:16, 16:9, 1:1, 4:5 and a frame rate); work saves itself two seconds after the last change unless autosave is off in Settings > Project, and unsaved work is journaled so the start screen can restore it after a crash.

Upload a .cube LUT (3D, or 1D) or .wgsl shader under Advanced; the Color section sets how a 3D LUT is sampled (trilinear or tetrahedral) and the clip's input colour: the camera Log it was shot in (Canon Log 3 or Canon Log 2 with Cinema Gamut, S-Log3 with S-Gamut3.Cine, V-Log with V-Gamut, LogC3 with ALEXA Wide Gamut), taken to Rec.709 before the grade. When the file names its Log in its metadata, the section offers it; nothing is applied until it is chosen. Examples are provided in `examples/`. WGSL uses group 0 bindings: 0 is read-only storage array<vec4<f32>> input RGBA, 1 is read-only storage array<f32> containing width, height, time and zero, and 2 is writable storage array<vec4<f32>> output. Entry point `main` uses workgroup_size(64). Index bounds are the shader author's responsibility. Compilation is checked on import.

Expressions support t, duration, value, pi, arithmetic and sin/cos/tan/abs/min/max/sqrt/floor/ceil. They do not execute Python or JavaScript. Blank expression removes the override. Preview selection handles currently reflect keyframes rather than expression-driven geometry.

Open Studio > Local models to download or import segmentation models and Kokoro speech files; the panel also names the Processor the model sessions run on. Downloads are explicit and cancellable. The default object cutout (U2NetP) ships inside the engine, so Remove background works before anything is downloaded; A person (U2Net human segmentation), Fine edges (IS-Net), Video matting (people, an explicit download of upstream's GPL release), and Point to select (SAM 2, with SAM 2.1 tracking fetched beside it for video) are downloads, and Subject (Auto) picks person when the person model finds someone, else object, once both are present. In Creator > Cutout choose the model, set threshold and softness, then Enable cutout. Choose Restore or Erase and paint on preview, or Smart restore and Smart erase, which turn the stroke into a prompt on the frame it was painted on and keep the whole region the segmenter finds there rather than a brush mark. Strokes are saved in source coordinates, a smart stroke with its region and source time; one stroke is one undo step. Remove last stroke or remove cutout to reverse edits.

The launcher (`./formcut`, `formcut.bat`) installs the speech runtime after the main install, idempotently, into an external Python environment in the data directory; `setup/setup_local_ai` or `setup/setup_local_ai.bat` re-runs that step alone. Install the Kokoro model and voices through Studio. Studio > Local speech generates audio into the bin and timeline. Text > Speak uses the same local engine for the selected title. The historical ElevenLabs API remains for compatibility, but those controls use Kokoro.

Studio > Stock media searches Pexels for video or photos with orientation, size and (for photos) colour filters and pages the results. Each card can add the item to the media bin, place it on a new track at the playhead, download the imported file, or open its Pexels page; the photographer credit and page URL are stored with the import.

Templates are full timeline documents. Studio > Templates can save the current document, export/import .fctemplate files, and bind each named media slot to available media. Duration fitting adjusts source rate. LUTs, shaders and imported fonts are embedded and remapped on import. Source footage is represented by slots, not embedded. Filled templates create an unsaved independent project.

Text can use an uploaded TTF/OTF font from the inspector. Use a font containing the script you intend to render; platform fallback cannot guarantee all glyphs. The interface is fully translated into sixteen languages, every key and every phrase in each, with Arabic, Persian and Hebrew right to left; the [Translation](Translation) page says where the strings live.

## The effect browser

Effects, Filters and Transitions are driven by the engine catalogue rather than a
hardcoded list: 27 visual effects grouped as Blur, Stylize, Distort and Texture,
39 colour grades grouped as Adjust, Film, Warm, Cool and Split, 20 audio chains
as Voice, Tone, Space and Clean, two shape masks, the cutout models and all 12
transitions. Every card's thumbnail is a real render of the example image
through the same effect, mask or transition code the renderer uses, cached on
disk, so a card shows what the effect does. Clicking a card toggles that entry on
the selected clip's own stack; refusals say why (no selection, an audio chain on
a still, a cutout whose model is not installed).

## Timeline interaction

The playhead has a grab handle, and both it and the ruler scrub under pointer
capture: playback pauses, the position snaps to clip edges while the magnet is
on, and it always lands on a frame. Transcription appends captions to the track
named in the caption picker, and if that track already holds clips across the
caption span it creates a Captions track instead, so nothing is written over.

A marked range is a span on the timeline that Extract and Lift act on, drawn as
a band across the tracks. The Pro tab's In and Out set it, and so does Mark
range on a transcript row, which finds where the speech under that sentence
starts and stops in the audio (the voice-activity map when that model is
downloaded, the loudness of that stretch otherwise) and marks from onset to
offset. Extract, in the timeline's tab row, takes the range out of every track
and closes the gap; Lift leaves the gap. Either clears the range. The
transcript only marks: its time buttons seek, and it has no cut, copy or paste
of its own.

V and A tracks (Advanced mode, 2.25.0). Each track head shows its tag, V1 for
the lowest video track counting up and A1 for the first audio track counting
down, with a line between the last video track and the first audio track when
they sit together. Add track adds a video track on top; Add audio track, beside
it, adds one at the bottom. A track made as V or A takes only its own kind of
clip: a sound will not land on a V track, nor a picture on an A track. Detach
audio places the sound on an audio track, and the picture and its sound then
move, trim, split and delete together; the link button in the tab row stops or
restores that for the selected clip. Each track head has a solo button: while
any track is soloed, only soloed tracks are heard, in playback and in the
export. Easy mode shows none of this and keeps one stack of tracks, where a
detached sound moves on its own as before.

Sequences and nesting (Advanced mode, 2.26.0). Nest, in the tab row, turns the
selected clips into a sequence of their own: they keep their places relative to
each other and their tracks' order, and one clip plays the new sequence where
they began, looking and sounding the same, since a sequence is transparent where
nothing is drawn. Double-click a nested clip to open its sequence; the back
button before the tabs returns to the sequence it was in. Duplicate, beside Add
timeline, copies the open sequence. Studio, Project, Timeline structure, Sequence
folder files the open sequence under a folder name, and the media pane lists the
other sequences sorted by folder, ready to drop in as nested clips.

Panels and workspaces (2.27.0). The Panels menu lists Media, Inspector,
Timeline and a new Scopes panel (waveform, parade, vectorscope or histogram of
the preview, drawn on its own so it can stay open while the inspector shows
something else). Any panel can go left, right, bottom or floating. A floating
panel has a bar with its name and Dock: drag the bar to move it, the corner grip
to size it, and drop it near the left, right or bottom edge (the edge lights up
first) to dock it there. Workspaces, in the same menu, switch the whole layout:
Editing (the default), Color (scopes on the left, no media, the inspector's
Color group), Audio (a tall timeline, the Audio group), Graphics (the Text tab,
a short timeline) and Effects (the Effects tab and group). Save keeps the
current layout under a name, double-click one of your own to rename it, and the
cross deletes it. Each interface mode keeps its own.

Sound to (Advanced mode, the Pro tab, 2.27.0). Beside Target track, Sound to
sends a video's sound to an audio track as a linked clip for Insert and
Overwrite, with the picture silent on its own track; With the picture keeps the
sound inside the clip as before.

Trims and three-point editing (the Pro tab). Beside Roll, Slip and Slide, Ripple
In and Ripple Out move one edge of the selected clip and everything after it on
its track, so no gap opens and nothing is covered. The step can be one sample
(1/48000 s) for an audio clip, whose times land on the sample grid; a picture
stays on the millisecond grid and refuses the sample step. Insert and Overwrite
place by any three of the source In and Out and the timeline In and Out: no
timeline marks puts the source's range at the playhead, both timeline marks set
the length (from the source In, or backtimed from the source Out when only that
is marked), and a timeline Out alone backtimes the edit on the timeline. With all
four marked, Fit to fill retimes the source's In to Out to fill the timeline's
In to Out, setting the clip's speed (0.05 to 16). A placement that does not fit
is refused with a line under the buttons, and nothing changes.

Mixer (2.28.0). Panels, Mixer, or the Audio workspace, which puts it on the
right. Each track has a strip: its effects (add one from the list, click one to
remove it), a send to each bus, balance, a fader from off to +12 dB, the peak
from the last measure, mute, solo, and where it goes (the master or a bus). Add
bus makes a bus with the same strip, which feeds the master; the master strip
sits last. Measure plays the mix the export writes and shows every strip's peak
and the master's loudness and true peak; the bar on the master moves while the
sequence plays. A sequence with nothing set in its mixer sounds exactly as it
did before.

Effects with real controls (2.29.0). The effects browser has an Audio Mix
group: Parametric EQ, Compressor, Limiter, Gate, Multiband Compressor and Delay,
each with its own settings in the inspector's Audio group (frequency, gain and
width for the EQ bands; threshold, ratio, attack and release for the
dynamics). Every audio card now shows a test sound before and after the effect.
In a mixer strip, click an effect's chip to open its settings above the strips,
where Remove insert takes it off. The video side gains a Layer group, Drop
Shadow (cast beyond the clip's edges, so a scaled-down picture shows it) and
Crop (each edge and a soft edge), and a Burn-in group: Timecode, Clip Name and
Text Burn-in, whose text is typed in its row of the Effects group.

Essential Graphics (2.30.0). Panels, Essential Graphics, or the Graphics
workspace, which puts it on the right. Browse shows the graphics templates
(Lower third, Headline, Callout, Badge and your own); a click adds one at the
playhead on a new top track and opens Edit. Edit shows the settings the
template's author chose: for a lower third, the name, the title, the bar, the
accent and the name's colour. The bar follows the name and title, so it widens
for a longer name. Under Layers, every layer is listed with all of its
settings; Add puts in a text, a rectangle, an ellipse or an image layer, the
eye beside a setting shows it in Edit, and Save as template keeps the graphic,
with the settings you chose to show, among the templates in Browse.

Audio plugins (2.31.0). The CLAP and VST3 effects installed on the computer
(in the system's standard plugin folders) are listed under Plugins at the end
of a mixer strip's insert list and of the Creator panel's processor list. Once
added, a plugin's row shows its parameters as sliders and Open plugin window,
which opens the plugin's own window; what you set there is saved with the
project, and Close plugin window, or closing the window, ends it. Plugins run
in a program of their own beside formcut: a plugin that crashes takes nothing
else with it, and its sound plays dry until it works again. A project opened
on a computer without one of its plugins keeps the plugin and its settings and
says on its row that it plays dry there.

LV2 and OFX plugins (2.32.0). LV2 audio effects are listed with the CLAP and
VST3 ones and work the same way, their own windows included. OFX video effects
from the system's OFX folder appear in the effects browser under Video effects,
Plugins, each with a card the plugin draws; a click puts one on the selected
clip, and its settings appear in the inspector's Effects group as sliders. An
OFX effect that is not installed on another computer leaves the picture as it
was there and says so on its row.

AudioUnits (2.33.0). On a Mac, the AudioUnit effects installed on the system,
Apple's own included (AUDelay, AUReverb and the rest), are listed under
Plugins with the CLAP, VST3 and LV2 ones, marked AU. Open plugin window shows
the unit's own view, or Apple's generic one for a unit without a view. A
project with an AudioUnit opened on Windows or Linux keeps it, and the row
says it plays dry there.

Project files and linked media. File > Save as project file writes the project to a `.fmc` file wherever you
choose (for instance `~/Documents/Client/Launch.fmc`); from then on every save, the autosave included, writes that file
too. File > Open project file reads one back. Import, on the computer formcut runs on, opens the system's own dialog
and links the files where they are rather than copying them (the library keeps a link to each file, its path and a
fingerprint; deleting it from the library removes only the link). A `.fmc` records, for every file its clips use,
where the file is, where it is relative to the `.fmc` (so a project folder moved or handed over whole finds its
footage), and its fingerprint. When a file is not where the project last found it, the Missing media dialog lists it:
Locate it with the system's dialog and the others are looked for beside it, or Search a folder and every missing file
is looked for there and below, by name and then by fingerprint (a renamed file too); a file of another length is asked
about first. Cmd+S saves; for a project not yet kept in a file it offers Save as project file once, and Shift+Cmd+S always
does. File > Collect files makes a folder named after the project holding its `.fmc` and a copy of every file its clips
use in a Footage folder (two files of one name told apart), the `.fmc` pointing at them relative to itself, so the folder
can be moved, zipped or handed over whole; the project itself stays kept where it was. The start screen opens a
project file too, and shows the `.fmc` each project is kept in. The `.fc` package stays the way to hand a project over
as one zipped file.

Any picture or video can be seen full screen, on its own: View on a media library card (or Space on a focused
card), View on the start screen's media, or a click on a result in Studio's image generator. The viewer sits above
everything; Escape, a click outside its bar, or Close returns, and the arrow keys move through the pictures and videos
beside it.

Caption looks: fourteen ship with formcut, six of them animated, the spoken word
fading in as the words arrive (reveal) or rising into place (rise) over its first
0.15 s. After them comes every installed captions package, among them the ones
installed from the community registry (the effects browser's Community packages).
**Share this look** in the Captions panel saves the panel's look as a captions
package zip, made the way the registry's own packages are, which any formcut
installs as it is and which `setup/registry_entry.py` lists in the registry
(`.docs/registry/README.md`).

## Appearance and layout

The appearance profiles live under Settings, Appearance: Studio, the
form family's profile shared with formvfx and formvis and the default since
2.9.1, AMOLED Black (true black panes for OLED screens), the palettes generated
from one ladder table, plus two behaviours that pick a palette (on every click, or every twenty seconds). Every
profile wears the same family chrome: panes with a near-black rim, tabs in a
darker strip, the chosen tab as a raised pill, and the accent as a tint with a
line on primary actions rather than a solid fill. The accent is separate and
free; a profile names a default and a chosen accent overrides it. A stored
profile and accent are applied before the first paint, so nothing flashes; a
store from before 2.9.1 that held formcut Dark, the old default, opens in
Studio once, and choosing formcut Dark again is kept.

Panes resize by dragging the dividers between them, or from the keyboard with
arrow keys, Home and End once a divider has focus. The side panels can swap and
the timeline can sit above the panes; sizes and slots persist.

## Keyframes

Under the timeline, a lane per animatable property shows a diamond per keyframe.
Click empty lane to add one holding the value the clip already has, drag to move
it frame-snapped, alt-click to remove, double-click to cycle its easing. The
curve view shows one property as value over time with points draggable in both
axes, drawn with the renderer's own sampler, so the line is the animation. Its
eased-curves toggle (on by default) switches between that sampled line and
dashed straight segments between the keyframes. In the inspector, the scale,
position and rotation rows also carry a slider under the number field.

Track heights drag from a grip on the bottom edge of each track head (double
click resets). A work area on the ruler, created by a double press or with B
and N at the playhead, has a grip at each end; playback starts inside it and
loops back to its start, and double-clicking the bar clears it.

## Home screen

The home screen opens on its Start page: a card to start from, the newest
projects, the demos and the templates. A template opens in Studio, where you
choose the media for its slots. The side panel leads to the library behind it:
projects as cards, media as a searchable and filterable grid with thumbnails,
templates, local models and a storage breakdown. The logo in the editor comes
back to the Start page, and Back to the project returns. Files dropped anywhere on it are imported. Media can be renamed,
revealed in the file manager and deleted from there; a rename changes the
library entry only, so a project's references cannot break.


### v0.56.0
Split (S, Cmd+B), rejoin, freeze frame (F), reverse, crop with canvas grips, vertical flip, reattach from either clip, canvas alignment guides (Alt bypasses), the Easy tool tray, the per-kind clip panel, favourites and hover audition.


### v0.57.0
Full title styling in the inspector, double-click typing on the canvas, a ten-style gallery, presets that carry their font, and captions with model, placement, size, words per caption, cancel and typed lines.


### v0.58.0
Replaying an unchanged range is served from cache, an edit re-renders only its own span, and volume and fade changes are heard immediately during playback.


### v0.59.0
A thirteen-control colour panel, imported LUTs as library looks with intensity, keyframes on effect parameters and volume, linear and inverted masks, In/Out/Combo animations that survive trimming, audio strength sliders, and tape-style pitch.


### v0.60.0
Remove background in Easy with four modes, and an export sheet offering codec, size, 10-bit and a live size estimate.


### v0.61.0
Import an effect package, open a template that brings its own music and fonts, follow the OS light or dark setting, and drop in a corrected translation without waiting for a release.


## The current surface, in the order you would use it

1. **Bring media in.** Drop files, import from the library, pull from Pexels, paste a link into the media downloader (any site yt-dlp supports), or generate an image, a video or a sound with your own provider key.
2. **Lay it out.** Multiple timelines with tabs you can reorder by dragging, rename by double-clicking and remove; multi-select with a marquee; a magnetic main track that closes gaps; per-timeline width, height and frame rate.
3. **Cut.** Split (S), split everything under the playhead (Cmd+B), rejoin pieces, ripple delete, freeze a frame (F), reverse a clip, reattach detached audio.
4. **Frame.** Crop with grips on the canvas, flip, and move or scale with alignment guides that snap to edges, centres, thirds and other layers.
5. **Grade and treat.** A thirteen-control colour panel first, then effects, then LUT looks at any intensity, then shader, then key, cutout and mask, then the transform.
6. **Mask.** Fourteen shapes with angle, feather and invert, or draw a path with the pen tool and edit its anchors and bezier handles.
7. **Animate.** Keyframe any transform property, effect parameter or volume, with real cubic-bezier easing and named presets, or use an In, Out or Combo animation slot that rescales when the clip is trimmed.
8. **Title.** Weight, italic, outline, shadow, plate, line height, letter spacing, wrap and opacity; a gallery of ten styles; type straight onto the canvas.
9. **Caption.** Transcribe locally with Whisper in tiny, base or small, choose placement, size and words per caption, or type the lines yourself.
10. **Set the range.** Drag the composition range on the ruler to choose what plays and what exports.
11. **Export.** H.264, HEVC, AV1 or VP9, 10-bit where supported, at a size and frame rate you choose, with an estimate before you commit.
