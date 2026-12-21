# Manual: Settings

Window > **Settings**, the gear or Mod+comma opens a window with a rail of sections on the left, joined to it by a line. The rail can collapse to icons, the arrow keys move through it, and the window moves by its head; FormCut remembers both. Changes apply at once.

## Project

- **Frame**: Width, Height and Frames per second. Applies to preview and export.
- **Autosave**: save quietly a moment after each change. On by default.
- **Sync**: pick a **Sync folder** your own sync client carries; this project's package follows every save there. Nothing is uploaded by FormCut.

## Playback

- **Preview**, Preview width: smaller previews play faster.
- **Proxies**: preview heavy footage from small copies; exports always read the originals. Preview from proxies, Proxy size, and per clip Make proxy or Rebuild proxy.

## Appearance

- **Profiles**: the 26 looks every form app has, then **More looks**: FormCut's own, two of them random (a new palette on every click, or every twenty seconds). FORM-DARK is the default; AMOLED Black uses true black for OLED screens. FormCut can also follow the system's light or dark setting.
- **Accent colour**: recolours icons and controls; Match the profile follows the chosen profile.
- **Interface size**: View > Zoom In (Mod+=), Zoom Out (Mod+-) and Actual Size (Mod+0) do the same.
- **Applications menu** (Linux AppImage): Add to the applications menu.
- **Titlebar** (Linux): Use the desktop's titlebar instead of FormCut's own; the menus then sit in their own row.

## Interface mode

Easy or Advanced, and **Your profiles**: Customise which panes, tabs, tools and settings show, Import profile, Export profile, Delete profile and Reset. See [[User-Manual]].

## AI providers

- **Language models**: the Provider, Name, Address, Model (List models) and key for the Assistant, and the switch that turns the Assistant on ([[Manual-Captions-AI-and-Agents]]). Add your own and Remove provider.
- Keys for the services FormCut can use, each with Save key, Test and Remove: Stock photos and video (Pexels), Hosted speech, Video upscaling with Topaz AI, Posting to TikTok, Posting Reels to Instagram, Import from and save to Google Drive, Import from and save to Dropbox. A key shows whether it is Stored by the engine, From the environment or Not configured. Keys are held by the engine, never by the browser and never in a project.
- **Webhooks**: Add a webhook address; FormCut tells it when work finishes, optionally sending the video file too, signed with a Signing secret.
- **Phones and other computers**: Allow paired devices on this network, then Pair a device with the code shown.
- **Generate speech**: type what it should say and press Generate; the clip lands at the playhead.

## Connections

(Advanced mode.) **AI agents**: the command to paste into Claude Code, Codex, Cursor and any other MCP client. **Outside agents**: when an outside agent wants to change something, Ask each time, Allowed or Blocked. **Agent dock**: Show agent dock tour again; the tour otherwise shows once. **Orchestrators**: the systems driving this engine. **Activity**: live jobs from the event stream, each with Cancel. It also says when this FormCut was installed by FormPortal, and where.

## Plug-ins

The folders FormCut looks in for CLAP, VST3, LV2, AudioUnit and OFX plugins, with the standard ones listed and your own added or removed, and the plugins found.

## Advanced

(Advanced mode.) **API keys**: keys read from the environment (`.env` beside the launcher when running from source; copy `example.env` to `.env` and restart). **H.264 without a hardware encoder**: use Cisco's OpenH264 when this computer cannot encode H.264 itself (downloaded once, about 1 MB, under Cisco's licence for personal and non-commercial use; Remove deletes it). **Reset**: Reset appearance, local to this browser.

## About

The version, the Apache License 2.0, and the third-party notices.

## Related

[[User-Manual]] · [[Manual-Captions-AI-and-Agents]] · [[Troubleshooting]]
