# Manual: Saving, exporting and sharing

## Projects

- **Autosave** saves your project quietly two seconds after each change (Settings, Project, Autosave turns it off). Every unsaved change is also kept in a recovery journal: if FormCut stops, the start screen offers **Unsaved changes found** with Restore and Discard.
- **File > Save project** (Mod+S). For a project not yet kept in a file it asks once where to save it as a project file (`.fmc`); **Save as project file…** (Shift+Mod+S) always asks.
- **File > Open project file…** opens a `.fmc`. The start screen's Recent projects and the home screen's Projects tab open saved projects too.
- **File > Collect files…** makes a folder named after the project with its `.fmc` and a copy of every file its clips use, the project pointing at them relative to itself, so the folder can be moved, zipped or handed over whole. Not on Android.
- **A whole project with its media**: the home screen's Export as .fc (the project with its media) writes a `.fc` package; dropping one on FormCut imports it.
- If another window or an agent saved a newer version, a bar says **This project changed elsewhere**, when it did and the title there if that differs, with Reload and Keep my copy.
- A project whose file could not be written says so on its card on the home screen until a save writes it again.
- **Templates**: Studio, Timeline templates saves the current project as a reusable template with named media slots, and exports and imports `.fctemplate` files.

## Exporting video

1. File > **Export** (or the Export button).
2. **Format**: MP4, WebM or GIF.
3. **Quality**: High, Medium or Low.
4. **Codec**: Auto, or the ones this computer can encode (H.264, HEVC, AV1, VP9); hardware encoders are preferred and the dialog says which encoder it will use.
5. **Size**: the Timeline's size or another; **10-bit colour** where the codec allows; **Exact preview colours (slower)**; **Transparent background** (MP4 as ProRes 4444, GIF as a zip of PNG frames with the sound beside them in `audio.wav`).
6. Check the **Estimated size**, then **Start export**, or **Add to queue** to collect several and **Render all** in the Render queue (Clear finished tidies it).

Drag the composition range on the ruler to choose what plays and what exports.

When this computer has no H.264 encoder of its own, FormCut can use Cisco's OpenH264 (Settings, Advanced, H.264 without a hardware encoder); with that off, an MP4 is saved as WebM and the dialog says so.

## Sharing

After an export, the dialog offers **Post the last export to TikTok**, **Post the last export to Instagram** and **Save the last export to the cloud** (Google Drive or Dropbox). Each needs its sign-in under Settings, AI providers. **Webhooks** there can tell another system when an export finishes, optionally with the file.

## On Android

Every export and project file is saved through Android's save sheet (ACTION_CREATE_DOCUMENT): choose the place and name each time. Files shared to FormCut or opened with it come in up to 4 GB each. Collect files… is not available. See [[Manual-Android]].

## Related

[[User-Manual]] · [[Manual-Settings]] · [[Packaging]]
