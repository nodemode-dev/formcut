# Manual: Captions, AI, agents and extensions

FormCut's AI runs on your computer where it can: captions, speech, cutout and tracking use local models you download once. Language models of your choice drive the Assistant, and coding agents can edit your project with your permission.

## Captions

1. Select a video or audio clip on the timeline.
2. Press **Captions** (the timeline's tools bar, or the Easy tray), or Transcribe selected clip.
3. Choose the **Model**: Tiny (fastest), Base, Small, or Medium and Large, which run in the engine (Large is the most accurate). Choose the **Language** (English, or Auto (multilingual)), the **Track**, **Placement** (Top, Centre, Bottom), **Size** and **Words** per caption (Auto or a number).
4. FormCut transcribes and adds the captions to the track you named. If that track already has clips across the caption span, it makes a new Captions track instead, so nothing is written over.

You can also type caption lines yourself, or import an SRT or WebVTT file. The transcript's rows can mark a range on the timeline around a sentence.

## Speech

- **Speak** (Speak selected title) reads the selected text clip aloud with the local speech engine and adds it to the audio track. Pick the **Voice**.
- Studio, **Local speech** installs the local speech runtime once and generates audio into the media bin and timeline.
- Settings, AI providers, **Generate speech** uses a hosted speech provider with your key and lands the clip at the playhead.

## Local models

Studio, **Local models** downloads or imports the models for cutout, point to select, video matting, speech and more, and names the processor they run on. Downloads are explicit, cancellable and checked against their published checksum. The default object cutout ships with FormCut, so Remove background works before you download anything. On Apple silicon, Studio's Generate image and Generate video can run Krea 2 and FLUX.2 klein locally, with LoRAs. [[Models]] lists every model with its licence.

The models folder can move: the home screen's **Models** tab has Choose models folder, Use the default folder and Copy downloaded models; FormCut uses the new folder after it restarts.

## The Assistant

1. Settings, **AI providers**, **Language models**: choose a Provider (OpenCode, OpenCode Go, Anthropic, OpenAI, xAI, Google, OpenRouter, Ollama, LM Studio, or Add your own for any OpenAI-compatible address), its Address and Model (List models finds them), and paste a key. Keys go to the system keychain, or to an encrypted file without one, and only to their own provider.
2. Turn on the **Assistant** there. It is off until you do.
3. Ask in the agent terminal (Window > Agent terminal, Mod+J), for example "add a marker" or "split at the playhead". It runs FormCut's own commands, the ones the menus show.

## Coding agents in the terminal

Window > **Agent terminal** (Mod+J) opens a panel that starts Claude Code, Codex, Cursor, Antigravity, Grok Build, OpenCode or Ollama in a tab already connected to FormCut. A program that is missing has an install button that runs its maker's own installer.

## Outside agents and permission

Claude Code, Codex and other MCP clients can edit your project through FormCut's MCP server. Reading never asks. The first time an agent wants to change something, FormCut asks: **Let an outside agent change your work?**, naming the agent and the tool, with **Deny**, **Allow once** and **Always allow**. Settings, **Connections**, **Outside agents** sets the default: Ask each time, Allowed or Blocked. An allowed agent's pass lasts fifteen minutes. Settings, Connections also shows the command to connect any MCP client (AI agents), the systems driving the engine (Orchestrators) and a live **Activity** list of jobs you can cancel. Developers: [[Agents-and-MCP]].

## Extensions

Extensions add features without changing FormCut: small web pages in a sandboxed frame that change the project only through FormCut's own commands, one undo step per change.

- Install them with FormPortal, or make one with form.ext and run it from its folder.
- They appear in the **Extensions** menu and the **Extensions** tab. Each asks before it touches the project.
- Agents reach them only through the open window. [[Extensions]] has the details.

## Related

[[User-Manual]] · [[Manual-Settings]] · [[Models]] · [[Automation]]
