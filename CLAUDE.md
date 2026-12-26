# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

- `docs/specifications.md`: how the product must behave (detection, files, messages, site, contact form), with the decisions and the open points. Read it before a review and before changing any behaviour, and update it in the same change.
- `docs/runbook.md`: what to do when the app, a release, the site or its form breaks, and how to change each secret. Read it during a fault, and update it in the same change as a service, a secret, a workflow or the deploy. After a real fault add the line to its log.

## Where things are

- This file holds only what every task needs. Keep it under 200 lines: a longer one is followed less.
- `.claude/rules/*.md` hold the decisions and traps of one area each. They load by themselves when a file of that area is read.
- Working on an area without reading its files, or changing them with a shell command: read its rule first.
- A new decision goes in the rule of its area, and here only if it holds for the whole repo.

| Rule | Area |
|---|---|
| `engine.md` | Python engine: prompt, entity types, safety nets, DOCX and PDF redaction, how to debug a miss |
| `app.md` | Electron main process, IPC, Ollama and Python sidecars |
| `styles.md` | CSS of the app and of the site |
| `site.md` | Logo, landing page, English copy, contact form, analytics |
| `release.md` | Installers, version number, branches, release notes, cost of the builds |

## Commands

### Development

```bash
npm run dev          # Start Vite dev server + Electron together
```

Local AI engine setup (one-time):
```bash
brew install ollama                 # or download from ollama.com (Windows/Linux)
ollama pull gemma4:e2b              # ~7.2GB, one-time
```
`electron/ollama.js` spawns `ollama serve` automatically on app start, when a window opens again and on "Try again", if no instance is already running (reuses an existing one otherwise). The renderer polls `check-engine` and prompts the user to download the model if it's missing.

Python engine setup (one-time):
```bash
cd engine
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Engine tests (`tests/engine/`, no Ollama needed: the LLM client is faked), from the repo root with the venv active and `pip install -r engine/requirements-dev.txt`:
```bash
python -W "ignore:builtin type:DeprecationWarning" -m pytest tests/engine --cov=engine --cov-branch --cov-fail-under=90
```
The `-W` filter hides only PyMuPDF's SWIG import warnings.

Test the Python engine directly (no Electron needed — requires `ollama serve` running):
```bash
cd engine && source venv/bin/activate
python -m engine.processor --input ../test_input --output ../test_output
```

### Checks

```bash
npm run typecheck       # tsc --noEmit
npm run test:coverage   # site tests, coverage floor lines 90, branches 85, functions 80
```

The `test` job of `.github/workflows/release.yml` runs both plus the engine tests (floor 90) before any installer is built. `.github/workflows/site.yml` runs `test:coverage` on the pull request; the merge to `main` deploys to Netlify without running it again. Coverage thresholds stay near the measured values, never below 80.

## Branches and release

- Work happens on `develop`, which runs no pipeline. A merge to `main` publishes a new version by itself (pull request only, never a squash). Commit prefixes, release notes and version number: `release.md`.
- The repository must stay public for the builds to stay free. Before making it private, warn the owner (`release.md`).

## Architecture

- `docs/architecture.html`: pieces, flows, data and releases, self-contained and light only. Update it in the same change as any architectural change.
- `DESIGN.md`: tokens and visual rules of the app and the site, with the known gaps against the shared UI rules.

Four layers communicating via IPC and local HTTP:

```
React UI (renderer)  ──IPC──►  Electron main  ──spawn──►  Python sidecar  ──HTTP──►  Ollama sidecar
  src/App.tsx              electron/main.js             engine/processor.py      electron/ollama.js
  src/electron.d.ts        electron/preload.js          engine/anonymizer.py     (spawned by main)
                            electron/ollama.js           engine/llm_client.py
```

## Dependencies no other repo uses

`repo-audit` (`stack-check.mjs`) lists dependencies found in one repo only; the reason for each is here.

- `electron` and `electron-builder`: the desktop app and its installers (accepted exception in the stack standard).
- `react`, `react-dom` and `@vitejs/plugin-react`: the app UI, React since before the standard; it stays until the next desktop app picks one stack.
- `concurrently`, `wait-on` and `cross-env`: `npm run dev` starts Vite, waits for it, then opens Electron on it, on every OS.
