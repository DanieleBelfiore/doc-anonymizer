---
paths:
  - "electron/**"
  - "src/App.tsx"
  - "src/electron.d.ts"
  - "engine/{processor,llm_client}.py"
  - "tests/{engine-run,ollama}.test.mjs"
---

# App: renderer, main process and sidecars

**Renderer → Main IPC** (bridged in `preload.js`, typed in `src/electron.d.ts`):
- `select-folder` — OS folder picker
- `start-anonymization` — spawns Python, streams `progress-update` / `warning-update` events back via `webContents.send`
- `check-engine` — returns `{running, modelPresent, model}` for the Ollama sidecar
- `pull-engine-model` — triggers model download, streams `engine-pull-progress` events
- `start-engine` — starts the Ollama sidecar again after a failed start ("Try again")
- `cancel-anonymization` — kills the running engine, returns `{cancelled}`
- `open-folder` / `open-external` / `get-app-version`

**Main → Ollama sidecar** (`electron/ollama.js`):
- `ensureRunning()` on app start: probes `http://127.0.0.1:11434/api/tags`; reuses an already-running instance or spawns `ollama serve` (dev: PATH/common install paths; prod: `resources/bin/ollama`)
- Its log goes nowhere (`stdio: 'ignore'`): a pipe nobody reads fills up and stops it
- Stopped on `window-all-closed` / `before-quit`, only if this process spawned it
- Model name configurable via `OLLAMA_MODEL` env var (default `gemma4:e2b`)

**Main → Python** (`electron/main.js`):
- Dev: `engine/venv/bin/python -m engine.processor`
- Prod: compiled `resources/bin/engine-bin`
- Receives `OLLAMA_HOST` / `OLLAMA_MODEL` env vars so the Python process talks to the same sidecar
- Python communicates back exclusively via **newline-delimited JSON on stdout**: `{"status": "started"|"progress"|"completed"|"error"|"warning", ...}` (a warning with `"written": true` is about a copy that exists but needs a look, without it the file was skipped); must call `sys.stdout.flush()` after each line. `electron/engine-run.js` reads them, counts done and skipped files and decides success or error.
