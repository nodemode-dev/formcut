# Branching Model

How formcut's branches, pull requests, releases and tags work. formcut is maintained by a small team: one owner with a co-owner, plus outside contributors through pull requests. Main is the only long-lived branch; everything lands on it through a reviewed pull request.

## The branches

```
main ─────●────────●─────────●────────────●──── protected, always releasable
           \      /  \      /              \
            fix/..     feat/..              compile_vX.Y.Z   made by formai-build
                                                             at a release commit
```

| Branch | Role | Rules |
| --- | --- | --- |
| `main` | The release branch, releasable at every commit | Protected by `.github/rulesets/main.json`: pull requests only, every check in `checks.yml` passing on an up-to-date branch, a code-owner review after the last push, no force-push, no deletion. Repository admins can bypass it. |
| `feat/[area]-[slug]` | New capability | Branch from main, pull request back to main. |
| `fix/[area]-[slug]` | Bug fix | Branch from main, pull request back to main. |
| `docs/[slug]` | README, wiki, BUILD_NOTES only | Branch from main, pull request back to main. |
| `chore/[slug]` | Tooling, scripts, dependencies, CI | Branch from main, pull request back to main. |
| `compile_vX.Y.Z` | What formcompiler builds | Created or fast-forwarded by the owner's `formai-build` at main's release commit. Never pushed by hand, never merged back. Kept as the record of what was built. |

## Area prefixes

Use the part of the code the change mostly lives in: `engine`, `render`, `timeline`, `ui`, `automation`, `mcp`, `android`, `desktop`, `models`, `i18n`, `release`, `docs`.

## Workflow

1. `git switch main && git pull`, then `git switch -c fix/[area]-[slug]`.
2. Commit in small steps, Conventional Commits (`fix(render): ...`) with a body that says why. No emoji in commit messages. nodemode-ai's own work is committed as `nodemode-ai <mackin@nodemode.ai>`. A contributor, and any chat or agent working for one, commits under the contributor's own name and GitHub email; nobody re-authors, re-signs, squashes or rebases another person's commits.
3. Run the checks CI runs ([[Development-Workflow]] in the wiki).
4. For nodemode-ai's own work, the owner's `fpush` signs the commits, pushes and opens the pull request. A contributor opens theirs from their fork.
5. The pull request merges into main with a **merge commit**, never squashed and never rebased, once the checks pass and the code owner approves.

## Release and tags

1. The last commit of a release series is `chore(release): X.Y.Z`, bumping every version site and adding the CHANGELOG section ([[Releasing]] in the wiki).
2. After it merges, the owner runs `formai-build`, which makes `compile_vX.Y.Z` at main's head and starts formcompiler.
3. formcompiler builds, then opens the draft release `vX.Y.Z` on this repository with the tag at that commit. The owner publishes it.

Versions are semver. Tags read `v` then three dot-separated integers, `vX.Y.Z`, always with dots, never underscores or hyphens inside the version. Tags live on main's release commits only.

## GitHub protection settings

One-time: import `.github/rulesets/main.json` (Settings, Rules, Rulesets, New ruleset, Import a ruleset). Check that the bypass list shows Repository admin and that the required checks match the job names in `.github/workflows/checks.yml`; `.github/rulesets/README.md` explains it.

## The wiki

Edit pages in `.docs/wiki/`, never in the GitHub wiki interface. `.github/workflows/publish-wiki.yml` publishes the folder when it changes on main. The wiki needs one page created by hand once before the first publish.
