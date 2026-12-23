# User Manual

This manual is for the person editing video with FormCut. It uses the labels as the app shows them in English; the app also runs in fifteen other languages. Developer pages start at [[Architecture]]. [[Creator-workflow]] is a longer tour of every feature in the order you would use it.

FormCut works on your own computer: no account, no upload. The preview and the exported file come from the same renderer, so the frame you approve is the frame you ship. Work saves itself two seconds after your last change.

## Starting

When FormCut opens, the Start page offers **New project**, **Open project file…**, **Demo project** and **Import files**, then **Recent projects**, the demos and the templates. Drop media or an exported project anywhere on it. **Settings > Appearance > Language** changes the language of the interface. A new project starts from a format sheet: 9:16, 16:9, 1:1 or 4:5 and a frame rate.

The first time, FormCut asks **How do you want to edit?**

| Mode | What you get |
| --- | --- |
| Easy | Labelled tools, galleries and a magnetic main track. A tool tray: Add media, Text, Captions, Voice, Stock, and for a selected clip Split, Delete, Duplicate, Speed, Volume, Animate, Adjust, Filters, Remove background, Crop, Freeze, Reverse, Fade, Voice effects, Denoise. Easy leaves out the View menu, the blade tool, ripple delete, Add track, timeline tabs, nesting, the work area, the Blend and Track sections, and the Connections and Advanced settings |
| Advanced | Every pane, tab, tool and setting |

Choose later in Settings, Interface mode, where you can also make, import and export your own profiles.

## The window

| Part | What it does |
| --- | --- |
| Menu bar | File, Edit, View, Extensions, Window, Help. On macOS they are in the system menu bar; on Windows and Linux FormCut draws them in its own titlebar |
| Media | The left pane, with tabs: Media, Text, Transitions, Effects, Filters and Templates, plus tabs such as Stickers, Music, Sounds, Extensions, Devices, Browser and Pro where the layout has them |
| Preview | The canvas. Drag, scale and crop clips on it, with alignment guides (hold Alt to ignore them) |
| Inspector | The right pane for the selected clip, in groups (Video, Audio, Effects in Advanced, Color) and sub-tabs (Basic, Speed, Animation, Adjust, Repair). Sections include Transform, Timing, Text, Blend, Mask, Key, Track and Color |
| Timeline | Tracks and clips, the playhead, markers, and the tools bar: Select, Blade, Split at playhead, Detach audio, Ripple delete on selected track, Delete, Snap, Captions, Speak, Add track, Fit timeline, Zoom out, Zoom in |
| Scopes, Mixer | Panes you can show in Advanced mode: waveform, parade, vectorscope and histogram; the audio mixer |
| Studio | A popout for stock media, the media downloader, generating images, video and audio, recording, templates, local media, local speech, local models, ComfyUI and the agent terminal |

Drag the dividers to resize panes (or focus a divider and use the arrow keys, Home and End). The side panels can swap and the timeline can sit on top; the layout is kept.

## Menus

| Menu | Items |
| --- | --- |
| File | New project (Mod+N), Open project file…, Save project (Mod+S), Save as project file… (Shift+Mod+S), Collect files…, Export |
| Edit | Undo (Mod+Z), Redo (Shift+Mod+Z), Copy clip (Mod+C), Paste clip (Mod+V), Duplicate clip (Mod+D), Select all (Mod+A), Add marker (M), Split at playhead (S), Rejoin, Freeze frame (F), Detach audio, Reattach audio, Delete clip (Delete) |
| View | Zoom In (Mod+=), Zoom Out (Mod+-), Actual Size (Mod+0) for the interface; Play or pause (Space), Start (Home), End (End) |
| Extensions | Commands extensions add; see [[Manual-Captions-AI-and-Agents]] |
| Window | Minimise, Maximise, Fullscreen, Agent terminal (Mod+J), Settings |
| Help | Demos: High Country (cutting), Demos: Last Light (colour), Demos: Why I went to the woods (delivery), each opened as a new unsaved project |

Mod is Command on macOS and Ctrl elsewhere.

## Pages of this manual

| Page | Covers |
| --- | --- |
| [[Manual-Editing]] | Media, the timeline, cutting, tracks, keyframes, titles, the Pro tab and its keyboard layouts |
| [[Manual-Color-Effects-and-Audio]] | The colour panel, scopes, LUTs, effects, transitions, masks, cutout, tracking, audio and the mixer |
| [[Manual-Captions-AI-and-Agents]] | Captions, speech, local models, generating media, the Assistant, agents and extensions |
| [[Manual-Export-and-Saving]] | Project files, Collect files, exporting video, sharing |
| [[Manual-Settings]] | Every Settings section |
| [[Manual-Android]] | FormCut on an Android tablet or phone |

## Common tasks

**Cut a short video**

1. New project, choose 9:16 and a frame rate.
2. Drop video files on the window, or press Add media.
3. Drag clips to the timeline. Move the playhead and press S to split; select a piece and press Delete.
4. Add text from the Text tab and captions from the Captions tool.
5. File > Export, choose the format and quality, press Start export.

**Undo**

Edit > Undo (Mod+Z) and Redo (Shift+Mod+Z). History keeps 200 steps; a slider drag is one step.

## Related

[[Creator-workflow]] · [[Troubleshooting]]
