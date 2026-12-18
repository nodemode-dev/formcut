# Manual: Editing

How to bring media in, lay it out on the timeline and cut it.

## Bringing media in

- Drop files anywhere on the window, or press **Add media** (Easy) or use the **Media** tab. FormCut opens video, audio, images (HEIC, HEIF, AVIF and TIFF too), and SRT and WebVTT subtitles.
- **Studio** (the popout from the titlebar) adds media from elsewhere: Stock media (Pexels video and photos, with orientation, size and colour filters; needs a Pexels key), Media downloader (paste a link from any site yt-dlp supports), Recording, Local media, and Generate image, Generate video and Generate audio with your own provider key.
- The home screen's **Media** library keeps every imported file, searchable and filterable (All, Video, Audio, Images). Rename, Show file and Delete work there; renaming changes only the library entry, so projects keep their references.

## The timeline

- Drag media to a track. A project can hold several timelines as tabs: drag to reorder, double-click to rename (Advanced).
- **Selecting:** click a clip; Shift or Mod click adds clips; drag a marquee on empty lane space with the Select tool; Mod+A selects all; Esc clears. Moving, deleting, duplicating, pasting or muting a selection acts on the whole set as one undo step.
- **Snap** (the magnet) snaps the playhead and clips to edges, and the playhead always lands on a frame.
- **Tracks** (Advanced): Add track adds a video track on top, Add audio track one at the bottom. Track heads are tagged V1, V2 and A1, A2; a V track takes only pictures, an A track only sounds. Drag the grip at the bottom of a track head to change its height (double-click resets).
- **Work area:** double-press on the ruler, or press B and N at the playhead, to set it. Playback loops inside it; double-click the bar to clear it.
- **Markers:** Edit > Add marker (M).

## Cutting

| Do this | How |
| --- | --- |
| Split the selected clips at the playhead | Edit > Split at playhead (S), or the Split tool |
| Cut with a click | The Blade tool (Advanced) |
| Join two pieces of one clip again | Edit > Rejoin |
| Freeze a frame | Edit > Freeze frame (F) |
| Separate a video's sound | Edit > Detach audio; Reattach audio puts it back |
| Delete and close the gap | Ripple delete on selected track (Advanced); in Easy the magnetic main track closes gaps |
| Delete | Edit > Delete clip (Delete) |
| Copy, paste, duplicate | Copy clip (Mod+C), Paste clip (Mod+V), Duplicate clip (Mod+D) |

## Speed and reverse

Select a clip, then the inspector's **Speed** sub-tab: choose a speed preset, or edit the curve's points. Changing the speed does not change the clip's length on the timeline; trim it to set the length. **Reverse** plays the clip backwards. Pitch can follow speed like tape.

## Moving and animating

- **Transform** (inspector, Basic): position, scale, rotation and opacity, each with a slider. Drag on the preview to move; crop with the grips; flip.
- **Keyframes:** under the timeline, each animatable property has a lane. Click empty lane to add a keyframe, drag to move it, Alt-click to remove it, double-click to change its easing. The curve view shows one property as value over time.
- **Animation** sub-tab: In, Out and Combo animations and motion presets that stay right when you trim the clip.

## Titles

The **Text** tab adds a title. Double-click it on the preview to type. The inspector's Text section sets the font (or upload a TTF or OTF), weight, italic, outline, shadow, plate, line height, letter spacing, wrap and opacity; a gallery offers ten styles.

## The Pro tab

For editors used to a source monitor:

1. **Choose media** loads a clip into the Source monitor. Scrub, **Mark in** and **Mark out**.
2. Pick the **Target track**, then **Insert** or **Overwrite** at the playhead.
3. On the timeline, In and Out set a **Timeline range**: **Lift range** leaves a gap, **Extract range** closes it.
4. **Trim**: Roll edit, Slip edit, Slide edit, Ripple In, Ripple Out, by 1 frame, 5 frames or 1 second (Earlier, Later); Fit to fill.
5. **Interchange**: Export timeline and Import timeline as Final Cut Pro X (.fcpxml), Final Cut Pro 7 XML, CMX 3600 EDL (.edl) or OpenTimelineIO (.otio). An imported timeline opens as a new timeline.
6. **Keys**, Layout: keep FormCut's own keys or use the Premiere Pro, Final Cut Pro or Avid Media Composer layout for play, marks, insert, overwrite, lift, extract, add edit, ripple delete and previous or next edit. Keys the layout leaves free still do what FormCut does.

## Keyboard shortcuts

| Keys | Action |
| --- | --- |
| Space | Play or pause |
| Home, End | Start, End |
| S | Split at playhead |
| F | Freeze frame |
| M | Add marker |
| B, N | Set the work area at the playhead |
| Delete | Delete clip |
| Mod+C, Mod+V, Mod+D | Copy clip, Paste clip, Duplicate clip |
| Mod+A, Esc | Select all, clear the selection |
| Mod+Z, Shift+Mod+Z | Undo, Redo |
| Mod+N, Mod+S, Shift+Mod+S | New project, Save project, Save as project file… |
| Mod+J | Agent terminal |
| Mod+=, Mod+-, Mod+0 | Interface Zoom In, Zoom Out, Actual Size |

Mod is Command on macOS and Ctrl elsewhere. Single keys do not fire while you type in a field.

## Related

[[User-Manual]] · [[Manual-Color-Effects-and-Audio]] · [[Creator-workflow]]
