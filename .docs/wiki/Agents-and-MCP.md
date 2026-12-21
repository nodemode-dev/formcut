# Agents and MCP

formcut is open to agents in three ways: an MCP server with 48 workflow tools, the JSON-RPC surface it wraps ([[Automation]] has every method), and a terminal panel in the window that starts coding agents already connected. This page is the map; [[Automation]] is the reference.

## Layout

| Path | What lives there |
| --- | --- |
| `backend/app/agent_mcp.py` | The MCP server: 48 tools, each a thin wrapper over the RPC |
| `mcp/formcut_mcp.py` | The launcher for the MCP server |
| `setup/mcp_stdio.py` | `./formcut mcp`: starts the engine if nothing answers, then serves MCP on stdio |
| `setup/agents.py` | `./formcut agents install`, `sync`, `status` |
| `backend/app/orchestration.py` | The RPC dispatcher the tools call |
| `backend/app/agent_access.py` | The pass an outside agent asks for, and the prompt in the window |
| `frontend/src/dock/` | The terminal panel's agent tabs |
| `.claude/skills/formcut-mcp/` | The skill for using formcut through MCP (mirrored to `.agents/skills/formcut-mcp/`); `.claude/skills/formcut-mcp/sub-skills/mcp-workflows/references/tools.md` is the generated tool list |
| `agents/manifest.json` | What formcut offers agents, written by `./formcut agents sync` |

## Transports

- **MCP:** stdio only (`mcp.run(transport="stdio")`). The packaged app runs it as `formcut-engine run mcp`; from source, `./formcut run mcp`. `mcp` and `--mcp` do the same, and `run mcp --check` prints one line with the version and the number of tools.
- **JSON-RPC 2.0:** `POST /api/rpc` and the `/api/rpc/ws` websocket on the engine (127.0.0.1:8040 from source), and `python -m app.cli` over stdin, TCP, a Unix socket or gRPC.

## Consent

Tools that only read run at once. Before any other tool, formcut asks in its window, "Let an outside agent change your work?", naming the agent and the tool, with Deny, Allow once and Always allow. Settings, Connections, Outside agents sets it to Ask each time, Allowed or Blocked. An allowed agent's pass lasts fifteen minutes; a render or other job it started keeps it longer (until the job ends, six hours at most), but only to check or cancel that job. Only the formcut window can change that choice.

## Connecting each agent

| Agent | How |
| --- | --- |
| Claude Code | `.mcp.json` in this repository; `./formcut claude` starts Claude Code here connected; `./formcut agents install claude` registers it for your user account with the skill; the terminal panel's Claude Code tab |
| Codex | `.codex/config.toml` in this repository; `./formcut agents install codex`; the terminal panel |
| Cursor | `.cursor/mcp.json` in this repository; `./formcut agents install cursor`; the terminal panel |
| Antigravity | `./formcut agents install antigravity` (the MCP server only, in Antigravity's mcp_config.json under the .gemini folder in your home folder); the terminal panel |
| Grok Build | Reads this repository's `.mcp.json`; `./formcut agents install grok` (the MCP server only, in `~/.grok/config.toml` or `$GROK_HOME/config.toml`); the terminal panel |
| OpenCode | `./formcut agents install opencode` (the MCP server only, in OpenCode's opencode.json under your config folder); the terminal panel |
| Ollama | The terminal panel's Ollama tab runs your model; no formcut tools |
| FormMCP, through FormPortal | FormPortal starts the installed app's `formcut-engine run mcp`, named in the release's `form-app.json` (`agents.mcp.binary` and `args`, from `agents/manifest.json`'s `mcp.launch`). Releases before 2.37.3 named no program, so FormMCP could not load formcut's tools (issue #75); update formcut in FormPortal |

`./formcut agents install` with no names sets up all six; `./formcut agents status` says which clients are on this computer and whether the skill is in step. Settings, Connections, AI agents shows the command to paste into any other MCP client.

## The terminal panel

Window > Agent terminal (Mod+J) opens the panel. It opens Claude Code, Codex, Cursor, Antigravity, Grok Build, OpenCode or Ollama in a tab already connected to formcut, and installs a missing one with its maker's own installer. The Assistant (Settings, AI providers, Language models) answers in the same panel. On Android, Claude Code, Codex, OpenCode and Grok Build run in Termux ([[Android]]).

## The contract

1. Every tool is a wrapper over an RPC method; add the method in `backend/app/orchestration.py` first, with the same semantics as the window's command.
2. A tool that changes anything goes through the consent gate; never add a path around it.
3. After changing the tools, run `./formcut agents sync` so the skill's tool reference and the manifest match; CI checks the skill's Markdown.
4. Extensions are reached only through the open window (`formcut_extensions_list`, `formcut_extension_command`), so their consent is asked there ([[Extensions]]).

## Related

[[Automation]] · [[Extensions]] · [[Manual-Captions-AI-and-Agents]]
