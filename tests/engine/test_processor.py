import io
import json
import zipfile

import fitz
import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from PIL import Image

from engine import processor
from engine.anonymizer import DocumentAnonymizer
from engine.processor import FolderProcessor


class FakeClient:
    """Returns the same PII strings for every call, like a model that always finds them."""

    def __init__(self, *names):
        self.entities = [{"text": n, "type": "PERSON"} for n in names]

    def generate_json(self, prompt):
        return {"entities": self.entities}


def folder_processor(*names):
    return FolderProcessor(DocumentAnonymizer(FakeClient(*names)))


def events(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_txt_is_redacted(tmp_path):
    src, dst = tmp_path / "in.txt", tmp_path / "out.txt"
    src.write_text("Gentile Mario Rossi,\nsaluti.", encoding="utf-8")
    folder_processor("Mario Rossi")._process_txt(src, dst)
    assert dst.read_text(encoding="utf-8") == "Gentile [NAME],\nsaluti."


def test_docx_redacts_across_runs_paragraphs_and_tables(tmp_path):
    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    doc = Document()
    p = doc.add_paragraph("Il sig. ")
    p.add_run("Mario ").bold = True
    p.add_run("Rossi firma.")
    doc.add_paragraph("   ")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Referente: Anna Bruni"
    doc.save(src)

    folder_processor("Mario Rossi", "Anna Bruni")._process_docx(src, dst)

    out = Document(dst)
    assert out.paragraphs[0].text == "Il sig. [NAME] firma."
    assert out.paragraphs[0].runs[1].bold  # formatting of the first touched run survives
    assert out.tables[0].cell(0, 0).text == "Referente: [NAME]"


def test_docx_without_text_is_copied(tmp_path):
    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    Document().save(src)
    folder_processor()._process_docx(src, dst)
    assert dst.exists()


def test_pdf_text_is_removed(tmp_path):
    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Paziente Mario Rossi, visita di controllo.")
    doc.save(src)

    folder_processor("Mario Rossi")._process_pdf(src, dst)

    with fitz.open(dst) as out:
        text = out[0].get_text()
    assert "Mario Rossi" not in text and "visita di controllo" in text


def test_scanned_pdf_goes_through_ocr(tmp_path, monkeypatch):
    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(src)
    ocr = {"text": ["Mario", "Rossi", ""], "left": [10, 60, 0], "top": [10, 10, 0], "width": [40, 40, 0], "height": [12, 12, 0], "conf": [96, 96, -1]}
    monkeypatch.setattr(processor.pytesseract, "image_to_data", lambda *a, **k: ocr)
    redacted = []
    original = fitz.Page.add_redact_annot
    monkeypatch.setattr(fitz.Page, "add_redact_annot", lambda self, rect, **k: redacted.append(rect) or original(self, rect, **k))

    folder_processor("Mario Rossi")._process_pdf(src, dst)

    assert len(redacted) == 2 and dst.exists()


def test_process_folder_reports_progress_warnings_and_completion(tmp_path, capsys):
    src, dst = tmp_path / "in", tmp_path / "out"
    src.mkdir()
    (src / "a.txt").write_text("Mario Rossi", encoding="utf-8")
    (src / "broken.pdf").write_text("not a pdf")
    (src / "notes.md").write_text("skipped")

    folder_processor("Mario Rossi").process_folder(str(src), str(dst))

    out = events(capsys)
    assert {e["status"] for e in out} == {"started", "progress", "warning", "completed"}
    assert next(e for e in out if e["status"] == "warning")["file"] == "broken.pdf"
    assert out[-1] == {"status": "completed"}
    assert (dst / "a.txt").read_text(encoding="utf-8") == "[NAME]"
    assert not (dst / "notes.md").exists()


def test_process_folder_errors(tmp_path, capsys):
    folder_processor().process_folder(str(tmp_path / "missing"), str(tmp_path / "out"))
    folder_processor().process_folder(str(tmp_path), str(tmp_path / "out"))
    assert [e["message"] for e in events(capsys)] == [
        f"Input folder not found: {tmp_path / 'missing'}",
        "No supported files found",
    ]


# ---- What used to stay readable in the copies ----

NAME = "Mario Rossi"


def docx_xml(path):
    """All the XML of a .docx, tags included: properties, notes and link targets too."""
    with zipfile.ZipFile(path) as z:
        return "\n".join(z.read(n).decode() for n in z.namelist() if n.endswith((".xml", ".rels")))


def run_docx(tmp_path, build, *names):
    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    doc = Document()
    build(doc)
    doc.save(src)
    notes = folder_processor(*(names or (NAME,)))._process_docx(src, dst)
    return Document(dst), docx_xml(dst), notes


def add_link(paragraph, text, target):
    rid = paragraph.part.relate_to(target, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    paragraph._p.append(parse_xml(
        f'<w:hyperlink {nsdecls("w", "r")} r:id="{rid}"><w:r><w:t>{text}</w:t></w:r></w:hyperlink>'))


def test_docx_headers_footers_nested_tables_and_properties(tmp_path):
    def build(doc):
        doc.add_paragraph("Testo")
        doc.sections[0].header.paragraphs[0].text = f"Testata {NAME}"
        doc.sections[0].footer.paragraphs[0].text = f"Piede {NAME}"
        doc.add_table(1, 1).cell(0, 0).add_table(1, 1).cell(0, 0).text = f"Annidata {NAME}"
        doc.core_properties.author = doc.core_properties.last_modified_by = doc.core_properties.title = NAME

    out, xml, _ = run_docx(tmp_path, build)
    assert out.sections[0].header.paragraphs[0].text == "Testata [NAME]"
    assert out.sections[0].footer.paragraphs[0].text == "Piede [NAME]"
    assert out.tables[0].cell(0, 0).tables[0].cell(0, 0).text == "Annidata [NAME]"
    assert "Rossi" not in xml


def test_docx_link_text_target_and_what_follows(tmp_path):
    def build(doc):
        p = doc.add_paragraph("Scrivi a ")
        add_link(p, "mario@example.it", "mailto:mario@example.it")
        p.add_run(f" per {NAME} grazie")

    out, xml, _ = run_docx(tmp_path, build)
    assert out.paragraphs[0].text == "Scrivi a [EMAIL] per [NAME] grazie"
    assert "mario@example.it" not in xml


def test_docx_merged_cells_keep_the_text_around(tmp_path):
    def build(doc):
        table = doc.add_table(1, 3)
        table.cell(0, 0).merge(table.cell(0, 2)).text = f"Cliente {NAME} residente in centro"

    out, _, _ = run_docx(tmp_path, build)
    assert out.tables[0].cell(0, 0).text == "Cliente [NAME] residente in centro"


def test_docx_text_boxes_comments_deletions_and_field_links(tmp_path):
    def build(doc):
        p = doc.add_paragraph("Testo ")
        p._p.append(parse_xml(
            f'<w:r {nsdecls("w")} xmlns:v="urn:schemas-microsoft-com:vml"><w:pict><v:textbox><w:txbxContent>'
            f"<w:p><w:r><w:t>Casella {NAME}</w:t></w:r></w:p></w:txbxContent></v:textbox></w:pict></w:r>"))
        p._p.append(parse_xml(
            f'<w:del {nsdecls("w")} w:id="1" w:author="{NAME}"><w:r><w:delText>{NAME}</w:delText></w:r></w:del>'))
        p._p.append(parse_xml(f'<w:r {nsdecls("w")}><w:instrText>HYPERLINK "mailto:mario@example.it"</w:instrText></w:r>'))
        doc.add_comment(p.runs[0], text=f"Nota su {NAME}", author=NAME, initials="MR")

    out, xml, _ = run_docx(tmp_path, build)
    assert out.paragraphs[0].text == "Testo "
    assert "Casella [NAME]" in xml and "Nota su [NAME]" in xml
    assert "Rossi" not in xml and "mario@example.it" not in xml


def test_docx_footnotes(tmp_path):
    from docx.opc.constants import CONTENT_TYPE
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part

    def build(doc):
        doc.add_paragraph("Testo")
        blob = f'<w:footnotes {nsdecls("w")}><w:footnote w:id="2"><w:p><w:r><w:t>Nota {NAME}</w:t></w:r></w:p></w:footnote></w:footnotes>'
        part = Part(PackURI("/word/footnotes.xml"), CONTENT_TYPE.WML_FOOTNOTES, blob.encode(), doc.part.package)
        doc.part.relate_to(part, RELATIONSHIP_TYPE.FOOTNOTES)

    _, xml, _ = run_docx(tmp_path, build)
    assert "Nota [NAME]" in xml and "Rossi" not in xml


def test_docx_pictures_are_reported(tmp_path):
    png = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(png, "PNG")

    def build(doc):
        doc.add_paragraph(NAME)
        doc.add_picture(png)

    _, _, notes = run_docx(tmp_path, build)
    assert any("Pictures" in n for n in notes)


def run_pdf(tmp_path, build, *names):
    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    doc = fitz.open()
    build(doc)
    doc.save(src)
    notes = folder_processor(*(names or (NAME,)))._process_pdf(src, dst)
    return fitz.open(dst), notes


def everything(doc):
    """Text, properties, bookmarks, links and notes of a PDF, plus its raw objects."""
    objects = [doc.xref_object(x) for x in range(1, doc.xref_length())]
    return "\n".join([p.get_text() for p in doc] + objects + [str(doc.metadata), str(doc.get_toc())])


def test_pdf_properties_notes_fields_bookmarks_and_links(tmp_path):
    def build(doc):
        page = doc.new_page()
        page.insert_text((50, 50), f"Paziente {NAME} in visita")
        page.add_text_annot((200, 200), f"nota {NAME}")
        page.add_freetext_annot(fitz.Rect(50, 400, 300, 430), f"Riquadro {NAME} qui")
        field = fitz.Widget()
        field.field_name, field.field_type, field.field_value = "n", fitz.PDF_WIDGET_TYPE_TEXT, f"Campo {NAME}"
        field.rect = fitz.Rect(50, 300, 250, 320)
        page.add_widget(field)
        page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 500, 90, 520), "uri": "mailto:mario@example.it"})
        page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 600, 90, 620), "uri": "https://example.org/info"})
        doc.set_toc([[1, f"Referto {NAME}", 1]])
        doc.set_metadata({"author": NAME, "title": f"Referto {NAME}"})
        doc.embfile_add("a.txt", NAME.encode(), filename=f"{NAME}.txt")

    out, _ = run_pdf(tmp_path, build)
    found = everything(out)
    assert "Rossi" not in found and "mario@example.it" not in found
    assert "in visita" in found and "Campo" in found and "Referto [NAME]" in found
    assert out.embfile_count() == 0
    assert [link["uri"] for link in out[0].get_links()] == ["https://example.org/info"]


def test_pdf_name_found_on_one_page_is_removed_from_the_others(tmp_path):
    class FirstPageOnly:
        calls = 0

        def generate_json(self, prompt):
            self.calls += 1
            return {"entities": [{"text": NAME, "type": "PERSON"}] if self.calls == 1 else []}

    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    doc = fitz.open()
    doc.new_page().insert_text((50, 50), f"Paziente {NAME}, prima pagina")
    doc.new_page().insert_text((50, 50), "Firma MARIO ROSSI, seconda pagina")
    doc.save(src)
    FolderProcessor(DocumentAnonymizer(FirstPageOnly()))._process_pdf(src, dst)
    text = "".join(p.get_text() for p in fitz.open(dst))
    assert "rossi" not in text.lower() and "seconda pagina" in text


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_pdf_removes_only_the_words_found(tmp_path, rotation):
    def build(doc):
        page = doc.new_page()
        page.insert_text((50, 50), "Paziente Anna Bruni e Annamaria Neri")
        page.insert_text((50, 80), "Nome:")
        page.insert_text((50, 100), "MARTINELLI")
        page.insert_text((50, 120), "ALESSANDRO")
        page.insert_text((50, 140), "Reparto Ortopedia")
        page.set_rotation(rotation)

    out, _ = run_pdf(tmp_path, build, "Anna", "MARTINELLI ALESSANDRO")
    words = out[0].get_text().split()
    assert "Anna" not in words and "MARTINELLI" not in words and "ALESSANDRO" not in words
    assert {"Paziente", "Bruni", "Annamaria", "Neri", "Nome:", "Reparto", "Ortopedia"} <= set(words)


def fake_ocr(monkeypatch, words):
    data = {"text": words, "left": [20 + 100 * i for i in range(len(words))], "top": [200] * len(words),
            "width": [80] * len(words), "height": [20] * len(words), "conf": [95] * len(words)}
    calls, boxes = [], []
    monkeypatch.setattr(processor.pytesseract, "image_to_data", lambda *a, **k: calls.append(1) or data)
    original = fitz.Page.add_redact_annot
    monkeypatch.setattr(fitz.Page, "add_redact_annot", lambda self, rect, **k: boxes.append(fitz.Rect(rect)) or original(self, rect, **k))
    return calls, boxes


def scan_page(doc, rect=None):
    page = doc.new_page()
    png = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(png, "PNG")
    page.insert_image(rect or page.rect, stream=png.getvalue())
    return page


def test_scan_with_a_stamp_goes_through_ocr_by_word_position(tmp_path, monkeypatch):
    calls, boxes = fake_ocr(monkeypatch, ["dei", "deidratato", "Mario", "dei", "Rossi"])
    _, notes = run_pdf(tmp_path, lambda doc: scan_page(doc).insert_text((50, 50), "Protocollo 2026/1234"), "Mario dei Rossi")
    assert notes == ["Pages read from an image, where letters can be misread: 1"]
    assert len(calls) == 1
    assert [round(b.x0) for b in boxes] == [110, 160, 210]  # half of the pixel positions: the page is read at 2x


def test_a_logo_does_not_start_the_ocr(tmp_path, monkeypatch):
    calls, _ = fake_ocr(monkeypatch, [])
    run_pdf(tmp_path, lambda doc: scan_page(doc, fitz.Rect(20, 20, 100, 80)).insert_text((50, 200), f"Paziente {NAME}"))
    assert calls == []


def test_a_find_that_is_not_in_the_file_is_a_note_not_a_skip(tmp_path, capsys):
    src, dst = tmp_path / "in", tmp_path / "out"
    src.mkdir()
    (src / "a.txt").write_text("Mario Rossi", encoding="utf-8")
    folder_processor("Mario Rossi", "Rossi Mario").process_folder(str(src), str(dst))
    out = events(capsys)
    assert out[2] == {"status": "warning", "file": "a.txt", "written": True,
                      "error": 'Found by the AI model but not removed: "Rossi Mario"'}
    assert (dst / "a.txt").read_text(encoding="utf-8") == "[NAME]"


def test_a_page_scanned_in_strips_goes_through_ocr(tmp_path, monkeypatch):
    calls, _ = fake_ocr(monkeypatch, [])

    def build(doc):
        page = scan_page(doc, fitz.Rect(0, 0, 40, 40))
        for y in (40, 80, 120):
            page.insert_image(fitz.Rect(0, y, 595, y + 40), keep_proportion=False, stream=page.parent.extract_image(page.get_images()[0][0])["image"])
        page.insert_text((50, 700), "Protocollo 2026/1234")

    run_pdf(tmp_path, build)
    assert len(calls) == 1


def test_docx_alternative_texts_custom_data_and_changes_history(tmp_path):
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    png = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(png, "PNG")

    def build(doc):
        doc.add_paragraph(NAME)
        doc.add_picture(png)._inline.docPr.set("descr", f"Foto di {NAME}")
        for name, blob in {
            "/customXml/item9.xml": f"<root><autore>{NAME}</autore></root>",
            "/word/people.xml": f'<w15:people xmlns:w15="urn:x"><w15:person w15:author="{NAME}"/></w15:people>',
        }.items():
            doc.part.relate_to(Part(PackURI(name), "application/xml", blob.encode(), doc.part.package), f"urn:{name}")

    _, xml, _ = run_docx(tmp_path, build)
    assert "Foto di [NAME]" in xml and "Rossi" not in xml


def test_pdf_text_outside_the_cropped_area_is_removed_too(tmp_path):
    def build(doc):
        page = doc.new_page()
        page.insert_text((50, 100), "Testo visibile")
        page.insert_text((50, 700), f"Tagliato {NAME}")
        page.insert_text((50, 900), f"Fuori {NAME}")
        page.set_cropbox(fitz.Rect(0, 0, 595, 400))

    out, _ = run_pdf(tmp_path, build)
    text = out[0].get_text(flags=0, clip=fitz.INFINITE_RECT())
    assert "Rossi" not in text and "Testo visibile" in text and "Tagliato" in text
    assert out[0].cropbox == fitz.Rect(0, 0, 595, 400)


def test_docx_links_in_fields_and_addresses_with_the_name(tmp_path):
    def build(doc):
        p = doc.add_paragraph("Testo ")
        p._p.append(parse_xml(f"""<w:fldSimple {nsdecls("w")} w:instr='HYPERLINK "mailto:mario@example.it"'/>"""))
        for piece in (' HYPERLINK "mailto:mar', 'io@example.it" '):
            p._p.append(parse_xml(f"<w:r {nsdecls('w')}><w:instrText>{piece}</w:instrText></w:r>"))
        add_link(p, "profilo", "https://example.com/in/mario-rossi")
        add_link(p, "sito", "https://example.org/info")

    _, xml, _ = run_docx(tmp_path, build)
    assert "io@example.it" not in xml and "mario-rossi" not in xml and "https://example.org/info" in xml


def test_docx_controls_equations_and_other_properties(tmp_path):
    def build(doc):
        p = doc.add_paragraph("Testo ")
        p._p.append(parse_xml(
            f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="{NAME}"/><w:dropDownList><w:listItem w:displayText="{NAME}" w:value="Mario_Rossi"/>'
            f"</w:dropDownList></w:sdtPr><w:sdtContent><w:r><w:t>scelta</w:t></w:r></w:sdtContent></w:sdt>"))
        p._p.append(parse_xml(
            f'<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>{NAME}</m:t></m:r></m:oMath>'))
        p._p.append(parse_xml(f'<w:bookmarkStart {nsdecls("w")} w:id="7" w:name="Mario_Rossi"/>'))
        doc.core_properties.identifier = doc.core_properties.content_status = doc.core_properties.version = NAME

    _, xml, _ = run_docx(tmp_path, build)
    assert "Rossi" not in xml and "scelta" in xml


def test_docx_preview_picture_is_dropped(tmp_path):
    def build(doc):
        doc.add_paragraph(NAME)

    run_docx(tmp_path, build)
    with zipfile.ZipFile(tmp_path / "in.docx") as z:
        assert "docProps/thumbnail.jpeg" in z.namelist()  # python-docx puts one in every new document
    with zipfile.ZipFile(tmp_path / "out.docx") as z:
        assert not [n for n in z.namelist() if "thumbnail" in n]


def test_pdf_hidden_layer(tmp_path):
    def build(doc):
        page = doc.new_page()
        off = doc.add_ocg(f"Livello {NAME}", on=False)
        page.insert_text((50, 50), "Testo visibile")
        page.insert_text((50, 90), f"Nascosto {NAME} fine", oc=off)

    out, _ = run_pdf(tmp_path, build)
    assert "Nascosto" not in out[0].get_text()  # still off
    out.set_layer(-1, on=list(out.get_ocgs()), off=[])
    text = fitz.open("pdf", out.tobytes())[0].get_text()
    assert "Nascosto" in text and "Rossi" not in text and "Rossi" not in str(out.get_ocgs())


def test_pdf_replacement_texts_file_links_and_page_labels(tmp_path):
    def build(doc):
        page = doc.new_page()
        page.insert_text((50, 50), "Mario Rossi firma")
        xref = page.get_contents()[0]
        doc.update_stream(xref, b"/Span <</ActualText (Mario Rossi firma)>> BDC\n" + doc.xref_stream(xref) + b"\nEMC")
        page.insert_link({"kind": fitz.LINK_LAUNCH, "from": fitz.Rect(50, 500, 90, 520), "file": "Mario Rossi.pdf"})
        doc.set_page_labels([{"startpage": 0, "prefix": f"{NAME}-", "style": "D", "firstpagenum": 1}])
        figure = doc.get_new_xref()
        doc.update_object(figure, f"<</Type/StructElem/S/Figure/Alt({NAME})>>")
        doc.xref_set_key(doc.pdf_catalog(), "StructTreeRoot", f"<</Type/StructTreeRoot/K {figure} 0 R>>")

    out, _ = run_pdf(tmp_path, build)
    streams = b"".join(out.xref_stream(x) or b"" for x in range(1, out.xref_length()) if out.xref_is_stream(x))
    assert "Rossi" not in everything(out) and b"Rossi" not in streams
    assert "Rossi" not in str(out.get_page_labels())


def test_cropped_scan_is_read_and_cleaned_whole(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(processor.pytesseract, "image_to_data",
                        lambda img, **k: seen.append(img.size) or {k: [] for k in ("text", "left", "top", "width", "height", "conf")})
    run_pdf(tmp_path, lambda doc: scan_page(doc).set_cropbox(fitz.Rect(0, 0, 595, 400)))
    assert seen == [(1190, 1684)]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8", "cp1252"])
def test_txt_encodings(tmp_path, encoding):
    src, dst = tmp_path / "a.txt", tmp_path / "b.txt"
    src.write_text(f"Perché {NAME}", encoding=encoding)
    folder_processor(NAME)._process_txt(src, dst)
    assert dst.read_text(encoding="utf-8") == "Perché [NAME]"


def test_txt_in_utf_8_with_a_damaged_byte_keeps_its_accents(tmp_path):
    (tmp_path / "a.txt").write_bytes("Perché è così ".encode() + b"\xe8 " + NAME.encode())
    folder_processor(NAME)._process_txt(tmp_path / "a.txt", tmp_path / "b.txt")
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "Perché è così \ufffd [NAME]"


def test_a_question_mark_character_already_in_the_file_is_not_damage(tmp_path):
    (tmp_path / "a.txt").write_bytes("Perché \ufffd\ufffd ".encode() + b"\xe8 " + NAME.encode())
    folder_processor(NAME)._process_txt(tmp_path / "a.txt", tmp_path / "b.txt")
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "Perché \ufffd\ufffd \ufffd [NAME]"


def test_txt_in_an_unknown_encoding_is_skipped(tmp_path):
    (tmp_path / "a.txt").write_bytes(NAME.encode("utf-16-le"))
    with pytest.raises(ValueError, match="encoding"):
        folder_processor(NAME)._process_txt(tmp_path / "a.txt", tmp_path / "b.txt")
    assert not (tmp_path / "b.txt").exists()


def test_upside_down_scan_is_read_again_turned(tmp_path, monkeypatch):
    def answer(word, conf):
        return {"text": [word], "left": [100], "top": [200], "width": [80], "height": [20], "conf": [conf]}

    answers = [answer("ISSOY", 50), answer("Rossi", 96)]
    boxes = []
    monkeypatch.setattr(processor.pytesseract, "image_to_data", lambda *a, **k: answers.pop(0))
    original = fitz.Page.add_redact_annot
    monkeypatch.setattr(fitz.Page, "add_redact_annot", lambda self, rect, **k: boxes.append(fitz.Rect(rect)) or original(self, rect, **k))
    run_pdf(tmp_path, scan_page, "Rossi")
    assert answers == [] and [round(v) for v in boxes[0]] == [505, 732, 545, 742]  # mirrored on both sides


def test_docx_layout_values_are_never_replaced(tmp_path):
    def build(doc):
        doc.add_paragraph("Interno 240, Times e List")

    class Finds:
        def generate_json(self, prompt):
            return {"entities": [{"text": "240", "type": "PHONE"}, {"text": "Times", "type": "ORG"}, {"text": "List", "type": "PERSON"}]}

    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    doc = Document()
    build(doc)
    doc.save(src)
    FolderProcessor(DocumentAnonymizer(Finds()))._process_docx(src, dst)
    assert Document(dst).paragraphs[0].text == "Interno [PHONE], [ORG] e [NAME]"
    with zipfile.ZipFile(dst) as after:
        for name in ("word/styles.xml", "word/fontTable.xml", "word/theme/theme1.xml"):
            assert not [label for label in (b"[PHONE]", b"[ORG]", b"[NAME]") if label in after.read(name)], name
    assert Document(dst).sections[0].page_width == Document(src).sections[0].page_width


def test_docx_date_control_keeps_no_hidden_date(tmp_path):
    def build(doc):
        doc.add_paragraph("Nato il ")._p.append(parse_xml(
            f'<w:sdt {nsdecls("w")}><w:sdtPr><w:date w:fullDate="1980-03-12T00:00:00Z"/></w:sdtPr>'
            f"<w:sdtContent><w:r><w:t>12/03/1980</w:t></w:r></w:sdtContent></w:sdt>"))

    _, xml, _ = run_docx(tmp_path, build)
    assert "1980" not in xml and "[DATE_OF_BIRTH]" in xml


def test_pdf_link_on_a_removed_text_next_to_another_link(tmp_path):
    def build(doc):
        page = doc.new_page()
        page.insert_text((50, 100), "mario@example.it")
        for y, uri in ((90, "mailto:mario@example.it"), (300, "https://example.org/a"), (400, "https://example.org/b")):
            page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, y, 150, y + 12), "uri": uri})

    out, _ = run_pdf(tmp_path, build)
    assert [link["uri"] for link in out[0].get_links()] == ["https://example.org/a", "https://example.org/b"]


@pytest.mark.parametrize("boxes", [
    {"MediaBox": "[10 20 595 842]"},
    {"MediaBox": "[0 0 595.276 841.89]", "CropBox": "[0 0 595.28 841.9]"},
    {"MediaBox": "[10 20 595 842]", "CropBox": "[10 420 595 842]"},
])
def test_pdf_with_unusual_page_boxes(tmp_path, boxes):
    def build(doc):
        page = doc.new_page()
        page.insert_text((60, 100), f"Paziente {NAME} in visita")
        page.insert_text((60, 700), f"Fondo {NAME} pagina")
        for key, value in boxes.items():
            doc.xref_set_key(page.xref, key, value)

    out, _ = run_pdf(tmp_path, build)
    text = out[0].get_text(flags=0, clip=fitz.INFINITE_RECT())
    assert "Rossi" not in text and all(word in text for word in ("Paziente", "in visita", "Fondo", "pagina"))
    assert out[0].rect == fitz.open(tmp_path / "in.pdf")[0].rect


def test_pdf_private_data_of_other_programs_is_dropped(tmp_path):
    def build(doc):
        page = doc.new_page()
        page.insert_text((50, 50), NAME)
        doc.xref_set_key(page.xref, "PieceInfo", f"<</A<</P({NAME})>>>>")

    out, _ = run_pdf(tmp_path, build)
    assert "Rossi" not in everything(out)


def test_pdf_texts_nested_inside_objects(tmp_path):
    def build(doc):
        page = doc.new_page()
        page.insert_text((50, 50), "Testo")
        catalog = doc.pdf_catalog()
        table = doc.get_new_xref()
        utf16 = fitz.get_pdf_str("Però Mario Rossi (è)")
        doc.update_object(table, f"<</Type/StructElem/S/Table/A<</O/Table/Summary(Dati \\(di\\) {NAME})/X{utf16}/Y(Resta \\(uguale\\))>>>>")
        doc.xref_set_key(catalog, "StructTreeRoot", f"<</Type/StructTreeRoot/K {table} 0 R>>")
        doc.xref_set_key(catalog, "Names", f"<</Dests<</Names[({NAME})[{page.xref} 0 R/Fit]]>>>>")
        doc.xref_set_key(catalog, "OpenAction", "<</S/URI/URI(https://example.com/in/mario-rossi)>>")
        doc.xref_set_key(page.xref, "Annots",
                         "[<</Type/Annot/Subtype/Link/Rect[50 50 90 90]/A<</S/URI/URI(mailto:mario@example.it)>>>>]")

    out, _ = run_pdf(tmp_path, build)
    found = everything(out)
    assert "Rossi" not in found and "mario" not in found and NAME.encode("utf-16-be").hex() not in found.lower()
    assert "Resta \\(uguale\\)" in found and "Dati \\(di\\) [NAME]" in found
    assert out[0].get_text() == "Testo\n"


def test_each_file_is_announced_before_it_is_read(tmp_path, capsys):
    src = tmp_path / "in"
    src.mkdir()
    for name in ("a.txt", "b.pdf", "c.txt", "d.pdf"):
        (src / name).write_text("no", encoding="utf-8")
    folder_processor().process_folder(str(src), str(tmp_path / "out"))
    out = [e for e in events(capsys) if e["status"] != "completed"]
    started, ended = out[::2], out[1::2]
    assert {e["status"] for e in started} == {"started"} and [e["file"] for e in started] == [e["file"] for e in ended]
    assert [e["percentage"] for e in started] == [0, 25, 50, 75]  # skipped files count too


@pytest.mark.parametrize("value", [
    "<feff" + "Mario Niccolò".encode("utf-16-be").hex() + ">",
    "<efbbbf" + "Mario Niccolò".encode().hex() + ">",
])
def test_pdf_string_written_in_hex_as_the_last_value(tmp_path, value):
    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    doc = fitz.open()
    doc.new_page().insert_text((72, 100), "Firma: Mario Niccolò")
    doc.update_object(doc.get_new_xref(), "<</Type/StructElem/S/Figure>>")
    figure = doc.xref_length() - 1
    doc.xref_set_key(doc.pdf_catalog(), "StructTreeRoot", f"{figure} 0 R")
    doc.update_object(figure, f"<</Type/StructElem/Alt{value}>>")
    doc.save(src)

    folder_processor("Mario Niccolò")._process_pdf(src, dst)

    with fitz.open(dst) as out:
        sources = [out.xref_object(x, compressed=True) for x in range(1, out.xref_length())]
    alt = next(o for o in sources if "/Alt" in o)
    assert "[NAME]" in alt and value[1:-1].lower() not in alt.lower()


def test_docx_texts_in_lists_forms_styles_and_mailing_lists(tmp_path):
    def build(doc):
        w = nsdecls("w")
        style = doc.styles.add_style(f"Stile {NAME}", 1)
        doc.add_paragraph("Titolo", style=style)
        doc.part.numbering_part.element.find(".//" + qn("w:lvlText")).set(qn("w:val"), f"{NAME} %1")
        body = doc.element.body
        body.insert(0, parse_xml(
            f'<w:p {w}><w:smartTag w:element="PersonName"><w:smartTagPr><w:attr w:name="ID" w:val="{NAME}"/></w:smartTagPr>'
            f"<w:r><w:t>{NAME}</w:t></w:r></w:smartTag></w:p>"))
        body.insert(0, parse_xml(
            f'<w:p {w}><w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:name w:val="{NAME}"/></w:ffData></w:fldChar></w:r></w:p>'))
        body.insert(0, parse_xml(
            f'<w:sdt {w}><w:sdtPr><w:comboBox w:lastValue="{NAME}"/></w:sdtPr><w:sdtContent><w:p/></w:sdtContent></w:sdt>'))
        doc.settings.element.append(parse_xml(
            f'<w:mailMerge {w}><w:query w:val="SELECT * FROM clienti"/></w:mailMerge>'))

    out, xml, _ = run_docx(tmp_path, build)
    assert "Rossi" not in xml and "mailMerge" not in xml
    assert next(p for p in out.paragraphs if p.text == "Titolo").style.name == "Stile [NAME]"


def test_pdf_font_that_does_not_say_its_letters_is_read_from_the_image(tmp_path, monkeypatch):
    read = []
    monkeypatch.setattr(FolderProcessor, "_ocr_text", staticmethod(lambda page: read.append(page.number) or ("", [])))
    glyphs = fitz.Font("cjk").buffer

    def build(doc, keep):
        page = doc.new_page()
        page.insert_font("F9", fontbuffer=glyphs)
        page.insert_text((72, 200), "Una riga abbastanza lunga", fontname="F9")
        for xref in range(1, doc.xref_length()):
            if not keep and "ToUnicode" in doc.xref_get_keys(xref):
                doc.xref_set_key(xref, "ToUnicode", "null")

    run_pdf(tmp_path, lambda doc: build(doc, True))
    assert read == []
    run_pdf(tmp_path, lambda doc: build(doc, False))
    assert read == [0]


def test_pdf_layer_settings_named_destinations_and_picture_notes(tmp_path):
    exif = Image.Exif()
    exif[315] = NAME
    photo = io.BytesIO()
    Image.new("RGB", (60, 60), "red").save(photo, "JPEG", exif=exif)

    def build(doc):
        page = doc.new_page()
        page.insert_text((72, 100), f"Gentile {NAME}, buongiorno")
        page.insert_image(fitz.Rect(300, 600, 320, 620), stream=photo.getvalue())
        text = page.get_contents()[0]
        doc.update_stream(text, f"/Span <</Alt({NAME})/E({NAME})>> BDC ".encode() + doc.xref_stream(text) + b" EMC")
        layer, catalog = doc.add_ocg("Livello"), doc.pdf_catalog()
        doc.xref_set_key(catalog, "OCProperties",
                         f"<</OCGs[{layer} 0 R]/D<</Name({NAME})/Order[({NAME})[{layer} 0 R]]/ON[{layer} 0 R]>>>>")
        doc.xref_set_key(catalog, "Dests", f"<</{NAME.replace(' ', '#20')} [{page.xref} 0 R /Fit]>>")

    out, _ = run_pdf(tmp_path, build)
    streams = b"".join((out.xref_stream_raw(x) or b"") + (out.xref_stream(x) or b"")
                       for x in range(1, out.xref_length()) if out.xref_is_stream(x))
    assert "Rossi" not in everything(out) and b"Rossi" not in streams
    assert out[0].get_pixmap().pixel(310, 610) == (254, 0, 0)  # the photo is still there


def test_txt_in_utf_32(tmp_path):
    (tmp_path / "a.txt").write_text(f"Perché {NAME}", encoding="utf-32")
    folder_processor(NAME)._process_txt(tmp_path / "a.txt", tmp_path / "b.txt")
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "Perché [NAME]"


def test_link_with_the_name_when_the_model_writes_the_type_in_lower_case(tmp_path):
    raw = [{"text": NAME, "type": "person"}]
    assert folder_processor()._is_personal_link("https://example.it/in/mario-rossi", raw)


def test_same_folder_through_a_link_leaves_the_originals(tmp_path, capsys):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.txt").write_text(NAME)
    (tmp_path / "link").symlink_to(tmp_path / "docs")
    folder_processor(NAME).process_folder(str(tmp_path / "docs"), str(tmp_path / "link"))
    assert events(capsys)[-1]["status"] == "error"
    assert (tmp_path / "docs" / "a.txt").read_text() == NAME


@pytest.mark.parametrize("stop", [OSError("disk full"), SystemExit(1)])
def test_a_save_that_stops_halfway_leaves_no_broken_copy(tmp_path, capsys, monkeypatch, stop):
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    (tmp_path / "in" / "a.txt").write_text(NAME)
    (tmp_path / "out" / "a.txt").write_text("earlier")

    def half(self, src, dst):
        dst.write_text("ha")
        raise stop

    monkeypatch.setattr(FolderProcessor, "_process_txt", half)
    try:
        folder_processor(NAME).process_folder(str(tmp_path / "in"), str(tmp_path / "out"))
        assert "earlier run" in events(capsys)[-2]["error"]
    except SystemExit:
        pass
    assert [(p.name, p.read_text()) for p in (tmp_path / "out").iterdir()] == [("a.txt", "earlier")]
