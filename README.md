<p align="center">
  <img src="assets/app-icon/formcut-256.png" width="128" height="128" alt="FormCut icon: rounded tiles in orange, pink and violet on a dark square">
</p>

<h1 align="center">FormCut</h1>

<p align="center">
  <b>Video editing; a local-first multi-track editor with no account and no upload.</b><br>
  Timeline, colour grading, captions, effects and export,<br>
  on your own machine. One renderer for preview and file, and open to agents.
</p>

<p align="center">
  <img alt="version v2.39.1" src="https://img.shields.io/badge/version-v2.39.1-eef0f4?style=flat-square">
  <img alt="TypeScript and Vite" src="https://img.shields.io/badge/TypeScript-Vite-3178c6?style=flat-square&logo=typescript&logoColor=white">
  <img alt="Python FastAPI" src="https://img.shields.io/badge/Python-FastAPI-3776ab?style=flat-square">
  <img alt="macOS, Windows, Linux" src="https://img.shields.io/badge/macOS%20%C2%B7%20Windows%20%C2%B7%20Linux-native-2f7bf5?style=flat-square">
  <img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache--2.0-3a3a3a?style=flat-square">
  <img alt="Status: Live - v2.39.1" src="https://img.shields.io/badge/status-Live%20--%20v2.39.1-2ea043?style=flat-square">
</p>

<p align="center">
  <a href="https://formcut.formai.tools/"><b>Download FormCut on formai.tools</b></a> ·
  <a href="#run-it-from-source">Run it from source</a>
</p>

<br>

<p align="center">
  <img src="docs/images/formcut-hero.png" alt="FormCut with four panoramic clips and a music track on the multi-track timeline, the media library on the left and the preview showing a Venice sunset frame" width="100%">
  <br>
  <sub>Four clips and a music track on the timeline, the library on the left, the transform inspector on the right.</sub>
</p>

<p align="center">
  <a href="#features">Features</a> · <a href="#everything-in-the-box">In the box</a> · <a href="#built-for-agents">Agents</a> · <a href="#under-the-hood">Under the hood</a> ·
  <a href="#download">Download</a> · <a href="#android">Android</a> · <a href="#run-it-from-source">Run from source</a>
</p>

<br>

<table>
  <tr>
    <td width="25%" valign="top"><h3>What you see is what you get</h3>One renderer draws the preview and the export, so the frame you approve is the frame you ship.</td>
    <td width="25%" valign="top"><h3>Local first</h3>No account, no upload and no telemetry. The engine binds loopback and model downloads are pinned by checksum.</td>
    <td width="25%" valign="top"><h3>A real effect catalogue</h3>Grades, effects, audio chains and transitions, each previewed by the engine, plus packages you can import.</td>
    <td width="25%" valign="top"><h3>Agent-ready</h3>The same editor from the interface, a JSON-RPC surface and an MCP server, so an agent can cut a video.</td>
  </tr>
</table>

<br>

## Features

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/images/formcut-color.webp" alt="The Color tab of the inspector with a waveform scope and lift and gamma wheels beside the preview" width="100%">
      <br><sub>The Color tab with a waveform scope and grading wheels.</sub>
      <h3>Colour grading with scopes</h3>
      Waveform, parade, vectorscope and histogram, lift, gamma and gain wheels, curves and LUTs. The export bakes the same grade.
    </td>
    <td width="50%" valign="top">
      <img src="docs/images/formcut-effects.webp" alt="The effects browser with engine-rendered thumbnails for Sharpen and Edge Detect while a clip is selected" width="100%">
      <br><sub>The effects browser, every thumbnail rendered by the engine.</sub>
      <h3>Browsable effects</h3>
      Pick a category and see each effect applied to a real frame before you add it. Adjustment layers apply a stack to everything beneath.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/images/formcut-export.png" alt="The Export video dialog with format, quality, codec, size and colour options and an estimated file size" width="100%">
      <br><sub>The export dialog with codec, size and colour choices.</sub>
      <h3>Export you can trust</h3>
      H.264, HEVC, AV1, VP9 and GIF, with hardware encoders preferred and a live size estimate. HDR output tags travel with the file.
    </td>
    <td width="50%" valign="top">
      <h3>Captions, tracking and cutout</h3>
      Whisper captions from a local model, motion and planar tracking, and background removal that works out of the box.
    </td>
  </tr>
</table>

## Everything in the box

<table>
  <tr>
    <td width="33%" valign="top"><h4>76 video effects</h4>Blur · Stylize · Distort · Texture · Looks · Masks · Cutout · 74 colour grades · 23 transitions</td>
    <td width="33%" valign="top"><h4>48 audio chains</h4>Voice · Tone · Space · Clean · loudness target and true-peak ceiling on export</td>
    <td width="33%" valign="top"><h4>Formats</h4>Opens: video, audio, HEIC, HEIF, AVIF, TIFF, SRT, WebVTT · Saves: MP4, WebM, GIF · Native: <code>.fc</code></td>
  </tr>
</table>

## Built for agents

FormCut ships an MCP server with 49 workflow tools; the interface, the JSON-RPC surface and the MCP server edit the same project. Tools that only read run at once; before any other tool FormCut asks in its window (Deny, Allow once, Always allow), and Settings, Connections, Outside agents can make that Allowed or Blocked. An allowed agent's pass lasts fifteen minutes, time asleep included. A render or other job it started keeps it longer, until the job is finished and six hours at most, but then only to check or cancel that job. Only the FormCut window can change that choice or make other changes without asking.

```sh
./formcut run mcp        # MCP server on stdio, starts the engine if nothing answers (--check says what it offers)
./formcut claude         # Claude Code here, already connected to the formcut tools
./formcut agents status  # show how Claude Code, Codex, Cursor, Antigravity, Grok Build and OpenCode are set up
```

`.mcp.json`, `.codex/config.toml` and `.cursor/mcp.json` are already wired in this repo; Grok Build reads the same `.mcp.json`. In the app, the terminal panel opens Claude Code, Codex, Cursor, Antigravity, Grok Build, OpenCode or Ollama in a tab already connected to FormCut, and installs any of them that is missing with the maker's own installer. See [`AGENTS.md`](AGENTS.md).

## Extensions

FormCut loads extensions under the Form Extension Contract (API 1): install them with FormPortal, or make one with form.ext and run it from its folder. They appear in the Extensions menu and the Extensions tab, run in a sandboxed frame, ask before they touch the project, and change it only through FormCut's own commands, one undo step per change. The API is in [`docs/EXTENSIONS.md`](docs/EXTENSIONS.md); agents reach them with `formcut_extensions_list` and `formcut_extension_command`, which go through the engine's HTTP RPC to the open window.

## Under the hood

- **One renderer:** decode, effects, masks, grade and composite share one path for the canvas and the file, held together by a golden-frame check in CI.
- **Engine:** Python and FastAPI over FFmpeg's libraries, with WGSL device passes for effects and the CPU path kept as the reference.
- **Interface:** vanilla TypeScript and Vite on one CSS token system, no UI framework and no icon dependency, in 16 languages.
- **Automation:** JSON-RPC 2.0 over HTTP, websocket, stdin, TCP and gRPC, with optimistic concurrency on every edit.
- **Tested:** Python tests under `tests/` plus a window test in `frontend/tests/`, run in CI on every push.

<!-- formbench:start -->
## FormBench

<p>
  <a href="https://formai.tools/benchmarks/formcut/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://formai.tools/benchmarks/formcut/score-dark.svg">
      <img src="https://formai.tools/benchmarks/formcut/score.svg" alt="FormCut's current FormBench scores: Parity and Beyond" width="720">
    </picture>
  </a>
</p>

How FormCut compares with what it replaces and with its open rivals, check by check: [formai.tools/benchmarks/formcut](https://formai.tools/benchmarks/formcut/). The picture always shows the newest scores.
<!-- formbench:end -->

## Download

| Platform | Download | Release |
|---|---|---|
| macOS | [Download FormCut for macOS](https://formai.tools/get/formcut/macos) | [FormCut releases](https://github.com/nodemode-dev/formcut/releases) |
| Windows | [Download FormCut for Windows](https://formai.tools/get/formcut/windows) | [FormCut releases](https://github.com/nodemode-dev/formcut/releases) |
| Linux | [Download FormCut for Linux](https://formai.tools/get/formcut/linux) | [FormCut releases](https://github.com/nodemode-dev/formcut/releases) |
| Android 14+ (arm64) | `formcut-<version>-android-arm64.apk` on the release | [FormCut releases](https://github.com/nodemode-dev/formcut/releases) |

All FormCut builds are compiled by [FormCompiler](https://github.com/nodemode-dev/formcompiler) and released on this repo's Releases page; this repo also holds the source.

**Updates:** FormCut does not update itself. Install [FormPortal](https://formai.tools/formportal/) and it keeps FormCut up to date, or download the new version from [formai.tools](https://formai.tools/formcut/download/).

## Android

FormCut for Android is the same editor and engine on Android 14 or later (arm64): tablets and desktop mode first, phones with the narrow layout. The engine runs inside the app, the window is the desktop's window with its whole menu row, and FFmpeg ships inside the APK as its own LGPL programs.

- **Works there:** the timeline and its preview, effects and the compositor (run in the window's WebGPU where the device has it, else on the CPU), grade, masks, captions, import and export through FFmpeg, cutout and point to select (the models run in the window with onnxruntime-web, on WebGPU where the device offers it, else WebAssembly), the language model providers and the Assistant.
- **Saves:** every export and project file goes through Android's save sheet; files shared to FormCut or opened with it come in from `content:` addresses only, up to 4 GB each.
- **Agents:** the terminal panel lists Claude Code, Codex, OpenCode or Grok Build when Termux has them, and starts them there. It needs two steps once: allow FormCut to run commands in Termux (Android Settings, Apps, FormCut, Permissions), and add `allow-external-apps=true` to `~/.termux/termux.properties`. Ollama is reached by its address; any provider works from the app itself.
- **Not there:** tracking, stabilising and other OpenCV routines that are not ported, and desktop plugins (CLAP, VST3, LV2, OFX), say so in the app.

Build it with `setup/build_android` (see [`android/README.md`](android/README.md)); formcompiler builds the release APK.

## Providers, the Assistant and menus

Settings, AI providers, Language models offers OpenCode, OpenCode Go, Anthropic, OpenAI, xAI, Google, OpenRouter, Ollama and LM Studio, and providers of your own (any OpenAI-compatible address). Keys go to the system keychain, or, without one, to an encrypted file whose key is kept apart; they reach only their own provider. The Assistant, off until you turn it on there, answers in the terminal panel and runs FormCut's own commands. On Linux and Windows FormCut draws its own titlebar with the menus in it (Linux can keep the desktop's titlebar, Settings, Appearance); on macOS the menus are in the menu bar at the top of the screen.

## Run it from source

Prefer it in your browser, or want to contribute? Run the web UI straight from this repo.

**Requires:** Node 18+, Python 3.11 to 3.13, and `ffmpeg` and `ffprobe`. FormCut uses the ones on PATH; when it finds none, it downloads its own checked LGPL build on first run (`FORMCUT_FFMPEG_AUTO=0` turns that off).

```sh
git clone git@github.com:nodemode-dev/formcut.git
cd formcut
chmod +x formcut
./formcut           # installs the engine and the interface on first run, then boots both
```

The interface opens at http://localhost:3040. On first run `.env` is created from `example.env`; every key in it is optional.

**Demo:** open [`demo/index.html`](demo/index.html) in a browser, no install and no network, to play, re-cut, grade, caption and export a finished 48 second film made of real clips and music, or your own files. See [`demo/README.md`](demo/README.md). Two more demos sit beside it and link to each other: [`demos/grade`](demos/grade/README.md) for colour, looks, a LUT, masks, speed ramps and transitions, and [`demos/deliver`](demos/deliver/README.md) for captions from an SRT, ducking, loudness, chapters, a vertical reframe and export presets.

On Windows run `formcut.bat`. The engine listens on http://127.0.0.1:8040; `FORMCUT_DATA_DIR`, `FORMCUT_MODELS_DIR` and `FORMCUT_PORT` in `.env` move its data, models and port.

> [!IMPORTANT]
> **Status:** released. FormCut is built and released for macOS, Windows and Linux.

**Contributing:** branch from `main`, keep changes to source here, and leave packaging and releases to formcompiler. See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`AGENTS.md`](AGENTS.md).

## Repository

| Path | What it is |
|---|---|
| `frontend/` | Vanilla TypeScript and Vite interface |
| `backend/` | Python FastAPI engine, renderer and MCP server |
| `src-tauri/` | Tauri 2 desktop shell |
| `setup/` | Install, boot and build scripts |

Docs: [`.docs/wiki`](.docs/wiki/Home.md) · Agents: [`CLAUDE.md`](CLAUDE.md), [`AGENTS.md`](AGENTS.md) · Contributing: [`CONTRIBUTING.md`](CONTRIBUTING.md)

<br>

---

## Maintainers

| Maintainer | Role |
|---|---|
| [@nodemode-ai](https://github.com/nodemode-ai) | Owner |
| [@gbarnai](https://github.com/gbarnai) | Co-owner |

Code owners are set in [`.github/CODEOWNERS`](.github/CODEOWNERS).

## License

FormCut is licensed under the Apache License 2.0 ([`LICENSE`](LICENSE), SPDX `Apache-2.0`). Copyright 2026 NodeAgentc, Inc. Third-party notices: [`NOTICE`](NOTICE). How FormCut may be used is set out in [`USE_POLICY.md`](USE_POLICY.md).

<sub>Screenshot content: CC0 panoramic video clips made from Poly Haven photos, and music made for the Form family.</sub>

