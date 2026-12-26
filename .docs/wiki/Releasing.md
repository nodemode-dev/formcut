# Releasing

formcut builds nothing for release in its own repository. formcompiler (nodemode-dev/formcompiler) builds every form* app from its registry entry (apps/formcut.json there) and opens a draft release `vX.Y.Z` on this repository's Releases page, which the maintainer reviews and publishes. This repository supplies the build scripts: `setup/build_release` and `setup/release_assets`. The root `RELEASING.md` has the full detail of the zips, signing and failed builds; this page is the current flow.

## The release flow

1. **The work** lands on main through pull requests, merged with a merge commit, never squashed ([[Development-Workflow]]). `.github/rulesets/main.json` requires the checks and a code-owner review.
2. **The release commit** is the last of a series: `chore(release): X.Y.Z`. It changes every version site (below) and adds the release's section to `CHANGELOG.md`. `python setup/preflight.py` then refuses a version that disagrees anywhere, a build that refers to a missing file, a workflow that does not parse, or an ffmpeg licence that has not been decided.
3. **The pull request.** The owner's `fpush` signs nodemode-ai's own commits (a contributor's commits stay as their author made them, see [[Development-Workflow]]), opens the pull request and merges it with a merge commit once `checks.yml` passes.
4. **The build.** The owner runs `formai-build` in formcompiler, which creates (or fast-forwards) `compile_vX.Y.Z` at main's head and starts the release. Nobody pushes a compile branch by hand now; `RELEASING.md` still shows the older `git push origin main:refs/heads/compile_vX.Y.Z`. `checks.yml` also runs on `compile_v*`.
5. **The gate.** formcompiler reads the version from `backend/app/main.py` (`APP_VERSION`) and checks that `checks.yml` passed on that commit.
6. **The desktop builds.** In `commands` mode formcompiler runs `setup/build_release --target $FORMCOMPILER_TRIPLE` on each platform its entry lists: macos-arm64, macos-x64, linux-x64 and windows-x64. (`RELEASING.md` still says Intel Macs are not built by the release; the registry entry now lists macos-x64.) Each makes the interface, the engine with the Rust kernels, OpenCV without its own FFmpeg, formcut's verified LGPL ffmpeg from formai-binaries, the app and one zip (`setup/package_release.py`); Windows also gets its NSIS installer. The artifacts are `release-dist/*.zip`, `release-dist/*-setup.exe` and `release-dist/*.deb`.
7. **The Android extra** (experimental) runs `setup/build_android "$FORMCOMPILER_VERSION"` on Ubuntu 24.04 and adds the APK; its failure does not block the release ([[Android]]).
8. **Assets and notes.** `setup/release_assets --version ... --dir ...` writes SHA256SUMS, the release manifest and notes from `setup/release_notes.py`: a download table, how to open each app and the commits since the last release.
9. **Publish.** The maintainer reviews the draft and publishes it. FormCut has no updater of its own: FormPortal updates it.

## Version sites

The v2.37.1 release commit (`git show --stat a8ac8ccc`) changed these, and every release changes the same set by hand:

| File | What changes |
| --- | --- |
| `backend/app/main.py` | `APP_VERSION` (formcompiler reads the version here) |
| `frontend/package.json`, `frontend/package-lock.json` | `version` (the lockfile in two places) |
| `src-tauri/Cargo.toml`, `src-tauri/Cargo.lock` | the shell crate's version |
| `src-tauri/tauri.conf.json` | `version` (the Android build reads its default here) |
| `form-functions.json` | the version of the Form functions manifest |
| `README.md` | the version badge and the status badge |
| `CHANGELOG.md` | the release's section |

`setup/preflight.py` checks these sites agree.

## The CHANGELOG

Newest first, from v2.37.0 on; earlier releases are on the Releases page and in their release commits. Each section opens with one sentence, then New, Improved, Changed and Fixed, written for the person using FormCut. The headings in the file are written as the bare number (`## 2.37.1`); write versions with the v prefix everywhere else.

## Signing

formcut holds no signing keys; formcompiler does. On macOS the app, the engine sidecar and the bundled ffmpeg are signed with the Developer ID and notarized when formcompiler has the Apple identity, and signed ad hoc otherwise. On Windows formcompiler signs formcut.exe, the sidecar and the installer. Details are in `RELEASING.md`.

## Related

[[Development-Workflow]] · [[Packaging]] · [[Android]] · [[Licences]]
