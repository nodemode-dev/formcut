# Development Workflow

How changes to formcut are made, checked and merged. The branch model and the pull request flow are in `.docs/BRANCHING.md`; `CONTRIBUTING.md` is the contributor's short version.

## Conventions

- **Read the living logs first.** `backend/HASHOUT_LOG.md`, `frontend/HASHOUT_LOG.md`, `src-tauri/HASHOUT_LOG.md`, `android/HASHOUT_LOG.md` and the demo logs record why the code is the way it is. Add an entry in the same change. `BUILD_NOTES.md` records what was built and checked for the current release, and what was not.
- **Comments.** Keep code comments short; the reasoning belongs in the commit message and the HASHOUT log, not in the source.
- **Surgical edits.** Manual, single-region edits; no bulk replacement, sed, patch or codemods.
- **Zero flash.** Mounted controls and their focus are preserved; lists are patched, not rebuilt. Every version is driven in a real browser before it is released.
- **Versions** are written vX.Y.Z with dots in tags, branch names and prose.
- **Commits** are Conventional Commits with a body that says why. nodemode-ai's own work is committed as `nodemode-ai <mackin@nodemode.ai>`, and the owner signs it with `fpush`. A contributor, and any chat or agent working for one, commits under the contributor's own name and GitHub email; nobody re-authors, re-signs, squashes or rebases another person's commits.
- **Characters.** No emoji and no em dash in markdown.
- **Names.** "Grok Build", never "Grok CLI".
- **Translations.** Every new string needs all sixteen languages; CI checks the locale key counts ([[Translation]]).
- **Licences.** Every model, binary or asset that ships gets its row first; `python setup/notices.py --check` fails CI otherwise ([[Licences]]).

## Skills for agents working on the code

`.claude/skills/formcut-skillset/` is the pack for changing formcut: its director routes to engine-architect, interface-architect, timeline-and-render, orchestration-and-mcp, build-discipline and android-providers-menus. `.claude/skills/formcut-mcp/` (mirrored in `.agents/skills/`) is for using formcut through MCP. After changing the MCP server, run `./formcut agents sync`: it regenerates the formcut-mcp skill's tool reference, writes `agents/manifest.json` and mirrors the skill to `.agents/skills/`; `./formcut agents sync --check` exits 1 when anything drifted.

## What CI runs

`.github/workflows/checks.yml` runs on pull requests into main and on pushes to main and `compile_v*`. A push to main that touches only documentation skips the run; pull requests always run, because the ruleset requires these checks.

| Job | What it checks |
| --- | --- |
| interface (Ubuntu, macOS, Windows) | `npm ci`, `npm audit --audit-level=low`, `npx tsc --noEmit`, `npm run build`, locale key counts match, and the language pack has no blank rows |
| engine (Ubuntu, macOS, Windows) | ruff 0.16.8 lint and format check on `backend/app`, `mcp`, `setup` and `tests`; the native kernels; `compileall`; `python -m pytest tests -q`; `python setup/notices.py --check`; golden frames (preview against export) with `setup/golden_frames.py`; exports read back with ffprobe and the RPC contract with `setup/output_checks.py`; a frame-rate bench; the engine imports and its routes mount once |
| window smoke | builds the window and runs `frontend/tests/window` with Playwright |
| desktop shell | the Tauri shell compiles and is formatted, with the sidecar and interface stubbed |

On Linux the engine and desktop shell jobs install packages with apt. Ubuntu's own servers sometimes answer while they sync, which shows as "File has unexpected size ... Mirror sync in progress?". Those jobs drop the slow Azure mirror, add two fallbacks, let apt retry each file 3 times, and run `apt-get update` up to four times, 30, 60 and 120 seconds apart, before installing from whatever index they have. If a run still fails at that step, rerun it: nothing in the repository caused it.

`.github/workflows/publish-wiki.yml` copies `.docs/wiki` to the GitHub wiki on pushes to main that touch it.

## Local checks before a pull request

```sh
ruff check backend/app mcp setup tests
ruff format --check backend/app mcp setup tests
python -m pytest tests -q
(cd frontend && npm run build)
python setup/preflight.py        # before a release commit
```

## Related

[[Getting-Started]] · [[Releasing]] · [[Troubleshooting]] · [[Translation]]
