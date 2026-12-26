import os
import sys
import argparse
import json
import re
import signal
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from lxml import etree
import fitz  # PyMuPDF
import pytesseract
from PIL import Image
import io
from engine.anonymizer import DocumentAnonymizer, Entity, REPLACEMENTS

# When running as a PyInstaller bundle, point pytesseract at the bundled binary
if getattr(sys, 'frozen', False):
    _base = sys._MEIPASS  # type: ignore[attr-defined]
    _tess_bin = 'tesseract.exe' if sys.platform == 'win32' else 'tesseract'
    pytesseract.pytesseract.tesseract_cmd = os.path.join(_base, _tess_bin)
    os.environ['TESSDATA_PREFIX'] = os.path.join(_base, 'tessdata')

# Text of a PDF page, with ligatures ("ffi") split into letters so that names match.
_PDF_TEXT_FLAGS = fitz.TEXT_PRESERVE_WHITESPACE
# A string in the source of a PDF object, "(...)" or "<hex>", with the key before it when it is an address.
_PDF_STRING_RE = re.compile(
    r"(/URI\s*)?(\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)|(?<!<)<[0-9A-Fa-f\s]+>)", re.DOTALL
)
_PDF_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "\n": ""}
# Texts that go with the drawn ones: to copy, to describe, to spell out.
_STREAM_TEXT_RE = re.compile(rb"/(?:ActualText|Alt|E)\s*(?:<[0-9A-Fa-f\s]*>|\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\))", re.DOTALL)
# A name such as /Mario#20Rossi. Only composed ones: a find like "Page" is also a word of the format.
_PDF_NAME_RE = re.compile(r"/([^\s/<>\[\]()%]*[#_][^\s/<>\[\]()%]*)")
# Pictures that cover this share of the page can be a scan or a photographed document.
_OCR_IMAGE_SHARE = 0.1
_OCR_ZOOM = 2
_OCR_MIN_CONFIDENCE = 75  # an upright scan reads at about 95, an upside-down one at about 55

_W = qn("w:t")[1:-2]  # the namespace of Word elements
# Attributes of Word elements that hold text written by a person: form controls, links, bookmarks, tables.
_DOCX_TEXT_ATTRIBUTES = {
    "alias": ("val",), "tag": ("val",), "listItem": ("displayText", "value"), "listEntry": ("val",),
    "default": ("val",), "statusText": ("val",), "helpText": ("val",), "docVar": ("name", "val"),
    "hyperlink": ("tooltip", "anchor", "docLocation"), "bookmarkStart": ("name",),
    "tblCaption": ("val",), "tblDescription": ("val",), "name": ("val",), "aliases": ("val",),
    "lvlText": ("val",), "attr": ("val",), "comboBox": ("lastValue",), "dropDownList": ("lastValue",),
}
# Elements that hold text: runs, and the pieces of an equation.
_DOCX_TEXTS = (qn("w:t"), "{http://schemas.openxmlformats.org/officeDocument/2006/math}t")
# Characters that are elements of their own inside a Word run.
_DOCX_CHARS = {qn("w:tab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n", qn("w:noBreakHyphen"): "-"}


def _slice(entities: list[Entity], start: int, end: int) -> list[Entity]:
    """The part of each entity inside text[start:end], with offsets from `start`.

    An entity can span two pieces (a name on two paragraphs or lines): each
    piece redacts its own share, dropping it would leak.
    """
    return [
        Entity(max(e.start, start) - start, min(e.end, end) - start, e.entity_type, e.score)
        for e in entities
        if max(e.start, start) < min(e.end, end)
    ]


def _join(texts: list[str]) -> tuple[str, list[tuple[int, int]]]:
    """Join texts with "\\n"; also returns where each one starts and ends."""
    spans, pos = [], 0
    for text in texts:
        spans.append((pos, pos + len(text)))
        pos += len(text) + 1
    return "\n".join(texts), spans


def _ocr_confidence(data: dict) -> float:
    """Mean confidence (0-100) of the words read. No words: nothing to read again."""
    scores = [float(c) for word, c in zip(data['text'], data['conf']) if word.strip()]
    return sum(scores) / len(scores) if scores else 100


def _pdf_string(source: str) -> str:
    """The text of a PDF string as written in the file."""
    if source.startswith("<"):
        digits = "".join(source[1:-1].split())
        data = bytes.fromhex(digits + "0" * (len(digits) % 2))
    else:
        text = re.sub(
            r"\\([0-7]{1,3}|.)",
            lambda m: chr(int(m[1], 8) & 255) if m[1][0] in "01234567" else _PDF_ESCAPES.get(m[1], m[1]),
            source[1:-1], flags=re.DOTALL,
        )
        data = text.encode("latin-1", errors="replace")
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", errors="replace")
    if data.startswith(b"\xef\xbb\xbf"):  # PDF 2.0
        return data[3:].decode("utf-8", errors="replace")
    return data.decode("latin-1")


def _without_jpeg_notes(data: bytes) -> bytes:
    """A JPEG without author, description and place of the shot. The picture is not compressed again."""
    out, pos = data[:2], 2
    while data[pos : pos + 1] == b"\xff" and data[pos + 1] != 0xDA:  # up to the picture itself
        end = pos + 2 + int.from_bytes(data[pos + 2 : pos + 4], "big")
        if data[pos + 1] not in (0xE1, 0xED, 0xFE):  # Exif and XMP, IPTC, comment
            out += data[pos:end]
        pos = end
    return out + data[pos:]


def _is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def _letters(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def _decode_8_bit(data: bytes) -> str:
    """UTF-8, or the encoding of old Windows files. A UTF-8 file with a few damaged bytes
    stays UTF-8: read as Windows it would garble every accented name."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
        bad = text.count("\ufffd") - data.count("\ufffd".encode())
        good = sum(c > "\x7f" for c in text) - bad
        return data.decode("cp1252", errors="replace") if bad > good else text


def _missing_notes(missing: list[str]) -> list[str]:
    return [f'Found by the AI model but not removed: "{m}"' for m in missing]


class FolderProcessor:
    def __init__(self, anonymizer: DocumentAnonymizer):
        self.anonymizer = anonymizer
        self.supported_extensions = {".txt", ".docx", ".pdf"}

    def process_folder(self, input_path: str, output_path: str):
        input_dir = Path(input_path)
        output_dir = Path(output_path)

        if not input_dir.exists() or not input_dir.is_dir():
            print(json.dumps({"status": "error", "message": f"Input folder not found: {input_path}"}))
            sys.stdout.flush()
            return

        output_dir.mkdir(parents=True, exist_ok=True)
        if input_dir.samefile(output_dir):  # also through a link: the copies would replace the originals
            print(json.dumps({"status": "error", "message": "Source and destination folders must be different"}))
            sys.stdout.flush()
            return
        # Written here, then renamed: a cancel or a full disk never leaves half a copy.
        part_path = output_dir / ".doc-anonymizer.part"

        files = [f for f in input_dir.iterdir() if f.suffix.lower() in self.supported_extensions]
        total_files = len(files)
        
        if total_files == 0:
            print(json.dumps({"status": "error", "message": "No supported files found"}))
            return

        for i, file_path in enumerate(files):
            print(json.dumps({
                "status": "started", "current": i + 1, "total": total_files,
                "percentage": int(i / total_files * 100), "file": str(file_path.name)
            }))
            sys.stdout.flush()
            target_path = output_dir / file_path.name
            try:
                notes: list[str] = []
                if file_path.suffix.lower() == ".txt":
                    notes = self._process_txt(file_path, part_path)
                elif file_path.suffix.lower() == ".docx":
                    notes = self._process_docx(file_path, part_path)
                elif file_path.suffix.lower() == ".pdf":
                    notes = self._process_pdf(file_path, part_path)
                part_path.replace(target_path)
                
                progress = int(((i + 1) / total_files) * 100)
                print(json.dumps({
                    "status": "progress", "current": i + 1, "total": total_files, 
                    "percentage": progress, "file": str(file_path.name)
                }))
                sys.stdout.flush()
                # The copy exists, but something in it is for a person to check.
                for note in notes:
                    print(json.dumps({"status": "warning", "file": str(file_path.name), "written": True, "error": note}))
                    sys.stdout.flush()
            except Exception as e:
                error = str(e)
                if target_path.exists():
                    error = error.rstrip(".") + ". The copy already in the destination is from an earlier run"
                print(json.dumps({"status": "warning", "file": str(file_path.name), "error": error}))
                sys.stdout.flush()
            finally:
                part_path.unlink(missing_ok=True)

        print(json.dumps({"status": "completed"}))

    def _cleaner(self, raw: list[dict]):
        """A function that redacts a short text with what was already found. It remembers
        its answers: the attributes of a document repeat the same few values."""
        # A tagged PDF holds thousands of texts: search only the finds whose last letters are there.
        ends = [(_letters(str(r.get("text") or ""))[-4:], r) for r in raw if isinstance(r, dict)]

        @lru_cache(maxsize=None)
        def clean(text: str) -> str:
            letters = _letters(text)
            near = [r for end, r in ends if end in letters]
            return self.anonymizer.anonymize(text, self.anonymizer.locate(text, near)[0])

        return clean

    def _is_personal_link(self, target: str, raw: list[dict]) -> bool:
        """Whether an address holds a find, also written as in "/in/mario-rossi"."""
        target = unquote(target)
        if self.anonymizer.locate(target, raw)[0]:
            return True
        finds = {_letters(str(r.get("text") or "")) for r in raw if isinstance(r, dict) and str(r.get("type")).strip().upper() in REPLACEMENTS}
        return any(len(f) >= 6 and f in _letters(target) for f in finds)

    # Each _process_* writes the copy and returns the notes for the user.

    def _process_txt(self, input_file: Path, output_file: Path) -> list[str]:
        data = input_file.read_bytes()
        wide = None
        if data.startswith((b"\xff\xfe\0\0", b"\0\0\xfe\xff")):  # first: it also starts like UTF-16
            wide = "utf-32"
        elif data.startswith((b"\xff\xfe", b"\xfe\xff")):
            wide = "utf-16"
        if not wide and b"\0" in data:
            # UTF-16 without its mark: read as UTF-8 it hides every name from the search.
            raise ValueError("Text encoding not supported: save the file as UTF-8")
        content = (data.decode(wide, errors="replace") if wide else _decode_8_bit(data)).replace("\r\n", "\n")
        entities, missing = self.anonymizer.locate(content, self.anonymizer.detect(content))
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(self.anonymizer.anonymize(content, entities))
        return _missing_notes(missing)

    # ---- DOCX ----

    def _process_docx(self, input_file: Path, output_file: Path) -> list[str]:
        """Analyze the whole document as one text, then remap entities back to
        individual paragraphs by absolute offset.

        Calling the model per-paragraph fed it isolated, often very short
        strings — a doc with headers or single-line table cells hits a real
        failure mode where the model reliably returns zero entities on minimal
        input (verified, not sampling variance). See "Known
        limitation" in .claude/rules/engine.md.

        It works on the XML of every part (body, headers, footers, notes,
        comments), not on python-docx paragraphs: those leave out links, text
        boxes and nested tables, and list a merged cell once per column.
        """
        doc = Document(input_file)
        parts = list(doc.part.package.iter_parts())
        roots = []
        for part in parts:
            if not str(part.partname).startswith("/word/") or not str(part.partname).endswith(".xml"):
                continue
            # Parts python-docx does not know (footnotes, ...) hold bytes: parse them, write them back.
            root = part.element if hasattr(part, "element") else parse_xml(part.blob)
            self._drop_docx_history(root, str(part.partname))
            roots.append((part, root))

        paragraphs = []
        for _, root in roots:
            for p in root.iter(qn("w:p")):
                pieces = self._docx_pieces(p)
                if "".join(text for _, text in pieces).strip():
                    paragraphs.append(pieces)

        full_text, spans = _join(["".join(text for _, text in pieces) for pieces in paragraphs])
        raw = self.anonymizer.detect(full_text)
        entities, missing = self.anonymizer.locate(full_text, raw)
        for pieces, (start, end) in zip(paragraphs, spans):
            self._redact_docx_pieces(pieces, _slice(entities, start, end))

        clean = self._cleaner(raw)
        self._rename_docx_styles([root for _, root in roots], raw)
        for part, root in roots:
            self._clean_docx_fields(root, raw)
            for el in root.iter(etree.Element):
                # What the paragraphs do not show. Only what is text: a find like "240" is also a page measure.
                namespace, _, tag = el.tag[1:].partition("}")
                if namespace == _W:
                    names = [qn(f"w:{name}") for name in _DOCX_TEXT_ATTRIBUTES.get(tag, ())]
                    if tag in ("name", "aliases") and (
                        el.getparent().tag == qn("w:style") and not el.getparent().get(qn("w:customStyle"))
                    ):
                        names = []  # "List" is a style of Word
                    if tag == "date":  # the day chosen in a date control, written a second time
                        el.attrib.pop(qn("w:fullDate"), None)
                else:
                    names = ("name", "descr", "title", "alt", "string")
                    # Texts of diagrams, and of charts when they are not numbers.
                    if el.text and el.tag not in _DOCX_TEXTS and (tag == "t" or (tag == "v" and not _is_number(el.text))):
                        el.text = clean(el.text)
                for name in names:
                    if el.get(name):
                        el.set(name, clean(el.get(name)))
            if not hasattr(part, "element"):
                part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        for part in [doc.part.package, *parts]:
            for rid, rel in list(part.rels.items()):
                if rel.is_external and self._is_personal_link(rel.target_ref, raw):
                    rel._target = "about:blank"
                elif rel.reltype.endswith(("/thumbnail", "/mailMergeSource", "/mailMergeHeaderSource", "/recipientData")):
                    # A picture of the first page, the list of the recipients.
                    del part.rels[rid]
        self._clear_docx_properties(doc, parts)

        doc.save(output_file)
        notes = _missing_notes(missing)
        names = [str(part.partname) for part in parts]
        if any(
            n.startswith(("/word/charts/", "/word/diagrams/"))
            or not (n.endswith(".xml") or n.startswith(("/word/fonts/", "/docProps/")))
            for n in names
        ):
            notes.append("Pictures, charts and embedded files are not checked: look at them before sharing")
        return notes

    def _clean_docx_fields(self, root, raw: list[dict]) -> None:
        """Field codes, which can hold a link. Word can split one over several elements."""

        def cleaned(code: str) -> str:
            if self._is_personal_link(code, raw):
                if "HYPERLINK" in code.upper():
                    return ' HYPERLINK "about:blank" '
                return self.anonymizer.anonymize(code, self.anonymizer.locate(code, raw)[0])
            return code

        codes: list[list] = [[]]
        for el in root.iter(qn("w:instrText"), qn("w:fldChar"), qn("w:fldSimple")):
            if el.tag == qn("w:instrText"):
                codes[-1].append(el)
            elif el.tag == qn("w:fldChar"):
                codes.append([])
            elif el.get(qn("w:instr")):
                el.set(qn("w:instr"), cleaned(el.get(qn("w:instr"))))
        for elements in codes:
            code = "".join(el.text or "" for el in elements)
            if cleaned(code) != code:
                for el in elements:
                    el.text = ""
                elements[0].text = cleaned(code)

    @staticmethod
    def _drop_docx_history(root, partname: str) -> None:
        """Remove deleted text, the names of who wrote changes and comments, the link to a mailing list."""
        for el in list(root.iter(qn("w:mailMerge"))):
            el.getparent().remove(el)
        for el in list(root.iter(qn("w:del"), qn("w:moveFrom"))):
            if el.find(f".//{qn('w:r')}") is not None:
                el.getparent().remove(el)
        for el in root.iter():
            for name in (qn("w:author"), qn("w:initials")):
                if el.get(name):
                    el.set(name, "Author" if name == qn("w:author") else "A")
        if partname.endswith("/people.xml"):
            for child in list(root):
                root.remove(child)

    def _rename_docx_styles(self, roots: list, raw: list[dict]) -> None:
        """Word makes the id of a style from its name, without spaces: "StyleMarioRossi"."""
        renamed: dict[str, str] = {}
        for root in roots:
            for style in root.iter(qn("w:style")):
                old = style.get(qn("w:styleId"), "")
                if style.get(qn("w:customStyle")) and self._is_personal_link(old, raw):
                    renamed[old] = f"Style{len(renamed) + 1}x"
                    style.set(qn("w:styleId"), renamed[old])
        if not renamed:
            return
        tags = ("pStyle", "rStyle", "tblStyle", "basedOn", "next", "link", "styleLink", "numStyleLink")
        for root in roots:
            for el in root.iter(*(qn(f"w:{tag}") for tag in tags)):
                if el.get(qn("w:val")) in renamed:
                    el.set(qn("w:val"), renamed[el.get(qn("w:val"))])

    @staticmethod
    def _docx_pieces(p) -> list[tuple]:
        """(element, text) of what paragraph `p` shows, in order. Paragraphs inside
        it (text boxes) are left out: they are walked on their own."""
        pieces = []

        def walk(el):
            for child in el:
                if child.tag in _DOCX_TEXTS:
                    pieces.append((child, child.text or ""))
                elif child.tag in _DOCX_CHARS and el.tag == qn("w:r"):
                    pieces.append((child, _DOCX_CHARS[child.tag]))
                elif child.tag != qn("w:p"):
                    walk(child)

        walk(p)
        return pieces

    @staticmethod
    def _redact_docx_pieces(pieces: list[tuple], entities: list[Entity]) -> None:
        """Put each label in the first text it touches, which keeps its formatting."""
        spans, pos = [], 0
        for _, text in pieces:
            spans.append((pos, pos + len(text)))
            pos += len(text)
        # Right-to-left so earlier positions stay valid
        for entity in sorted(entities, key=lambda e: e.start, reverse=True):
            label = REPLACEMENTS.get(entity.entity_type, "[REDACTED]")
            for (el, _), (start, end) in zip(pieces, spans):
                if el.tag not in _DOCX_TEXTS or end <= entity.start or start >= entity.end:
                    continue
                text = el.text or ""
                el.text = text[: max(entity.start - start, 0)] + label + text[min(entity.end, end) - start :]
                el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                label = ""

    @staticmethod
    def _clear_docx_properties(doc, parts) -> None:
        props = doc.core_properties
        for name in (
            "author", "last_modified_by", "title", "subject", "keywords", "comments", "category",
            "identifier", "content_status", "version",
        ):
            setattr(props, name, "")
        for part in parts:
            # customXml too: Word fills the linked fields of the document again from there.
            name = str(part.partname)
            if name in ("/docProps/app.xml", "/docProps/custom.xml") or name.startswith("/customXml/item"):
                if name.startswith("/customXml/itemProps"):
                    continue
                root = parse_xml(part.blob)
                for child in list(root):
                    root.remove(child)
                root.text = None
                root.attrib.clear()
                part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    # ---- PDF ----

    def _process_pdf(self, input_file: Path, output_file: Path) -> list[str]:
        """Read every page first, then redact: a name found on one page is
        removed from all of them."""
        doc = fitz.open(input_file)
        try:
            # Form fields and written notes become page content, so they are read and
            # redacted like the rest. Pop-up notes are dropped.
            doc.bake()
            # What is not on screen is still in the file: show the hidden layers and the whole of
            # cropped pages while working, then put them back.
            kind, layers = doc.xref_get_key(doc.pdf_catalog(), "OCProperties")
            if kind != "null":
                doc.xref_set_key(doc.pdf_catalog(), "OCProperties", "null")
                doc = fitz.open("pdf", doc.tobytes())  # the change counts only from the next opening
            crops = []
            for number in range(len(doc)):
                # Written by hand: set_cropbox refuses the boxes some programs write.
                page = doc[number]
                crops.append(doc.xref_get_key(page.xref, "CropBox")[1])
                doc.xref_set_key(page.xref, "CropBox", "[{} {} {} {}]".format(*page.mediabox))
            # One (page number, text, boxes) per source: the text layer, and the OCR when needed.
            sources: list[tuple[int, str, list]] = []
            raw: list[dict] = []
            read_by_ocr: list[str] = []
            for page in doc:
                text, boxes = self._pdf_text(page)
                sources.append((page.number, text, boxes))
                if len(text.strip()) < 10 or self._has_large_image(page) or self._has_unreadable_font(page):
                    text, boxes = self._ocr_text(page)
                    if text:
                        sources.append((page.number, text, boxes))
                        read_by_ocr.append(str(page.number + 1))
            for _, text, _ in sources:
                raw.extend(self.anonymizer.detect(text))

            # Before the redactions, which remove the links they cover.
            for page in doc:
                for link in page.get_links():
                    target = link.get("uri") or link.get("file")
                    if target and self._is_personal_link(target, raw):
                        page.delete_link(link)

            full_text, spans = _join([text for _, text, _ in sources])
            entities, missing = self.anonymizer.locate(full_text, raw)
            for (number, _, boxes), (start, end) in zip(sources, spans):
                page = doc[number]
                for entity in _slice(entities, start, end):
                    for rect in self._entity_rects(boxes[entity.start : entity.end]):
                        page.add_redact_annot(rect, fill=(0, 0, 0))
            for page in doc:
                page.apply_redactions()

            self._clean_pdf_extras(doc, raw)
            for number, crop in enumerate(crops):
                doc.xref_set_key(doc.page_xref(number), "CropBox", crop)
            if kind != "null":
                doc.xref_set_key(doc.pdf_catalog(), "OCProperties", self._clean_pdf_source(layers, raw))
            doc.save(output_file, garbage=4, deflate=True)
        finally:
            doc.close()
        notes = _missing_notes(missing)
        if read_by_ocr:
            # One wrong character hides a code from the model and from the safety nets.
            notes.append(f"Pages read from an image, where letters can be misread: {', '.join(read_by_ocr)}")
        return notes

    def _clean_pdf_extras(self, doc, raw: list[dict]) -> None:
        """Bookmarks, replacement texts, properties and attachments."""
        clean = self._cleaner(raw)
        for i, (_, title, _) in enumerate(doc.get_toc()):
            if clean(title) != title:
                doc.set_toc_item(i, title=clean(title))
        labels = doc.get_page_labels()
        if labels:
            doc.set_page_labels([{**label, "prefix": clean(label.get("prefix", ""))} for label in labels])

        contents = {xref for page in doc for xref in page.get_contents()}
        for xref in range(1, doc.xref_length()):
            if "PieceInfo" in doc.xref_get_keys(xref):  # private data of the program that made the file
                doc.xref_set_key(xref, "PieceInfo", "null")
            source = doc.xref_object(xref, compressed=True)
            cleaned = self._clean_pdf_source(source, raw, clean)
            if cleaned != source:
                doc.update_object(xref, cleaned)
            if doc.xref_is_stream(xref):
                is_content = doc.xref_get_key(xref, "Subtype")[1] == "/Form" or xref in contents
                stream = doc.xref_stream(xref) if is_content else b""
                if _STREAM_TEXT_RE.search(stream):  # they outlive the redaction
                    doc.update_stream(xref, _STREAM_TEXT_RE.sub(b"", stream))
                elif doc.xref_get_key(xref, "Filter")[1] == "/DCTDecode":
                    picture = doc.xref_stream_raw(xref)
                    if _without_jpeg_notes(picture) != picture:
                        doc.update_stream(xref, _without_jpeg_notes(picture), compress=False)
                        doc.xref_set_key(xref, "Filter", "/DCTDecode")
        doc.scrub(clean_pages=False, hidden_text=False, redactions=False, remove_links=False, reset_fields=False)

    def _clean_pdf_source(self, source: str, raw: list[dict], clean=None) -> str:
        """The source of an object: descriptions for screen readers, names of layers and
        destinations, addresses."""
        clean = clean or self._cleaner(raw)

        def clean_string(match) -> str:
            text = _pdf_string(match[2])
            if match[1]:
                return f"{match[1]}(about:blank)" if self._is_personal_link(text, raw) else match[0]
            return match[0] if clean(text) == text else fitz.get_pdf_str(clean(text))

        def clean_name(match) -> str:
            text = unquote(match[1].replace("%", "%25").replace("#", "%"))
            if clean(text) == text:
                return match[0]
            return "/" + "".join(c if c.isalnum() and c.isascii() else "".join(f"#{b:02x}" for b in c.encode()) for c in clean(text))

        return _PDF_NAME_RE.sub(clean_name, _PDF_STRING_RE.sub(clean_string, source))

    @staticmethod
    def _has_unreadable_font(page) -> bool:
        """A font that does not say which letters it draws: the page shows a name, its text is nonsense."""
        doc = page.parent
        return any(
            kind in ("Type0", "Type3") and doc.xref_get_key(xref, "ToUnicode")[0] == "null"
            for xref, _, kind, *_ in page.get_fonts()
        )

    @staticmethod
    def _pdf_text(page) -> tuple[str, list]:
        """Text of a page and, for each character, (line id, box) or None for a line end.

        Boxes per character, not page.search_for: that finds parts of words
        ("Anna" in "Annamaria") and says nothing when it finds none.
        """
        chars: list[str] = []
        boxes: list = []
        # No clip: text outside a cropped page is not shown but is still in the file.
        for block in page.get_text("rawdict", flags=_PDF_TEXT_FLAGS, clip=fitz.INFINITE_RECT())["blocks"]:
            for line in block.get("lines", []):
                line_id = len(boxes)
                for span in line["spans"]:
                    for char in span["chars"]:
                        chars.append(char["c"])
                        boxes += [(line_id, fitz.Rect(char["bbox"]))] * len(char["c"])
                chars.append("\n")
                boxes.append(None)
        return "".join(chars), boxes

    @staticmethod
    def _has_large_image(page) -> bool:
        # The sum, because some scanners store a page as many thin strips.
        images = sum(abs(fitz.Rect(i["bbox"]) & page.rect) for i in page.get_image_info())
        return images >= abs(page.rect) * _OCR_IMAGE_SHARE

    @staticmethod
    def _ocr_text(page) -> tuple[str, list]:
        """Like _pdf_text, from an image of the page. Each character has the box
        of its whole word, and each word counts as a line."""
        matrix = fitz.Matrix(_OCR_ZOOM, _OCR_ZOOM)
        img = Image.open(io.BytesIO(page.get_pixmap(matrix=matrix).tobytes()))
        data = pytesseract.image_to_data(img, lang='ita', output_type=pytesseract.Output.DICT)
        upside_down = False
        if _ocr_confidence(data) < _OCR_MIN_CONFIDENCE:
            # Tesseract turns a sideways page by itself, but reads an upside-down one as nonsense.
            turned = pytesseract.image_to_data(img.rotate(180), lang='ita', output_type=pytesseract.Output.DICT)
            if _ocr_confidence(turned) > _ocr_confidence(data):
                data, upside_down = turned, True
        text, boxes = "", []
        for i, word in enumerate(data['text']):
            if not word.strip():
                continue
            x, y, w, h = (data[k][i] for k in ('left', 'top', 'width', 'height'))
            if upside_down:
                x, y = img.width - x - w, img.height - y - h
            # From the pixels of the page as shown to the coordinates redactions use.
            rect = fitz.Rect(x, y, x + w, y + h) * ~matrix * page.derotation_matrix
            text += word + " "
            boxes += [(i, rect)] * len(word) + [None]
        return text, boxes

    @staticmethod
    def _entity_rects(boxes: list) -> list:
        """One rectangle per line of an entity."""
        rects: dict = {}
        for box in boxes:
            if box:
                line_id, rect = box
                rects[line_id] = rects[line_id] | rect if line_id in rects else fitz.Rect(rect)
        return list(rects.values())


if __name__ == "__main__":
    # "Cancel" ends the process: leave through the cleanup of the file in progress.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    parser = argparse.ArgumentParser(description="Anonymize documents.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    try:
        engine = DocumentAnonymizer()

        # Fail fast with one clear error instead of a per-file warning storm
        # if the AI engine isn't usable at all.
        if not engine.client.health():
            print(json.dumps({"status": "error", "message": f"AI engine not reachable at {engine.client.config.host}. Is Ollama running?"}))
            sys.stdout.flush()
            sys.exit(1)
        if not engine.client.model_available():
            print(json.dumps({"status": "error", "message": f"AI model '{engine.client.config.model}' not installed. Download it from the app before processing."}))
            sys.stdout.flush()
            sys.exit(1)

        processor = FolderProcessor(engine)
        processor.process_folder(args.input, args.output)
    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))
        sys.stdout.flush()
        sys.exit(1)
