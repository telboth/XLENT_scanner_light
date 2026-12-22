"""Strukturert tekstuttrekk.

Hvert dokument blir en liste med tekstblokker. Hver blokk vet hvilken type den
er (avsnitt, tabellcelle, topptekst, e-posthode, talenotat ...) og, for
tabellceller, hvilken kolonneoverskrift den står under. Navnegjenkjenningen
bruker dette som signal.

Skjult innhold (kommentarer, slettet tekst, skjulte ark, bokmerker ...) leses også, og får
``hidden`` satt. Se ooxml.py og pdfclean.py.

Alt skjer lokalt. PDF uten tekstlag gir status ``not_checked``: dokumentet er
ikke kontrollert, ikke funnet rent.
"""
from __future__ import annotations

import csv
import email
import io
import re
import zipfile
from dataclasses import dataclass, field
from email import policy
from pathlib import Path

from xlent_scanner_light.i18n import join, msg

# Blokktyper
PARAGRAPH = "paragraph"
HEADING = "heading"
TABLE_CELL = "table_cell"
PAGE_HEADER = "page_header"
PAGE_FOOTER = "page_footer"
EMAIL_HEADER = "email_header"
NOTES = "notes"
LINE = "line"
FILE_NAME = "file_name"

SUPPORTED_SUFFIXES = {".docx", ".xlsx", ".pptx", ".pdf", ".eml", ".txt", ".md", ".csv"}


@dataclass(frozen=True, slots=True)
class Block:
    text: str
    kind: str
    location: str  # lesbar plassering, f.eks. "Ark Kunder!B3" eller "Side 2, linje 5"
    column_header: str | None = None
    header_field: str | None = None  # for e-posthoder: From, To, Cc ...
    hidden: bool = False  # vises ikke når dokumentet åpnes på vanlig måte
    # Linjen er brutt midt i et avsnitt (PDF, tekst og e-post med faste linjeskift), så neste
    # blokk fortsetter samme avsnitt. Se scan.join_wrapped_lines.
    joins_next: bool = False


@dataclass
class Document:
    path: str
    format: str
    blocks: list[Block] = field(default_factory=list)
    status: str = "ok"  # "ok" eller "not_checked"
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks if b.kind != FILE_NAME)


class UnsupportedFormat(ValueError):
    """Filen kan ikke leses. Meldingen kan vises til brukeren og har aldri dokumentinnhold."""


def unsupported(suffix: str) -> UnsupportedFormat:
    return UnsupportedFormat(msg("Filtypen {suffix} støttes ikke.", suffix=suffix or msg("(ingen)")))


# Word-, Excel- og PowerPoint-filer er ZIP-arkiver. En liten fil kan pakkes ut til mange GB
# og ta alt minnet på maskinen, så størrelsen kontrolleres før innholdet leses.
OFFICE_MAX_TOTAL = 1024 * 1024 * 1024
OFFICE_MAX_PART = {".docx": 100 * 2**20, ".pptx": 100 * 2**20, ".xlsx": 500 * 2**20}
OFFICE_MAX_RATIO = 200  # gjelder deler over 10 MB
MAX_SPANNED_CELLS = 1_000_000  # Word-tabeller: python-docx lager én celle per spennt kolonne


def check_office(path: Path | io.BytesIO, suffix: str) -> None:
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError):
        return  # ikke en gyldig Office-fil: leseren gir sin egen feil
    for i in infos:
        is_xml = i.filename.lower().endswith((".xml", ".rels", ".vml"))
        too_dense = i.file_size > 10 * 2**20 and i.file_size > OFFICE_MAX_RATIO * max(i.compress_size, 1)
        if is_xml and (i.file_size > OFFICE_MAX_PART[suffix] or too_dense):
            raise UnsupportedFormat(msg("Filen er uvanlig stor når den pakkes ut, og er ikke lest."))
    if sum(i.file_size for i in infos) > OFFICE_MAX_TOTAL:
        raise UnsupportedFormat(msg("Filen er uvanlig stor når den pakkes ut, og er ikke lest."))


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
                raise UnsupportedFormat(msg("Filen har en tabell med ugyldig oppsett, og er ikke lest."))


def extract(path: str | Path, name: str | None = None) -> Document:
    """``name`` er filnavnet brukeren ser, når filen ligger under et midlertidig navn."""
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
        raise unsupported(suffix)
    if suffix in OFFICE_MAX_PART:
        check_office(p, suffix)
    doc = Document(path=str(p), format=suffix.lstrip("."))
    readers[suffix](p, doc)
    if suffix in {".docx", ".xlsx", ".pptx"}:
        _office_hidden(p.read_bytes(), doc)
    _file_name(Path(name).stem if name else p.stem, doc)
    return doc


def extract_bytes(data: bytes, fmt: str, depth: int = 0) -> Document:
    """En Office-fil som ligger inne i en annen fil."""
    check_office(io.BytesIO(data), f".{fmt}")
    doc = Document(path="", format=fmt)
    {"docx": _docx, "xlsx": _xlsx, "pptx": _pptx}[fmt](io.BytesIO(data), doc)
    _office_hidden(data, doc, depth)
    return doc


def _file_name(stem: str, doc: Document) -> None:
    """Filnavnet følger med når filen deles: «Oppsigelse_Kari_Hansen.docx»."""
    words = re.sub(r"[_.+\-]+|(?<=[a-zæøå])(?=[A-ZÆØÅ])", " ", stem)
    words = re.sub(r"\b(?:CV|cv|Cv)\b|\b(?:sladdet|maskerad|maskeret|redacted)\b", " - ", words)
    _add(doc, words, FILE_NAME, msg("Filnavn"), hidden=True)


def _hidden(doc: Document, blocks: list[tuple[str, str]], notes: list[str], unchecked: list[str]) -> None:
    for where, text in blocks:
        _add(doc, text, LINE, where, hidden=True)
    if notes:
        doc.warnings.append(msg("Skjult innhold er med i skanningen: {what}.", what=join(notes)))
    if unchecked:
        doc.warnings.append(msg("Ikke kontrollert, se over selv: {what}.", what=join(unchecked)))


def _office_hidden(data: bytes, doc: Document, depth: int = 0) -> None:
    from xlent_scanner_light.ooxml import read_hidden

    h = read_hidden(data, {b.text for b in doc.blocks}, depth)
    _hidden(doc, h.blocks, h.notes, h.unchecked)


def extract_text(text: str, name: str = "innlimt tekst") -> Document:
    doc = Document(path=name, format="text")
    _lines(text, doc, "Linje {n}")
    return doc


# ------------------------------------------------------------------ hjelpere
def _add(doc: Document, text: str, kind: str, location: str, **kw) -> None:
    text = text.strip()
    if text:
        doc.blocks.append(Block(text=text, kind=kind, location=location, **kw))


WRAP_SHARE = 0.75  # en linje som er minst så lang som en typisk full linje, regnes som brutt


def wrapped_lines(lines: list[str]) -> list[bool]:
    """Om hver linje fortsetter på neste: den er nesten like lang som en full linje i teksten,
    og neste linje er ikke tom. Korte linjer (overskrifter, tabellrader, siste linje i et avsnitt)
    og linjer før en tom linje avslutter avsnittet."""
    lengths = sorted(len(x.strip()) for x in lines if x.strip())
    if len(lengths) < 3:
        return [False] * len(lines)
    full = lengths[int(0.8 * (len(lengths) - 1))]
    if full < 40:
        return [False] * len(lines)

    def wraps(i: int) -> bool:
        line, nxt = lines[i].strip(), lines[i + 1].strip() if i + 1 < len(lines) else ""
        return (bool(line) and bool(nxt) and len(line) >= WRAP_SHARE * full
                # Slutt på setning eller felt, og felt som «Adresse: …» på en av linjene, avslutter.
                and not line.endswith((".", "!", "?", ":", ";"))
                and not line.isupper()  # overskrift i store bokstaver
                and not _FIELD_LINE.match(line) and not _FIELD_LINE.match(nxt))

    return [wraps(i) for i in range(len(lines))]


_FIELD_LINE = re.compile(r"^[^\W\d][\w .()/-]{0,30}:\s")


def _lines(text: str, doc: Document, where: str, **args) -> None:
    """``where`` er malen for plasseringen, med {n} for linjenummeret."""
    lines = text.splitlines()
    for i, (line, wrapped) in enumerate(zip(lines, wrapped_lines(lines)), start=1):
        _add(doc, line, LINE, msg(where, n=i, **args), joins_next=wrapped)


def _table(rows: list[list[str]], doc: Document, where: str) -> None:
    """Tabell der første rad regnes som overskrift."""
    if not rows:
        return
    header = [c.strip() for c in rows[0]]
    for c, value in enumerate(header):
        _add(doc, value, TABLE_CELL, msg("{where}, rad {r}, kolonne {c}", where=where, r=1, c=c + 1))
    for r, row in enumerate(rows[1:], start=2):
        for c, value in enumerate(row):
            col_header = header[c] if c < len(header) and header[c] else None
            _add(doc, value, TABLE_CELL, msg("{where}, rad {r}, kolonne {c}", where=where, r=r, c=c + 1), column_header=col_header)


def _source(path: Path | io.BytesIO):
    return str(path) if isinstance(path, Path) else path


# ------------------------------------------------------------------ formater
def _para_text(para) -> str:
    """Teksten slik leseren ser den. ``para.text`` hopper over sporede tillegg og innholdsfelt i avsnittet."""
    from docx.oxml.ns import qn
    from docx.text.run import Run

    p = para._p
    if next(p.iter(qn("w:ins"), qn("w:moveTo"), qn("w:sdt"), qn("w:smartTag")), None) is None:
        return para.text
    return "".join(Run(r, para).text for r in p.iter(qn("w:r"))
                   if next(r.iterancestors(qn("w:p")), None) is p
                   and next(r.iterancestors(qn("w:del"), qn("w:moveFrom")), None) is None)


def _docx(path: Path | io.BytesIO, doc: Document) -> None:
    from docx import Document as Docx

    d = Docx(_source(path))
    check_spans(d)
    for i, section in enumerate(d.sections, start=1):
        for para in section.header.paragraphs:
            _add(doc, _para_text(para), PAGE_HEADER, msg("Topptekst, seksjon {n}", n=i))
        for para in section.footer.paragraphs:
            _add(doc, _para_text(para), PAGE_FOOTER, msg("Bunntekst, seksjon {n}", n=i))
    for n, para in enumerate(d.paragraphs, start=1):
        style = (para.style.name or "").lower() if para.style is not None else ""
        kind = HEADING if style.startswith(("heading", "overskrift", "title", "tittel")) else PARAGRAPH
        text = _para_text(para)
        # Linjeskift inne i et avsnitt (f.eks. signaturer) blir egne blokker.
        for j, line in enumerate(text.split("\n"), start=1):
            _add(doc, line, kind, msg("Avsnitt {n}, linje {line}", n=n, line=j) if "\n" in text else msg("Avsnitt {n}", n=n))
    for t, table in enumerate(d.tables, start=1):
        rows = [[cell.text for cell in row.cells] for row in table.rows]
        _table(rows, doc, msg("Tabell {n}", n=t))


def _xlsx(path: Path | io.BytesIO, doc: Document) -> None:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    wb = load_workbook(_source(path), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            header: dict[int, str] = {}
            for r, c, value in _xlsx_cells(wb, ws):
                if value is None:
                    continue
                text = str(value)
                loc = msg("Ark {sheet}!{cell}", sheet=ws.title, cell=f"{get_column_letter(c)}{r}")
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


def _pptx(path: Path | io.BytesIO, doc: Document) -> None:
    from pptx import Presentation

    prs = Presentation(_source(path))
    for s, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            if getattr(shape, "has_table", False) and shape.has_table:
                rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
                _table(rows, doc, msg("Lysbilde {n}, tabell", n=s))
            elif shape.has_text_frame:
                is_title = shape == getattr(slide.shapes, "title", None)
                for p, para in enumerate(shape.text_frame.paragraphs, start=1):
                    text = "".join(run.text for run in para.runs) or ""
                    _add(doc, text, HEADING if is_title else PARAGRAPH, msg("Lysbilde {n}, {shape}, avsnitt {p}", n=s, shape=shape.name, p=p))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text
            for j, line in enumerate(notes.splitlines(), start=1):
                _add(doc, line, NOTES, msg("Lysbilde {n}, talenotat, linje {line}", n=s, line=j))


def _pdf(path: Path, doc: Document) -> None:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        any_text = False
        for i, page in enumerate(pdf, start=1):
            tp = page.get_textpage()
            text = tp.get_text_bounded()
            if text.strip():
                any_text = True
            _lines(text.replace("\r\n", "\n").replace("\r", "\n"), doc, "Side {page}, linje {n}", page=i)
            # Tekst utenfor kanten av siden, f.eks. i en beskåret PDF, vises ikke, men ligger i filen.
            if tp.count_chars() > len(text):
                shown = {" ".join(line.split()) for line in text.splitlines()}
                for line in tp.get_text_range().splitlines():
                    if " ".join(line.split()) not in shown and not any(line.strip() in s for s in shown):
                        _add(doc, line, LINE, msg("Side {n}, utenfor synlig område", n=i), hidden=True)
        if not any_text:
            doc.status = "not_checked"
            doc.warnings.append(msg("PDF-en har ikke tekstlag (skannet?). Den er ikke kontrollert."))
    finally:
        pdf.close()
    from xlent_scanner_light.pdfclean import read_hidden

    _hidden(doc, *read_hidden(path, {b.text for b in doc.blocks}))


_BLOCK_TAGS = frozenset("address article aside blockquote br dd div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 "
                        "header hr li main nav ol p pre section table tbody td tfoot th thead title tr ul".split())


def html_text(source: str, alt: bool = False) -> str:
    """Teksten i en HTML-del, med linjeskift bare der HTML-en har det. «<b>Kari</b> Hansen» blir én linje.
    Med ``alt`` kommer bildenes alternative tekst i tillegg."""
    from lxml import html as lx

    if not source.strip():
        return ""
    root = lx.document_fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", source))
    out: list[str] = []

    def walk(el) -> None:
        if not isinstance(el.tag, str) or el.tag in ("script", "style"):
            return
        block = el.tag in _BLOCK_TAGS
        if block:
            out.append("\n")
        out.append(re.sub(r"\s+", " ", el.text or ""))
        for child in el:
            walk(child)
            out.append(re.sub(r"\s+", " ", child.tail or ""))
        if block:
            out.append("\n")

    walk(root)
    if alt:
        out += [f"\n{v}\n" for el in root.iter() if isinstance(el.tag, str) for a in ("alt", "title") if (v := el.get(a))]
    return re.sub(r"\n[ \n]*", "\n", "".join(out)).strip()


def _eml(path: Path, doc: Document) -> None:
    mail = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    for field_name in ("From", "To", "Cc", "Bcc", "Reply-To", "Subject"):
        for value in mail.get_all(field_name, []):
            _add(doc, f"{field_name}: {value}", EMAIL_HEADER, msg("E-posthode {field}", field=field_name), header_field=field_name)
    body = mail.get_body(preferencelist=("plain", "html"))
    if body is not None:
        content = body.get_content()
        if body.get_content_subtype() == "html":
            content = html_text(content)
        _lines(content, doc, "Brødtekst, linje {n}")
    other = mail.get_body(preferencelist=("html",))
    if other is not None:
        # HTML-delen er den mottakeren vanligvis ser, og kan si noe annet enn tekstdelen.
        seen = {b.text for b in doc.blocks}
        for line in html_text(other.get_content(), alt=True).splitlines():
            if line.strip() and line.strip() not in seen:
                seen.add(line.strip())
                _add(doc, line, LINE, msg("HTML-del"), hidden=other is not body)
    attachments = [a.get_filename() or msg("uten navn") for a in mail.iter_attachments()]
    if attachments:
        doc.warnings.append(msg("Vedlegg er ikke kontrollert: {files}", files=join(attachments)))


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
        doc.warnings.append(msg("Filen er ikke UTF-8; lest som Windows-1252."))
    return text


def _txt(path: Path, doc: Document) -> None:
    text = _read_text(path, doc)
    _lines(text, doc, "Linje {n}")


def _csv(path: Path, doc: Document) -> None:
    text = _read_text(path, doc)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    _table(rows, doc, "CSV")
