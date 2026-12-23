"""LLM-only document anonymizer.

Replaces the previous Presidio + spaCy pipeline. The model (default
`gemma4:e2b` via Ollama) returns PII entity strings as JSON; we resolve
character offsets locally with whitespace-tolerant matching (the model
normalizes whitespace when reproducing text), plus regex safety nets for
codice fiscale, date of birth, IBAN and email. See CLAUDE.md "Key Design Rules".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, Iterator

from engine.llm_client import OllamaClient, OllamaError


VALID_TYPES = {
    "PERSON", "ADDRESS", "PHONE", "EMAIL", "FISCAL_ID", "ORG",
    "DATE_OF_BIRTH", "IBAN", "ID_DOCUMENT", "LICENSE_PLATE",
}

REPLACEMENTS = {
    "PERSON": "[NAME]",
    "ADDRESS": "[ADDRESS]",
    "PHONE": "[PHONE]",
    "EMAIL": "[EMAIL]",
    "FISCAL_ID": "[FISCAL_ID]",
    "ORG": "[ORG]",
    "DATE_OF_BIRTH": "[DATE_OF_BIRTH]",
    "IBAN": "[IBAN]",
    "ID_DOCUMENT": "[ID_DOCUMENT]",
    "LICENSE_PLATE": "[LICENSE_PLATE]",
}

# The model reads 8192 tokens per call (llm_client.py), prompt and answer included, and Ollama
# drops what does not fit without an error. The prompt takes about 1,500: this leaves room for
# dense text and for the answer. The overlap keeps a find that sits on a cut whole in one part.
CHUNK_CHARS = 6000
CHUNK_OVERLAP = 300

# Codes and numbers, written with or without separators ("IT60 X054 ...", "340-112.2334").
_CODE_TYPES = {"PHONE", "FISCAL_ID", "IBAN", "ID_DOCUMENT", "LICENSE_PLATE"}
_CODE_SEPARATORS = r"[\s.\-/()]"
# What can sit inside a word without being seen: soft hyphens, zero-width characters, a hyphen at the line end.
_BREAK = r"(?:[\u00ad\u200b-\u200d\u2060\ufeff]|-[ \t]*\n\s*)*"

# Deterministic safety net for Italian codice fiscale: the LLM occasionally
# misses it (run-to-run sampling variance even at temperature=0), but the
# format is fixed, so a regex catches it reliably. Digits may be replaced by
# the letters LMNPQRSTUV (omocodia, when two people would get the same code).
# IGNORECASE: rare, but codici fiscali do show up lowercase in sloppy forms.
# The plain form can also be in groups ("RSSMRA 80A01 H501Z") or glued to another word.
_FISCAL_CODE_RE = re.compile(
    r"\b(?=\w*\d)[A-Z]{6}[\dL-NP-V]{2}[A-EHLMPR-T][\dL-NP-V]{2}[A-Z][\dL-NP-V]{3}[A-Z]\b"
    r"|[A-Z]{3}\s?[A-Z]{3}\s?\d{2}[A-EHLMPR-T]\d{2}\s?[A-Z]\d{3}\s?[A-Z]",
    re.IGNORECASE,
)
# Italian (and San Marino) IBAN, also in groups.
_IBAN_RE = re.compile(
    r"(?:IT|SM)(?:[\s\-]{0,3}\d){2}[\s\-]{0,3}[A-Z](?:[\s\-]{0,3}\d){10}(?:[\s\-]{0,3}[A-Z0-9]){12}", re.IGNORECASE
)
# The first check keeps the search linear on long texts without spaces.
_EMAIL_RE = re.compile(r"(?<![\w.+\-'])[\w.+\-']+@[\w\-]+(?:\.[\w\-]+)+")

# Label-anchored safety net for date of birth. On real multi-date documents
# (lab reports with refertazione/richiesta/prelievo/firma dates alongside the
# actual birth date) the LLM reliably confuses which date belongs to which
# label — verified: it gets the isolated snippet right but picks the wrong
# date once surrounded by 3-4 other document dates. A date's own format
# isn't distinctive enough on its own (unlike codice fiscale), so we anchor
# on a nearby label instead: PDF text extraction doesn't always preserve
# visual order, so the label can appear before OR after its date.
_DOB_LABEL_RE = re.compile(
    r"data\s+(?:e\s+luogo\s+)?(?:di\s+)?nascita|\bnascita\s*:|\bnat[oaie](?:/a)?\s+(?:il\b|l['’])|\bn\.\s*il\b",
    re.IGNORECASE,
)
# "nato a Roma il ...": the date follows the place, so only the first one after it is taken.
_BIRTHPLACE_RE = re.compile(r"\bnat[oaie](?:/[oa])?,?\s+(?:a|ad|in)\b", re.IGNORECASE)
_MONTHS = (
    r"(?:gen(?:naio)?|feb(?:braio)?|mar(?:zo)?|apr(?:ile)?|mag(?:gio)?|giu(?:gno)?|lug(?:lio)?|ago(?:sto)?"
    r"|set(?:t(?:embre)?)?|ott(?:obre)?|nov(?:embre)?|dic(?:embre)?)\.?"
)
_DATE_RE = re.compile(
    r"\b(?:\d{1,2}\s?[/\-.]\s?\d{1,2}\s?[/\-.]\s?\d{2,4}|\d{1,2}\s\d{1,2}\s\d{4}|\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}"
    rf"|\d{{1,2}}[°º]?[\s\-/]+{_MONTHS}[\s\-/]+\d{{2,4}})\b",
    re.IGNORECASE,
)
_DATE_MAX = 30  # chars: a date is taken whole even when it starts at the edge of the window
_DOB_SEARCH_WINDOW = 60  # chars on each side of the label
_BIRTHPLACE_WINDOW = 80  # chars after "nato a"

PROMPT_TEMPLATE = """Sei un sistema di rilevamento PII per documenti italiani.
Analizza il testo e restituisci SOLO un oggetto JSON valido, senza commenti.

Identifica solo informazioni personali identificabili reali:
- PERSON: nomi di persone reali (cognome o nome+cognome), incluso il personale sanitario o professionale associato (medico curante, medico consulente, infermiere, referente) anche quando preceduto da un'etichetta di ruolo — l'etichetta di ruolo non va inclusa nella redazione, ma il nome si'. Includi anche nomi scritti TUTTO MAIUSCOLO (es. "Sig. BELFIORE DANIELE" -> "BELFIORE DANIELE"). Riporta il nome ESATTAMENTE nell'ordine in cui appare nel testo, anche se e' nel formato "Cognome Nome" (es. "COLOMBO LAURA" resta "COLOMBO LAURA", non va riordinato in "LAURA COLOMBO"). Non includere titoli (Dr., Avv., Sig.) e non includere nomi che fanno parte di un nome di via.
- ADDRESS: indirizzi fisici completi (via/piazza/corso + nome + numero civico, eventualmente con CAP). Non includere citta' isolate senza contesto postale. Un indirizzo contiene sempre una parola come via/viale/piazza/corso: non confonderlo con un codice fiscale o un altro codice alfanumerico.
- PHONE: numeri di telefono
- EMAIL: indirizzi email
- FISCAL_ID: codici fiscali italiani, sempre nel formato fisso 6 lettere + 2 cifre + 1 lettera + 2 cifre + 1 lettera + 3 cifre + 1 lettera (16 caratteri, es. "RSSMRA80A01H501Z"), oppure partita IVA (11 cifre). Non e' mai un indirizzo.
- ORG: organizzazioni private specifiche (studi legali, aziende). Non includere reparti generici (Cardiologia, Amministrazione).
- DATE_OF_BIRTH: solo la data di nascita, associata a un'etichetta come "Data di Nascita", "Data Nascita", "nato/a il", "n. il". ATTENZIONE: nel testo estratto da PDF l'etichetta puo' comparire PRIMA o DOPO la data (l'ordine del testo estratto non segue sempre l'ordine visivo del documento) — cerca la data vicina a quell'etichetta specifica, in entrambe le direzioni. NON e' la data di refertazione, richiesta, prelievo, check-in, emissione o firma: quelle sono date del documento/pratica, non della persona, e vanno ignorate anche se sembrano vicine al nome.
- IBAN: codici IBAN e numeri di conto corrente bancario.
- ID_DOCUMENT: numero di carta d'identita' o passaporto.
- LICENSE_PLATE: targhe di veicoli italiane (es. formato lettere-numeri-lettere come "FX123GH"). Una targa non e' mai una data, anche se si trova vicino a un'etichetta di data come "nato il".

NON segnalare MAI: titoli professionali, acronimi clinici (HGB, RBC, GLU), la sigla "IVA" come imposta, codici tecnici, valori numerici con unita' di misura, etichette di campo (Nome:, Tel:), numeri di pratica, date diverse dalla data di nascita.

Prima di rispondere, elenca nel campo "analysis" ogni possibile candidato PII trovato nel testo e la tua decisione (includere/escludere e perche'). Poi compila "entities" con i soli candidati inclusi.

Esempi:

Input: "Il paziente Franco Neri e' stato visitato in data 01/03/2025."
Output: {"analysis": "Franco Neri: nome di persona reale -> includo come PERSON. 01/03/2025: data visita, non data di nascita -> escludo.", "entities": [{"text": "Franco Neri", "type": "PERSON"}]}

Input: "Esami: HGB 14.2 g/dL, RBC 5.1. IVA 22%% applicata sui referti."
Output: {"analysis": "HGB, RBC: acronimi clinici -> escludo. IVA: imposta -> escludo. Nessun PII.", "entities": []}

Input: "Anna Bruni ha un appuntamento il 05/06/2026."
Output: {"analysis": "Anna Bruni: nome di persona reale -> includo come PERSON. 05/06/2026: data appuntamento -> escludo.", "entities": [{"text": "Anna Bruni", "type": "PERSON"}]}

Schema output (rispetta esattamente le chiavi):
{"analysis": "elenco candidati e decisioni", "entities": [{"text": "stringa esatta presente nel documento", "type": "PERSON|ADDRESS|PHONE|EMAIL|FISCAL_ID|ORG|DATE_OF_BIRTH|IBAN|ID_DOCUMENT|LICENSE_PLATE"}]}

Se non trovi PII, restituisci {"analysis": "nessun candidato", "entities": []}.

Testo da analizzare:
---
%s
---

Restituisci SOLO il JSON."""


@dataclass(frozen=True)
class Entity:
    """A detected PII span in the source text.

    `score` breaks ties in _merge_overlaps: LLM entities default to 1.0,
    regex safety nets use 2.0 so they win when spans coincide.
    """

    start: int
    end: int
    entity_type: str
    score: float = 1.0


class DocumentAnonymizer:
    """LLM-driven anonymizer.

    The constructor no longer loads any model in-process: the heavy lifting
    happens in the Ollama sidecar. We instantiate a thin HTTP client only.
    """

    def __init__(self, client: OllamaClient | None = None):
        self.client = client or OllamaClient()

    # ---- public API: processor.py calls detect, locate and anonymize ----

    def analyze_and_filter(self, text: str) -> list[Entity]:
        """Detect PII spans in `text` and return them as Entity objects."""
        return self.locate(text, self.detect(text))[0]

    def detect(self, text: str) -> list[dict]:
        """Ask the model for the PII strings in `text`, one call per part."""
        found: list[dict] = []
        for part in self._parts(text):
            try:
                payload = self.client.generate_json(PROMPT_TEMPLATE % part)
            except OllamaError as e:
                # Surface as a runtime error — caller (processor.py) wraps each
                # file in try/except and reports a per-file warning.
                raise RuntimeError(f"LLM call failed: {e}") from e
            entities = payload.get("entities") if isinstance(payload, dict) else None
            if not isinstance(entities, list):
                # Never read this as "no personal data": the copy would look clean.
                raise RuntimeError("The AI model gave an answer with no list of entities")
            found.extend(entities)
        return found

    def locate(self, text: str, raw_entities: list[dict]) -> tuple[list[Entity], list[str]]:
        """Spans to redact in `text` (the model's strings plus the safety nets),
        and what the model returned that cannot be redacted: not in the text,
        or with a type that is not ours."""
        spans, missing = self._resolve_offsets(text, raw_entities)
        for pattern, entity_type in ((_FISCAL_CODE_RE, "FISCAL_ID"), (_IBAN_RE, "IBAN"), (_EMAIL_RE, "EMAIL")):
            # score=2.0 (LLM entities default to 1.0) so the safety nets win the
            # type when the LLM finds the right span but mislabels it.
            spans.extend(Entity(m.start(), m.end(), entity_type, 2.0) for m in pattern.finditer(text))
        spans.extend(self._regex_dates_of_birth(text))
        return self._merge_overlaps(spans), missing

    def anonymize(self, text: str, entities: Iterable[Entity] | None = None) -> str:
        """Replace detected PII with placeholders. Pass `entities` to skip NLP."""
        ents = list(entities) if entities is not None else self.analyze_and_filter(text)
        if not ents:
            return text
        # Apply right-to-left so earlier offsets stay valid as we mutate.
        result = text
        for ent in sorted(ents, key=lambda e: e.start, reverse=True):
            replacement = REPLACEMENTS.get(ent.entity_type, "[REDACTED]")
            result = result[: ent.start] + replacement + result[ent.end :]
        return result

    # ---- internals ----

    @staticmethod
    def _parts(text: str) -> Iterator[str]:
        """Split `text` at white space into overlapping parts the model can read whole."""
        start = 0
        while len(text) - start > CHUNK_CHARS:
            end = start + CHUNK_CHARS
            cut = max(text.rfind(c, start + CHUNK_CHARS // 2, end) for c in " \n\t")
            if cut < 0:
                cut = end
            if text[start:cut].strip():
                yield text[start:cut]
            back = cut - CHUNK_OVERLAP
            space = re.search(r"\s", text[back:cut])
            start = back + space.end() if space else back
        if text[start:].strip():
            yield text[start:]

    @staticmethod
    def _resolve_offsets(text: str, raw_entities: list[dict]) -> tuple[list[Entity], list[str]]:
        """Map LLM-returned entity strings back to character offsets.

        The model normalizes white space when reproducing text and may emit an
        entity once even if it appears many times, so every occurrence of the
        string counts, whatever its spacing or case (see _entity_pattern).
        Whole words only, unless there is none: PDF extraction can glue words
        together ("Nome:RossiVia"), and leaving those would leak them.
        """
        spans: list[Entity] = []
        missing: list[str] = []
        seen: set[tuple[str, str]] = set()
        for raw in raw_entities:
            # str(): the model may return a phone number as a number.
            entity_text = str(raw.get("text") or "").strip() if isinstance(raw, dict) else ""
            entity_type = str(raw.get("type") or "").strip().upper() if isinstance(raw, dict) else ""
            if (entity_text, entity_type) in seen:
                continue
            if not entity_text or entity_type not in VALID_TYPES:
                # Not removed (it may be a city, which stays), but never dropped in silence.
                if entity_text or (raw and not (isinstance(raw, dict) and "text" in raw)):
                    missing.append(entity_text or str(raw))
                if entity_text:
                    seen.add((entity_text, entity_type))
                continue
            seen.add((entity_text, entity_type))
            pattern = DocumentAnonymizer._entity_pattern(entity_text, entity_type)
            if pattern is None:
                missing.append(entity_text)
                continue
            # A one-word name can also be a common word ("Costa", "costa").
            one_word = entity_type in ("PERSON", "ORG") and entity_text.isalpha() and not entity_text.islower()
            matches = [
                m for m in pattern.finditer(text) if not (one_word and m.group().islower())
            ]
            whole = [
                m for m in matches
                if not DocumentAnonymizer._same_word(text[m.start() - 1 : m.start()], text[m.start()])
                and not DocumentAnonymizer._same_word(text[m.end() - 1], text[m.end() : m.end() + 1])
            ]
            if not matches:
                missing.append(entity_text)
            spans.extend(Entity(m.start(), m.end(), entity_type) for m in whole or matches)
        return spans, missing

    @staticmethod
    def _same_word(left: str, right: str) -> bool:
        """Whether two neighbouring characters belong to one word. "_" is the line of a form,
        and "iaV" or "a1" are two words glued together."""
        return (
            left.isalnum() and right.isalnum()
            and left.isalpha() == right.isalpha()
            and not (left.islower() and right.isupper())
        )

    @staticmethod
    @lru_cache(maxsize=None)  # a tagged PDF holds thousands of short texts, each checked against every find
    def _entity_pattern(entity_text: str, entity_type: str) -> re.Pattern[str] | None:
        """Regex for `entity_text`: any white space where it has some,
        any separator (or none) inside codes and numbers, either apostrophe."""
        if entity_type in _CODE_TYPES:
            prefix = ""
            if entity_type == "PHONE":
                # The Italian prefix can be there in one place and not in another.
                entity_text = re.sub(r"^\s*(?:\+|00)39(?=\D*\d)", "", entity_text)
                prefix = rf"(?:(?:\+|00)39{_CODE_SEPARATORS}*)?"
            chars = re.sub(_CODE_SEPARATORS, "", entity_text)
            if not chars:
                return None
            return re.compile(prefix + f"{_CODE_SEPARATORS}*".join(re.escape(c) for c in chars), re.IGNORECASE)
        words = (_BREAK.join("['’]" if c in "'’" else re.escape(c) for c in word) for word in entity_text.split())
        return re.compile(r"[\s_\u200b-\u200d\u2060\ufeff]+".join(words), re.IGNORECASE)

    @staticmethod
    def _regex_dates_of_birth(text: str) -> list[Entity]:
        """Label-anchored backstop for date of birth — see _DOB_LABEL_RE. score=2.0, see locate."""
        dates = []
        for label in _DOB_LABEL_RE.finditer(text):
            window_start, window_end = label.start() - _DOB_SEARCH_WINDOW, label.end() + _DOB_SEARCH_WINDOW
            near = _DATE_RE.finditer(text, max(0, window_start - _DATE_MAX), window_end + _DATE_MAX)
            dates.extend(m for m in near if m.end() > window_start and m.start() < window_end)
        for label in _BIRTHPLACE_RE.finditer(text):
            first = _DATE_RE.search(text, label.end(), label.end() + _BIRTHPLACE_WINDOW + _DATE_MAX)
            if first and first.start() < label.end() + _BIRTHPLACE_WINDOW:
                dates.append(first)
        return [Entity(m.start(), m.end(), "DATE_OF_BIRTH", 2.0) for m in dates]

    @staticmethod
    def _merge_overlaps(entities: list[Entity]) -> list[Entity]:
        """Join spans that intersect into one, so no piece of either stays readable.
        The label is that of the longest, then of the highest score."""
        out: list[Entity] = []
        longest: tuple[int, float] = (0, 0.0)
        for ent in sorted(entities, key=lambda e: (e.start, -e.end)):
            key = (ent.end - ent.start, ent.score)
            if out and ent.start < out[-1].end:
                last = out[-1]
                label = ent if key > longest else last
                out[-1] = Entity(last.start, max(last.end, ent.end), label.entity_type, label.score)
                longest = max(longest, key)
            else:
                out.append(ent)
                longest = key
        return out
