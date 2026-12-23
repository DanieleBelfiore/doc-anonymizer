# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

- `docs/specifications.md`: how the product must behave (detection, files, messages, site, contact form), with the decisions and the open points. Read it before a review and before changing any behaviour, and update it in the same change.
- `docs/runbook.md`: what to do when the app, a release, the site or its form breaks, and how to change each secret. Read it during a fault, and update it in the same change as a service, a secret, a workflow or the deploy. After a real fault add the line to its log.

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

### Styles

- No Tailwind: plain CSS with custom properties.
- App (`src/`):
  - `src/styles/tokens.css`: custom properties only (colours, spacing, radii, type scale, shadows, motion).
  - `src/styles/global.css`: reset, base elements, shared utilities (`.panel`, `.btn-primary`, `.btn-secondary`, `.btn-icon`, `.spin`).
  - Both imported once by `src/main.tsx`, before `App`, so component CSS wins ties.
  - Component styles: a `.css` next to each component, imported by it (`src/App.css`).
- Site (`site/`): `site/styles/tokens.css` plus `site/styles/global.css` (fonts, base, page blocks, reduced motion), linked root-absolute from `site/index.html`.
- App and site keep separate tokens: different palettes and fonts, and Netlify publishes only `site/`, so the app's files are not reachable there.

### Build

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

### Release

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

## Logo and landing page

- Logo source: `public/logo.svg` (dark variant `public/logo-dark.svg` for the README). Change the SVG, then regenerate the files made from it:
  - `public/icon.png`: 1024px, app and installer icon.
  - `site/logo.svg`: a copy for the landing page.
  - `site/email-logo.png`: 192px, transparent, the logo of the contact-form email.
- Icons: Lucide, stroke 2 (`lucide-react` in the app, SVGs copied inline from lucide.dev in `site/`).
- Landing page: plain files in `site/` (HTML, CSS, JS, self-hosted Work Sans in `site/fonts/`), deployed to Netlify from `netlify.toml` by the `deploy` job of `.github/workflows/site.yml`, after the tests passed on the pull request.
- Its copy is Italian at `/`, with an English page at `/en/` (same mechanism as Gittalo):
  - Every translatable element carries its English in `data-en` (inner HTML) or `data-en-<attribute>` (any attribute, e.g. `aria-label`, `alt`, `content`, `href`).
  - `site/en/index.html` and `site/en/404.html` are generated, never edited: `node scripts/site-en.mjs` (the Netlify build command) applies the English and translates the JSON-LD. It is gitignored, so run the script to preview `/en/` locally. JSON-LD text with no copy on the page goes in `LD_EN` in that script; the build fails on a missing one.
  - The IT/EN switch is a plain link between the two URLs, with hreflang in the `<head>` and in `site/sitemap.xml`. Asset paths stay root-absolute (`/styles/global.css`) so they load from `/en/` too. `tests/site-en.test.mjs` checks all of this.
  - `/` follows the browser language through `netlify/edge-functions/language.mjs` (rules in `docs/specifications.md`, section 8). `tests/language.test.mjs` checks it.
  - New copy needs its `data-en` too: `tests/site.test.mjs` fails on visible text without one. The Italian sample documents in the demos carry `lang="it"` and stay Italian.
- SEO/GEO files: `site/robots.txt`, `site/sitemap.xml` (update `lastmod` when the page changes), `site/llms.txt`, the JSON-LD in the `<head>` (its FAQPage mirrors the FAQ) and `site/og-image.jpg` (a 1200x630 screenshot of the hero).
- `site/og-image-en.jpg` is the same screenshot of `/en/`, taken at 1440x756 and scaled to 1200x630 so the English title stays on two lines. The `/en/` meta tags and JSON-LD `image` / `screenshot` point to it through `data-en-content`.
- The CSP in `netlify.toml` has no `'unsafe-inline'`: no inline `style` attributes, and the one inline script is allowed by its hash (recompute it if that line changes).
- The archive photos in `site/assets/` are CC BY-SA 4.0: the credit line in the footer must stay (sources in `site/assets/credits.json`).
- Contact form: a `<dialog>` in `site/index.html` posting to `netlify/functions/contact.mjs` (Resend, env vars in `.env.example`), ported from Gittalo. `@netlify/blobs` is a devDependency on purpose: Netlify bundles it into the function, and electron-builder leaves it out of the installers. Tests: `npm run test:site` (`npm run test:coverage` with the floor).
- Analytics: just-analytics, with the site UUID chosen in advance and set in `site/index.html` (`data-website-id`).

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

**Python engine**:
- `engine/llm_client.py` — `OllamaClient`: stdlib-only HTTP wrapper around Ollama's `/api/generate` (JSON mode, retries) and `/api/tags` (health/model checks)
- `engine/anonymizer.py` — `DocumentAnonymizer`: sends document text to the local LLM with a PII-extraction prompt, resolves returned entity strings back to character offsets (tolerant matching, plus regex safety nets for codice fiscale, date of birth, IBAN and email), redacts
- `engine/processor.py` — `FolderProcessor`: iterates folder, dispatches to `_process_txt` / `_process_docx` / `_process_pdf`

## Key Design Rules

What is personal data, what stays, the safety nets, the Italian-only limit and the offline rule are in `docs/specifications.md` (sections 3, 6, 7 and 11). Here is how the code gets there.

**PII detection is LLM-only** — no spaCy, no Presidio. A single prompt (`engine/anonymizer.py:PROMPT_TEMPLATE`) asks the model for entities as JSON.

**The prompt is few-shot + structured CoT, and both parts are load-bearing.** The model must fill an `"analysis"` field (candidate-by-candidate include/exclude reasoning) before `"entities"`, and the prompt carries three worked examples. Without them, the 2B model reproducibly returned zero entities on short single-sentence documents (verified 3/3, not sampling variance) — the long exclusion list over-suppressed everything when context was minimal. `detect` reads only `entities`; `analysis` is deliberately ignored. Don't "simplify" the prompt by stripping the examples or the analysis field. Also: `PROMPT_TEMPLATE` is a `%`-format string — any literal `%` added to the template (like the `IVA 22%%` example) must be escaped as `%%`, or every call dies with `TypeError: not enough arguments for format string`. Document text substituted in as the argument needs no escaping.

**Adding an entity type** means updating all three of `VALID_TYPES`, `REPLACEMENTS` (both in `engine/anonymizer.py`), and the prompt's entity list + `NON segnalare MAI` exclusions in one place — they're not independently sourced. Then the table in section 6 of the specifications.

**Supporting another language** means localizing the prompt + the date and tax code nets together, then building a test corpus for it (see `scripts/generate_test_corpus.py`). The underlying model is multilingual, but on non-Italian documents only the email net fires and the prompt guidance doesn't apply.

**Regex safety nets** (`engine/anonymizer.py`) are merged in alongside the LLM's own results, before overlap resolution:
- `_FISCAL_CODE_RE`, `_IBAN_RE`, `_EMAIL_RE`: fixed formats, needed because CPU-quantized inference isn't perfectly deterministic run-to-run, even at `temperature=0`.
- `_regex_dates_of_birth` / `_DOB_LABEL_RE` + `_BIRTHPLACE_RE` + `_DATE_RE`: anchored on the label because a date has no distinctive format. Added after a real multi-date lab report: the model got an isolated snippet right, but consistently missed the birth date once surrounded by 3-4 other document dates.

**Two steps, `detect` then `locate`** (`engine/anonymizer.py`):
- `detect(text)` asks the model, one call per part (`CHUNK_CHARS`). It returns strings, not reliable offsets.
- `locate(text, raw)` maps those strings to offsets, adds the safety nets and merges the overlaps. It also returns what it could not redact (not in the text, unknown type): the processor reports them, never drop them in silence.
- Keep them apart: a PDF runs `detect` page by page and `locate` once on the whole document, so a name found on one page is removed from all.
- The model normalizes white space when reproducing text (a column-layout PDF's double spaces become one), so `_entity_pattern` never matches with an exact `str.find`.

**DOCX**: `_process_docx` works on the XML of every part, not on python-docx paragraphs, which leave out links, text boxes and nested tables and repeat merged cells.

**PDF redaction**:
- Boxes come from the characters (`rawdict`), so they follow the offsets. `page.search_for` finds parts of words and is silent when it finds none.
- Always call `page.apply_redactions()` after `add_redact_annot`: this physically removes data from the PDF stream.

**Model storage**: the model is downloaded once (user-triggered, via `pull-engine-model`) and cached under Ollama's local model store.

**Known limitation / debugging approach**: not every apparent miss is LLM non-determinism — some are reproducible bugs. Before assuming "the model just got unlucky," call `OllamaClient.generate_json` directly with the exact input 2-3 times: if the wrong (or missing) result repeats consistently, it's a prompt gap worth fixing (e.g. the LICENSE_PLATE/DATE_OF_BIRTH type-confusion caught this way — a plate near a "nato il" label was reliably mistagged as a date, 3/3 runs, fixed by an explicit prompt disambiguation), not something a retry or a temperature tweak will paper over. Also test any suspected date/offset issue on both the full document (where multiple similar values compete for the same label) and an isolated snippet — a document that fails whole but succeeds isolated points at context-crowding, not a fundamental misunderstanding.

## Dependencies no other repo uses

`repo-audit` (`stack-check.mjs`) lists dependencies found in one repo only; the reason for each is here.

- `electron` and `electron-builder`: the desktop app and its installers (accepted exception in the stack standard).
- `react`, `react-dom` and `@vitejs/plugin-react`: the app UI, React since before the standard; it stays until the next desktop app picks one stack.
- `concurrently`, `wait-on` and `cross-env`: `npm run dev` starts Vite, waits for it, then opens Electron on it, on every OS.
