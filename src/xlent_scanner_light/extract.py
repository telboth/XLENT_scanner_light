"""Strukturert tekstuttrekk.

Hvert dokument blir en liste med tekstblokker. Hver blokk vet hvilken type den
er (avsnitt, tabellcelle, topptekst, e-posthode, talenotat ...) og, for
tabellceller, hvilken kolonneoverskrift den står under. Navnegjenkjenningen
bruker dette som signal.

Alt skjer lokalt. PDF uten tekstlag gir status ``not_checked``: dokumentet er
ikke kontrollert, ikke funnet rent.
"""
from __future__ import annotations

import csv
import email
import html
import io
import re
import zipfile
from dataclasses import dataclass, field
from email import policy
from pathlib import Path

# Blokktyper
PARAGRAPH = "paragraph"
HEADING = "heading"
TABLE_CELL = "table_cell"
PAGE_HEADER = "page_header"
PAGE_FOOTER = "page_footer"
EMAIL_HEADER = "email_header"
NOTES = "notes"
LINE = "line"

SUPPORTED_SUFFIXES = {".docx", ".xlsx", ".pptx", ".pdf", ".eml", ".txt", ".md", ".csv"}


@dataclass(frozen=True, slots=True)
class Block:
    text: str
    kind: str
    location: str  # lesbar plassering, f.eks. "Ark Kunder!B3" eller "Side 2, linje 5"
    column_header: str | None = None
    header_field: str | None = None  # for e-posthoder: From, To, Cc ...


@dataclass
class Document:
    path: str
    format: str
    blocks: list[Block] = field(default_factory=list)
    status: str = "ok"  # "ok" eller "not_checked"
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


class UnsupportedFormat(ValueError):
    """Filen kan ikke leses. Meldingen kan vises til brukeren og har aldri dokumentinnhold."""


# Word-, Excel- og PowerPoint-filer er ZIP-arkiver. En liten fil kan pakkes ut til mange GB
# og ta alt minnet på maskinen, så størrelsen kontrolleres før innholdet leses.
OFFICE_MAX_TOTAL = 1024 * 1024 * 1024
OFFICE_MAX_PART = {".docx": 100 * 2**20, ".pptx": 100 * 2**20, ".xlsx": 500 * 2**20}
OFFICE_MAX_RATIO = 200  # gjelder deler over 10 MB
MAX_SPANNED_CELLS = 1_000_000  # Word-tabeller: python-docx lager én celle per spennt kolonne


def check_office(path: Path, suffix: str) -> None:
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError):
        return  # ikke en gyldig Office-fil: leseren gir sin egen feil
    for i in infos:
        is_xml = i.filename.lower().endswith((".xml", ".rels", ".vml"))
        too_dense = i.file_size > 10 * 2**20 and i.file_size > OFFICE_MAX_RATIO * max(i.compress_size, 1)
        if is_xml and (i.file_size > OFFICE_MAX_PART[suffix] or too_dense):
            raise UnsupportedFormat("Filen er uvanlig stor når den pakkes ut, og er ikke lest.")
    if sum(i.file_size for i in infos) > OFFICE_MAX_TOTAL:
        raise UnsupportedFormat("Filen er uvanlig stor når den pakkes ut, og er ikke lest.")


def check_spans(d) -> None:
    from docx.oxml.ns import qn

    total = 0
    for part in d.part.package.iter_parts():
        root = getattr(part, "element", None)
        if root is None:
            continue
        for el in root.iter(qn("w:gridSpan"), qn("w:gridBefore"), qn("w:gridAfter")):
            value = el.get(qn("w:val")) or "0"
            total += min(int(value), MAX_SPANNED_CELLS + 1) if value.isdecimal() and len(value) < 100 else 0
            if total > MAX_SPANNED_CELLS:
                raise UnsupportedFormat("Filen har en tabell med ugyldig oppsett, og er ikke lest.")


def extract(path: str | Path) -> Document:
    p = Path(path)
    suffix = p.suffix.lower()
    readers = {
        ".docx": _docx,
        ".xlsx": _xlsx,
        ".pptx": _pptx,
        ".pdf": _pdf,
        ".eml": _eml,
        ".txt": _txt,
        ".md": _txt,
        ".csv": _csv,
    }
    if suffix not in readers:
        raise UnsupportedFormat(f"Filtypen {suffix or '(ingen)'} støttes ikke")
    if suffix in OFFICE_MAX_PART:
        check_office(p, suffix)
    doc = Document(path=str(p), format=suffix.lstrip("."))
    readers[suffix](p, doc)
    return doc


def extract_text(text: str, name: str = "innlimt tekst") -> Document:
    doc = Document(path=name, format="text")
    _lines(text, doc, "Linje")
    return doc


# ------------------------------------------------------------------ hjelpere
def _add(doc: Document, text: str, kind: str, location: str, **kw) -> None:
    text = text.strip()
    if text:
        doc.blocks.append(Block(text=text, kind=kind, location=location, **kw))


def _lines(text: str, doc: Document, prefix: str) -> None:
    for i, line in enumerate(text.splitlines(), start=1):
        _add(doc, line, LINE, f"{prefix} {i}")


def _table(rows: list[list[str]], doc: Document, where: str) -> None:
    """Tabell der første rad regnes som overskrift."""
    if not rows:
        return
    header = [c.strip() for c in rows[0]]
    for c, value in enumerate(header):
        _add(doc, value, TABLE_CELL, f"{where}, rad 1, kolonne {c + 1}")
    for r, row in enumerate(rows[1:], start=2):
        for c, value in enumerate(row):
            col_header = header[c] if c < len(header) and header[c] else None
            _add(doc, value, TABLE_CELL, f"{where}, rad {r}, kolonne {c + 1}", column_header=col_header)


# ------------------------------------------------------------------ formater
def _docx(path: Path, doc: Document) -> None:
    from docx import Document as Docx

    d = Docx(str(path))
    check_spans(d)
    for i, section in enumerate(d.sections, start=1):
        for para in section.header.paragraphs:
            _add(doc, para.text, PAGE_HEADER, f"Topptekst, seksjon {i}")
        for para in section.footer.paragraphs:
            _add(doc, para.text, PAGE_FOOTER, f"Bunntekst, seksjon {i}")
    for n, para in enumerate(d.paragraphs, start=1):
        style = (para.style.name or "").lower() if para.style is not None else ""
        kind = HEADING if style.startswith(("heading", "overskrift", "title", "tittel")) else PARAGRAPH
        # Linjeskift inne i et avsnitt (f.eks. signaturer) blir egne blokker.
        for j, line in enumerate(para.text.split("\n"), start=1):
            _add(doc, line, kind, f"Avsnitt {n}" + (f", linje {j}" if "\n" in para.text else ""))
    for t, table in enumerate(d.tables, start=1):
        rows = [[cell.text for cell in row.cells] for row in table.rows]
        _table(rows, doc, f"Tabell {t}")


def _xlsx(path: Path, doc: Document) -> None:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    wb = load_workbook(str(path), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            header: dict[int, str] = {}
            for r, c, value in _xlsx_cells(wb, ws):
                if value is None:
                    continue
                text = str(value)
                loc = f"Ark {ws.title}!{get_column_letter(c)}{r}"
                if r == 1:
                    header[c] = text.strip()
                    _add(doc, text, TABLE_CELL, loc)
                else:
                    _add(doc, text, TABLE_CELL, loc, column_header=header.get(c) or None)
    finally:
        wb.close()


def _xlsx_cells(wb, ws):
    """(rad, kolonne, verdi) for cellene som finnes i filen. ``ws.iter_rows`` fyller ut alle tomme
    celler, og da låser én forvillet celle nederst til høyre i arket (XFD1048576) programmet."""
    from openpyxl.worksheet._reader import WorkSheetParser

    with ws._get_source() as src:
        parser = WorkSheetParser(src, ws._shared_strings, data_only=True, epoch=wb.epoch,
                                 date_formats=wb._date_formats, timedelta_formats=wb._timedelta_formats)
        for _, row in parser.parse():
            for cell in row:
                yield cell["row"], cell["column"], cell["value"]


def _pptx(path: Path, doc: Document) -> None:
    from pptx import Presentation

    prs = Presentation(str(path))
    for s, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            if getattr(shape, "has_table", False) and shape.has_table:
                rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
                _table(rows, doc, f"Lysbilde {s}, tabell")
            elif shape.has_text_frame:
                is_title = shape == getattr(slide.shapes, "title", None)
                for p, para in enumerate(shape.text_frame.paragraphs, start=1):
                    text = "".join(run.text for run in para.runs) or ""
                    _add(doc, text, HEADING if is_title else PARAGRAPH, f"Lysbilde {s}, {shape.name}, avsnitt {p}")
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text
            for j, line in enumerate(notes.splitlines(), start=1):
                _add(doc, line, NOTES, f"Lysbilde {s}, talenotat, linje {j}")


def _pdf(path: Path, doc: Document) -> None:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        any_text = False
        for i, page in enumerate(pdf, start=1):
            text = page.get_textpage().get_text_bounded()
            if text.strip():
                any_text = True
            _lines(text.replace("\r\n", "\n").replace("\r", "\n"), doc, f"Side {i}, linje")
        if not any_text:
            doc.status = "not_checked"
            doc.warnings.append("PDF-en har ikke tekstlag (skannet?). Den er ikke kontrollert.")
    finally:
        pdf.close()


_TAG_RE = re.compile(r"<[^<>]+>")  # uten «<» i midten: ellers blir tiden kvadratisk


def _eml(path: Path, doc: Document) -> None:
    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    for field_name in ("From", "To", "Cc", "Bcc", "Reply-To", "Subject"):
        for value in msg.get_all(field_name, []):
            _add(doc, f"{field_name}: {value}", EMAIL_HEADER, f"E-posthode {field_name}", header_field=field_name)
    body = msg.get_body(preferencelist=("plain", "html"))
    if body is not None:
        content = body.get_content()
        if body.get_content_subtype() == "html":
            content = html.unescape(_TAG_RE.sub("\n", content))
        _lines(content, doc, "Brødtekst, linje")
    attachments = [a.get_filename() or "uten navn" for a in msg.iter_attachments()]
    if attachments:
        doc.warnings.append("Vedlegg er ikke kontrollert: " + ", ".join(attachments))


def decode_text(raw: bytes) -> tuple[str, str]:
    """Tekst og tegnkoding. Norsk Excel lagrer CSV som Windows-1252, og «Unicode-tekst» som UTF-16."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), "utf-16"
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), "cp1252"


def _read_text(path: Path, doc: Document) -> str:
    text, enc = decode_text(path.read_bytes())
    if enc == "cp1252":
        doc.warnings.append("Filen er ikke UTF-8; lest som Windows-1252.")
    return text


def _txt(path: Path, doc: Document) -> None:
    text = _read_text(path, doc)
    _lines(text, doc, "Linje")


def _csv(path: Path, doc: Document) -> None:
    text = _read_text(path, doc)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    _table(rows, doc, "CSV")
