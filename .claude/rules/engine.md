---
paths:
  - "engine/**"
  - "tests/engine/**"
  - "scripts/*_test_corpus.py"
  - "test_input/**"
---

# Python engine and prompt

## Files

**Python engine**:
- `engine/llm_client.py` — `OllamaClient`: stdlib-only HTTP wrapper around Ollama's `/api/generate` (JSON mode, retries) and `/api/tags` (health/model checks)
- `engine/anonymizer.py` — `DocumentAnonymizer`: sends document text to the local LLM with a PII-extraction prompt, resolves returned entity strings back to character offsets (tolerant matching, plus regex safety nets for codice fiscale, date of birth, IBAN and email), redacts
- `engine/processor.py` — `FolderProcessor`: iterates folder, dispatches to `_process_txt` / `_process_docx` / `_process_pdf`

## Key design rules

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
