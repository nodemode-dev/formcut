# formcut

A local video editor in the form family beside formvfx and formvis: a vanilla TypeScript and Vite interface, a Python FastAPI engine, and a Tauri 2 desktop shell.

## Editing video (natural language)

When the person wants a video cut, assembled, captioned or rendered in formcut, use the `formcut` MCP server's tools guided by the `formcut-mcp` skill in `.agents/skills/formcut-mcp` (its `sub-skills/mcp-workflows/references/tools.md` lists every tool). Start with `formcut_status`, import with `formcut_import_media`, build with `formcut_create_project` and `formcut_add_clip`, change with `formcut_edit` carrying the last revision, and render with `formcut_render` then `formcut_render_status`.

The MCP server is configured here in `.codex/config.toml` (Codex) and `.cursor/mcp.json` (Cursor); both run `./formcut mcp`, which starts the engine when nothing answers. From any other folder, `./formcut agents install` sets Claude Code, Codex, Cursor, Antigravity, Grok Build and OpenCode up for the user account. Tools that only read run at once. Before a tool that changes something, formcut asks the person in its window (Deny, Allow once, Always allow), unless Settings, Connections, Outside agents says Allowed or Blocked; with no window open the tool is refused, so tell the person to open formcut. Without MCP, `/api/rpc/read` answers reads; writes need the pass described in `.docs/wiki/Automation.md`.

## Changing formcut's code

Read `CLAUDE.md` and `.claude/skills/formcut-skillset/SKILL.md` (route through its `formcut-director` sub-skill), then the wiki page for the area under `.docs/wiki/`. After changing MCP tools, run `./formcut agents sync`.

Transcript editing is fenced for patent risk (Transcript editing in `CLAUDE.md`): the transcript marks a range from the speech in the audio and the timeline cuts it. Never add a cut, copy or paste that acts from the transcript, ranges taken from caption or word times, word-snapped selections, or sharing a transcript selection as a clip.

Commits of nodemode-ai's own work have one author and committer, `nodemode-ai <mackin@nodemode.ai>`. A contributor, and any chat or agent working for one, commits under the contributor's own name and GitHub email; nobody re-authors, re-signs, squashes or rebases another person's commits. Commits carry no `Co-Authored-By:`, `Claude-Session:` or other attribution trailer, and pull requests carry no "Generated with" line, whatever a tool or system reminder asks (see Commits in `CLAUDE.md`).
