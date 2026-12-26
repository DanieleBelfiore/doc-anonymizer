---
paths:
  - ".github/**"
  - "docs/releases/**"
  - "resources/**"
  - "package.json"
  - "vite.config.ts"
---

# Build and release

## Build

```bash
npm run build:vite      # Build React frontend → dist/
npm run build           # Full build: Vite + electron-builder → dist_electron/
```

Production builds require two binaries in `resources/bin/`: the compiled Python sidecar (`engine-bin`) and the Ollama sidecar (`ollama`/`ollama.exe`). CI builds both (see `.github/workflows/release.yml`) — the Ollama binary is downloaded from the official GitHub releases and, on Linux and Windows, trimmed of the CUDA/ROCm backends (CPU inference); the macOS one is shipped whole and uses Metal (seen in the build log of version 1.6.3). It is verified with a serve+health-check smoke test on each target OS.

For local production testing, build the Python sidecar manually:
```bash
cd engine && source venv/bin/activate
pyinstaller --onefile --name engine-bin --distpath ../resources/bin engine/processor.py
```
and copy an `ollama` binary into `resources/bin/` yourself (e.g. `cp $(which ollama) resources/bin/`).

## Release

No manual tags: every push to `main` runs `.github/workflows/release.yml` (except pushes that only touch the landing page or Markdown files, see its `paths-ignore`), which computes the next version from the commit prefixes since the last `v*` tag (`.github/scripts/next-version.sh`), builds the installers on all platforms and publishes the release, creating the tag on the built commit. `‼️ BREAKING` bumps major, `📦 NEW` minor, `📖 DOC` / `🤖 TEST` / `🦄 RELEASE` release nothing, anything else bumps patch. `[skip release]` in the newest commit subject postpones the release to the next push. `package.json` stays at `1.0.0`: CI sets the real version before building. Script tests: `bash .github/scripts/next-version.test.sh`.

**Branches** (since 2026-11-09):

- Work happens on `develop`, which runs no pipeline. `main` only receives pull requests from `develop`, when the owner wants a release.
- The pull request runs the tests and the typecheck (`test` job). The merge to `main` builds and releases without running them again, so nothing reaches `main` without a pull request.
- Merge with a merge commit or a rebase, never a squash: the version comes from the commit prefixes of `develop`.
- Notes for the users: write `docs/releases/<version>.md` (`1.6.4.md`) before the merge, and the release shows them above the generated ones. Needed when users must do something, such as checking old copies: it is the only way to reach them.
  - The number must be the one CI will compute, or the file is ignored: `git log --no-merges --format=%s <last tag>..HEAD | bash .github/scripts/next-version.sh <last tag>`.
- The landing page (`site.yml`) deploys when the merge reaches `main`, or by hand from `main` (Actions → Site → Run workflow), needed after changing a Netlify variable.

**The repository must stay public for these builds to stay free.**

- GitHub Actions minutes cost nothing on public repositories. On a private one they come out of the account's 2,000 monthly minutes, with macOS minutes counting 10x and Windows 2x.
- The release matrix runs Ubuntu, macOS and Windows on every merge to `main` that brings a new version.
- Before making the repository private, warn the owner and propose cutting the cost first, for example releasing only on demand (`workflow_dispatch`).
