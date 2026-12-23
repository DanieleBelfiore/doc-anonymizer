import pytest

from engine.anonymizer import DocumentAnonymizer, Entity
from engine.llm_client import OllamaError


class FakeClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload if payload is not None else {"entities": []}
        self.error = error
        self.prompts = []

    def generate_json(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.payload


def make(entities):
    return DocumentAnonymizer(FakeClient({"analysis": "ignored", "entities": entities}))


def test_empty_text_skips_the_llm():
    client = FakeClient()
    assert DocumentAnonymizer(client).analyze_and_filter("   ") == []
    assert client.prompts == []


def test_llm_failure_becomes_runtime_error():
    anonymizer = DocumentAnonymizer(FakeClient(error=OllamaError("down")))
    with pytest.raises(RuntimeError, match="LLM call failed"):
        anonymizer.analyze_and_filter("Mario Rossi")


def test_document_text_with_percent_signs_reaches_the_prompt():
    client = FakeClient()
    DocumentAnonymizer(client).analyze_and_filter("IVA 22% applicata")
    assert "IVA 22% applicata" in client.prompts[0]


@pytest.mark.parametrize("payload", [["not", "a", "dict"], {"analysis": "x"}, {"entities": None}, {"entities": "Mario"}])
def test_answer_without_a_list_of_entities_is_an_error_not_a_clean_document(payload):
    with pytest.raises(RuntimeError, match="no list of entities"):
        DocumentAnonymizer(FakeClient(payload)).analyze_and_filter("testo")


def test_every_occurrence_is_redacted_and_whitespace_is_tolerated():
    text = "BELFIORE   DANIELE firma. Poi BELFIORE DANIELE ancora."
    result = make([{"text": "BELFIORE DANIELE", "type": "person"}]).anonymize(text)
    assert result == "[NAME] firma. Poi [NAME] ancora."


def test_invalid_entities_are_ignored():
    entities = ["junk", {"text": "", "type": "PERSON"}, {"text": "Roma", "type": "CITY"}, {"type": "PERSON"}]
    assert make(entities).analyze_and_filter("Vivo a Roma") == []


def test_fiscal_code_regex_wins_over_a_mislabelled_llm_span():
    text = "CF: rssmra80a01h501z"
    spans = make([{"text": "rssmra80a01h501z", "type": "ADDRESS"}]).analyze_and_filter(text)
    assert spans == [Entity(start=4, end=20, entity_type="FISCAL_ID", score=2.0)]


def test_date_of_birth_is_found_on_either_side_of_its_label():
    text = "12/03/1980 Data di Nascita. Referto del 01/02/2025 per Mario, nato il 4.5.79"
    dates = [text[e.start:e.end] for e in make([]).analyze_and_filter(text) if e.entity_type == "DATE_OF_BIRTH"]
    assert "12/03/1980" in dates and "4.5.79" in dates


def test_overlaps_keep_the_longest_span():
    spans = DocumentAnonymizer._merge_overlaps([
        Entity(0, 5, "PERSON"), Entity(0, 11, "PERSON"), Entity(3, 6, "ORG"), Entity(20, 25, "PHONE"),
    ])
    assert spans == [Entity(0, 11, "PERSON"), Entity(20, 25, "PHONE")]


def test_anonymize_without_entities_returns_text_unchanged():
    assert make([]).anonymize("niente da nascondere") == "niente da nascondere"


def test_unknown_entity_type_gets_a_generic_placeholder():
    assert make([]).anonymize("abc segreto", [Entity(4, 11, "OTHER")]) == "abc [REDACTED]"


def redact(text, *found):
    return make([{"text": t, "type": y} for t, y in found]).anonymize(text)


def test_partly_overlapping_finds_are_removed_whole():
    text = "firma Mario Rossi Costruzioni Milano qui"
    assert redact(text, ("Mario Rossi", "PERSON"), ("Rossi Costruzioni Milano", "ORG")) == "firma [ORG] qui"


def test_codes_match_whatever_their_spacing():
    assert redact("CC: 1234 5678 9012", ("123456789012", "IBAN")) == "CC: [IBAN]"
    assert redact("CC: 123456789012", ("1234 5678 9012", "IBAN")) == "CC: [IBAN]"
    assert redact("Tel. 340-112.2334", ("+39 340 1122334", "PHONE"), ("340 1122334", "PHONE")) == "Tel. [PHONE]"


def test_other_spellings_of_the_same_name_are_removed():
    text = "Mario Rossi, MARIO ROSSI e mario rossi. Perla D\u2019Angelo"
    assert redact(text, ("Mario Rossi", "PERSON"), ("Perla D'Angelo", "PERSON")) == "[NAME], [NAME] e [NAME]. [NAME]"


def test_a_one_word_name_leaves_the_common_word_alone():
    assert redact("Costa firma. COSTA paga, quanto costa?", ("Costa", "PERSON")) == "[NAME] firma. [NAME] paga, quanto costa?"


def test_only_whole_words_unless_the_text_is_glued_together():
    assert redact("Anna e Annamaria", ("Anna", "PERSON")) == "[NAME] e Annamaria"
    assert redact("Nome:AnnaVia Roma", ("Anna", "PERSON")) == "Nome:[NAME]Via Roma"
    assert redact("Firma ____Rossi____", ("Rossi", "PERSON")) == "Firma ____[NAME]____"


@pytest.mark.parametrize("text", [
    "nato a Roma il 12/03/1980", "nata a Reggio nell'Emilia (RE), il 12/03/1980", "Nato/a a: Roma 12/03/1980",
    "nato l'8 marzo 1980", "nata l\u201911/03/1980", "nato il 12-mar-1980", "nato il 12 / 03 / 1980",
    "nato, a Roma, il 12/03/1980", "data di nascita 12 03 1980", "Nati a Roma il 12/03/1980", "Nascita: 12/03/1980", "data di nascita" + "." * 52 + "12/03/1980",
    "12/03/1980" + "." * 52 + "data di nascita",
    "nato il 12 marzo 1980", "nato il 1\u00b0 mar. 1980", "Data di nascita: 1980-03-12", "Data e luogo di nascita: 12/03/1980, Roma",
])
def test_date_of_birth_forms(text):
    result = redact(text)
    assert "[DATE_OF_BIRTH]" in result and "1980" not in result


def test_a_place_of_birth_takes_only_the_first_date_after_it():
    text = "Visita del 01/02/2026. Nato a Roma il 12/03/1980, dimesso il 03/02/2026"
    assert redact(text) == "Visita del 01/02/2026. Nato a Roma il [DATE_OF_BIRTH], dimesso il 03/02/2026"


@pytest.mark.parametrize("text", ["RSSMRA80A01H50MZ", "rssmra80a0mh5lmz", "RSSMRA 80A01 H501Z", "RSS MRA 80A01 H501 Z"])
def test_fiscal_code_with_letters_for_digits(text):
    assert redact(f"CF {text}.") == "CF [FISCAL_ID]."


def test_iban_and_email_need_no_model():
    assert redact("a IT60 X054 2811 1010 0000 0123 456, b it60x0542811101000000123456") == "a [IBAN], b [IBAN]"
    assert redact("Scrivi a mario.r+x@pec.example.it.") == "Scrivi a [EMAIL]."
    assert redact("Codice IT60 e responsabilizzazione") == "Codice IT60 e responsabilizzazione"


def test_finds_not_in_the_text_are_reported():
    anonymizer = make([])
    raw = [{"text": "Mario Rossi", "type": "PERSON"}, {"text": "Rossi Mario", "type": "PERSON"}, {"text": "Roma", "type": "CITY"}]
    entities, missing = anonymizer.locate("Mario Rossi", raw)
    assert len(entities) == 1 and missing == ["Rossi Mario", "Roma"]


class FindsOnlyWhatItReads:
    """Like the real model: it can only return a name that is in its part of the text."""

    def __init__(self, *names):
        self.names, self.sizes = names, []

    def generate_json(self, prompt):
        text = prompt.split("---\n", 1)[1]
        self.sizes.append(len(text))
        return {"entities": [{"text": n, "type": "PERSON"} for n in self.names if n in text]}


def test_a_long_text_is_read_in_overlapping_parts():
    from engine.anonymizer import CHUNK_CHARS
    filler = "parola " * 3000
    for offset in range(-12, 3, 2):  # the name sits across the first cut, in every position
        start = CHUNK_CHARS + offset
        text = f"{filler[:start - 1]} Mario Rossi {filler} Anna Bruni"
        client = FindsOnlyWhatItReads("Mario Rossi", "Anna Bruni")
        result = DocumentAnonymizer(client).anonymize(text)
        assert "Mario Rossi" not in result and "Anna Bruni" not in result
        assert len(client.sizes) > 1 and max(client.sizes) <= CHUNK_CHARS + 100


@pytest.mark.parametrize("text", ["Contratto terminato il 12/05/2026", "Campione esaminato il 12/05/2026", "Pacco consegnato il 12/05/2026"])
def test_words_ending_like_the_label_are_not_a_date_of_birth(text):
    assert redact(text) == text


def test_printed_forms_of_codes_and_codes_glued_to_a_word():
    for iban in ("IT 60 X 05428 11101 000000123456", "IT60-X054-2811-1010-0000-0123-456", "IT60  X054  2811  1010  0000  0123  456"):
        assert redact(f"Su {iban}, grazie") == "Su [IBAN], grazie"
    assert redact("CodiceFiscaleRSSMRA80A01H501Z") == "CodiceFiscale[FISCAL_ID]"


@pytest.mark.parametrize("written", ["Mario Ros-\nsi", "Mario Ros\u00adsi", "Mario\u00a0Ro\u200bssi", "Mario \u200bRossi", "Mario_Rossi"])
def test_names_broken_by_a_line_or_an_invisible_character(written):
    assert redact(f"Mario Rossi firma. {written} paga", ("Mario Rossi", "PERSON")) == "[NAME] firma. [NAME] paga"


def test_glued_name_goes_even_when_it_is_whole_elsewhere():
    assert redact("Rossi e Nome:RossiVia Roma", ("Rossi", "PERSON")) == "[NAME] e Nome:[NAME]Via Roma"


def test_phone_with_and_without_the_prefix():
    text = "Tel. +39 340 1122334, 3401122334, 0039 340-1122334"
    for find in ("+39 340 1122334", "340 1122334"):
        assert redact(text, (find, "PHONE")) == "Tel. [PHONE], [PHONE], [PHONE]"


def test_finds_in_an_unexpected_form_are_reported():
    raw = [{"text": "Mario Rossi", "type": "NAME"}, "Anna Bruni", {"name": "Ugo Neri", "type": "PERSON"}, {"text": 3401122334, "type": "PHONE"}]
    entities, missing = make([]).locate("Mario Rossi, 3401122334", raw)
    assert [e.entity_type for e in entities] == ["PHONE"]
    assert len(missing) == 3 and "Mario Rossi" in missing[0] and "Anna Bruni" in missing[1] and "Ugo Neri" in missing[2]


def test_a_long_run_without_spaces_is_quick():
    import time
    start = time.perf_counter()
    make([]).locate("a" * 200_000, [])
    assert time.perf_counter() - start < 2


def test_a_find_made_only_of_separators_is_reported():
    entities, missing = make([]).locate("Tel. ---", [{"text": "---", "type": "PHONE"}])
    assert entities == [] and missing == ["---"]
