# formcut wiki

formcut is a local-first multi-track video editor with no account and no upload: a timeline, colour grading with scopes, effects, captions, tracking, cutout and export. A vanilla TypeScript window holds the project; a Python engine over FFmpeg's libraries renders every frame, and the same renderer draws the preview and the exported file. It runs in a browser against its local engine, as a Tauri desktop app, and as an Android app, and agents drive it over JSON-RPC and an MCP server.

**Current version:** v2.37.1 · **Stack:** Python and FastAPI over FFmpeg with Rust kernels (engine), vanilla TypeScript and Vite (window), Rust and Tauri 2 (desktop shell), Kotlin and Chaquopy (Android shell) · **Platforms:** macOS, Windows, Linux, Android, web (local browser)

## Status at a glance

| Area | State |
| --- | --- |
| Timeline, editing, grading, effects, audio, captions, export | Stable, in the released desktop builds; golden frames compare preview and export in CI |
| JSON-RPC and MCP automation (48 MCP tools) | Stable; the RPC contract is checked in CI ([[Automation]]) |
| Planar tracking, screen replacement, cutdowns | Working; see [[Architecture]] |
| Local generative models (Krea 2, FLUX.2 klein) | Apple silicon only ([[Models]]) |
| Providers and the Assistant | **In testing** · live provider calls not verified in the v2.37.0 notes |
| Own titlebar on Linux and Windows, macOS menu bar | **In testing** · only Linux was run for v2.37.0 |
| Android app | **In testing** · built by formcompiler's experimental Android extra; never run on a device or emulator (BUILD_NOTES) ([[Android]]) |
| Agents in Termux on Android | **Not verified** |

## Where to go

- Using the app: [[User-Manual]], then [[Manual-Editing]], [[Manual-Color-Effects-and-Audio]], [[Manual-Captions-AI-and-Agents]], [[Manual-Export-and-Saving]], [[Manual-Settings]] and [[Manual-Android]]; the longer feature tour is [[Creator-workflow]]
- New machine or new contributor: [[Getting-Started]]
- How the parts fit together: [[Architecture]]
- Subsystems: [[Automation]] · [[Agents-and-MCP]] · [[Extensions]] · [[Models]] · [[Translation]] · [[Packaging]] · [[Android]] · [[Licences]]
- Conventions, CI and branches: [[Development-Workflow]] and `.docs/BRANCHING.md`
- Cutting a release: [[Releasing]]
- Something broke: [[Troubleshooting]]

## Where things live

| Path | What it holds |
| --- | --- |
| `frontend/src/engine` | the document, its commands, history, persistence, timing and easing |
| `frontend/src/ui` | panes, popouts and overlays |
| `backend/app` | the renderer, the effect catalogue, media, jobs, automation and the model manager |
| `mcp/` | the launcher for the MCP server (the server is `backend/app/agent_mcp.py`) |
| `src-tauri/` | the desktop shell |
| `.docs/wiki` | these pages |

Every release is on the [Releases page](https://github.com/nodemode-dev/formcut/releases), with its downloads, checksums and the changes it carries.

## Editing this wiki

The source of truth is `.docs/wiki/` in this repository. Edit pages there on a `docs/*` branch and merge them through a pull request. The publish workflow (`.github/workflows/publish-wiki.yml`) copies the folder to the GitHub wiki on every push to main that touches it. Direct edits in the GitHub wiki interface are overwritten by the next publish. The GitHub wiki must have one page created by hand once, in the GitHub interface, before the first publish can push to it.

Formatting rules for every page: no emoji anywhere, no em dash (use an interpunct `·`, a comma, a colon or parentheses), versions written vX.Y.Z with dots, times in US Eastern, real paths rather than abstract descriptions.
