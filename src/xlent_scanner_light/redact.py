"""Sladding: lager en kopi av dokumentet der funnene er fjernet.

Prinsipper:
- Originalen endres aldri. Resultatet skrives til en ny fil i samme format.
- Sladdet tekst skal være borte fra filen, ikke bare skjult. For PDF betyr det at
  tekstobjektene fjernes; et overlag med svart boks alene er ikke sladding.
- Etter sladding leses kopien inn på nytt, og hver sladdet tekst søkes etter.
  Finnes noe igjen, står det i rapporten som "rester", og resultatet regnes som ikke OK.
- Metadata (forfatter, tittel, sist endret av) tømmes, siden de ofte inneholder navn.

PDF bruker en hybrid med pypdfium2: tekstobjekter som overlapper en sladdeboks
fjernes, og et rasterutsnitt av de berørte linjene (med svart boks) settes inn i
stedet. Resten av siden beholder tekst og vektorgrafikk, slik at den fortsatt er
søkbar.
"""
from __future__ import annotations

import email
import re
from dataclasses import dataclass, field
from email import policy
from pathlib import Path

from xlent_scanner_light.extract import decode_text, extract

LABELS = {
    "person_name": "NAVN",
    "email": "E-POST",
    "phone": "TELEFON",
    "fodselsnummer_no": "FØDSELSNUMMER",
    "personnummer_se": "PERSONNUMMER",
    "cpr_dk": "CPR",
    "bank_account_no": "KONTONUMMER",
    "org_nr_no": "ORG.NR.",
    "org_nr_se": "ORG.NR.",
    "iban": "IBAN",
    "credit_card": "KORTNUMMER",
    "secret": "HEMMELIGHET",
    "blacklist": "SLADDET",
    "client": "KUNDE",
    "company": "VIRKSOMHET",
    "address": "ADRESSE",
    "medical": "HELSEOPPLYSNING",
    "birth_date": "FØDSELSDATO",
    "ethnicity": "ETNISITET",
    "religion": "RELIGION",
    "political_opinion": "POLITISK OPPFATNING",
    "trade_union": "FAGFORENING",
    "sexual_orientation": "SEKSUELL ORIENTERING",
    "cvr_dk": "ORG.NR.",
    "rate": "BELØP",
    "amount": "BELØP",
    "unit_price": "BELØP",
    "salary": "BELØP",
    "margin": "SATS",
    "url": "NETTADRESSE",
    "ip_address": "IP-ADRESSE",
}
# Funn som beskriver dokumentet (f.eks. «Konfidensielt») og ikke er innhold som skal fjernes.
from xlent_scanner_light.business import NOT_REDACTED, REDACT_ON_REQUEST  # noqa: E402

# Tekst som må kunne erstattes i PDF krever minst så mange tegn, ellers sladdes for mye.
_MIN_LEN = 2


@dataclass
class Target:
    text: str
    category: str


@dataclass
class RedactionReport:
    source: str
    output: str
    targets: list[Target] = field(default_factory=list)
    replaced: int = 0
    residue: list[str] = field(default_factory=list)  # tekst som fortsatt finnes etter sladding
    residue_where: list[str] = field(default_factory=list)  # «tekst» (plassering) for hver rest
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.residue


def targets_from_findings(findings, include_possible: bool = True, redact_companies: bool = False) -> list[Target]:
    """Sladdemål fra funn (se scan.find_all), lengste først og uten duplikater.
    Firmanavn sladdes bare med ``redact_companies``."""
    found: dict[str, str] = {}
    for f in findings:
        if f.category in NOT_REDACTED or (f.category in REDACT_ON_REQUEST and not redact_companies):
            continue
        if include_possible or f.level == "sure":
            found.setdefault(f.text, f.category)
    targets = [Target(t, c) for t, c in found.items() if len(t.strip()) >= _MIN_LEN]
    return sorted(targets, key=lambda t: -len(t.text))


def collect_targets(path: str | Path, include_possible: bool = True, settings=None,
                    warnings: list[str] | None = None) -> list[Target]:
    """Alle funn i dokumentet som skal sladdes. Hvitelisten og svartelisten i
    ``settings`` gjelder; uten innstillinger brukes bare de innebygde detektorene.
    ``warnings`` får meldinger om egne mønstre som ikke ble kjørt ferdig."""
    from xlent_scanner_light.scan import find_all

    doc = extract(path)
    before = len(doc.warnings)
    findings = find_all(doc, settings)
    if warnings is not None:
        warnings += doc.warnings[before:]
    return targets_from_findings(findings, include_possible,
                                 redact_companies=bool(settings and settings.redact_companies))


def _replacement(t: Target) -> str:
    return f"[{LABELS.get(t.category, 'SLADDET')}]"


def _target_rx(text: str, category: str = "") -> re.Pattern:
    """Hele forekomster av et mål. Grensen avhenger av tegnet i kanten: et beløp som «100»
    skal treffes i «100kr», men ikke inne i «1000»; et navn ikke inne i et lengre ord,
    men gjerne i genitiv («Ola Nordmanns» -> «[NAVN]s»)."""
    left = r"(?<!\d)" if text[:1].isdigit() else r"(?<!\w)" if text[:1].isalnum() else ""
    if text[-1:].isdigit():
        right = r"(?!\d)"
    elif text[-1:].isalnum():
        right = r"(?=s?(?!\w))" if category == "person_name" else r"(?!\w)"
    else:
        right = ""
    return re.compile(left + re.escape(text) + right)


def _replace_all(text: str, targets: list[Target]) -> tuple[str, int]:
    """Erstatter hele forekomster (ikke inne i lengre ord eller tall) av hvert mål."""
    n = 0
    for t in targets:
        text, k = _target_rx(t.text, t.category).subn(_replacement(t), text)
        n += k
    return text, n


# ------------------------------------------------------------------ Office
def _all_runs(para) -> list:
    """Alle tekstbiter i avsnittet. I Word gir ``para.runs`` ikke tekst inne i lenker
    (w:hyperlink), sporede endringer (w:ins) eller smarte koder, selv om teksten vises og
    blir lest ut. Her tas alle w:r med som hører til akkurat dette avsnittet."""
    p = getattr(para, "_p", None)
    if p is None or not p.tag.endswith("}p") or "wordprocessingml" not in p.tag:
        return list(para.runs)
    from docx.oxml.ns import qn
    from docx.text.run import Run

    out = []
    for r in p.iter(qn("w:r")):
        owner = next(r.iterancestors(qn("w:p")), None)
        if owner is p and next(r.iterancestors(qn("w:del")), None) is None:
            out.append(Run(r, para))
    return out


def _redact_link_targets(part, targets: list[Target], rep: RedactionReport) -> None:
    """Lenkeadressen ligger utenfor teksten (i relasjonene til delen). Inneholder den et
    funn, erstattes hele adressen, ellers ville funnet følge med i kopien."""
    keys = [t.text.casefold() for t in targets]
    for rel in part.rels.values():
        if rel.reltype.endswith("/hyperlink") and rel.is_external:
            target = str(rel._target)
            if any(k in target.casefold() for k in keys):
                rel._target = "about:blank"
                rep.replaced += 1


def _redact_paragraph(para, targets: list[Target]) -> int:
    """Erstatter i ett avsnitt (python-docx eller python-pptx). Ligger et funn innenfor
    én tekstbit (run), beholdes formateringen. Krysser det flere, slås teksten sammen
    i første run, slik at ingenting av funnet blir stående igjen."""
    n = 0
    runs = _all_runs(para)
    for run in runs:
        new, k = _replace_all(run.text, targets)
        if k:
            run.text = new
            n += k
    full = "".join(r.text for r in runs)
    new, k = _replace_all(full, targets)
    if k and runs:
        runs[0].text = new
        for r in runs[1:]:
            r.text = ""
        n += k
    return n


def _docx(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    from docx import Document as Docx

    d = Docx(str(src))
    paras = list(d.paragraphs)
    for table in d.tables:
        for row in table.rows:
            for cell in row.cells:
                paras.extend(cell.paragraphs)
    for section in d.sections:
        for part in (section.header, section.footer, section.first_page_header, section.first_page_footer):
            paras.extend(part.paragraphs)
            for table in part.tables:
                for row in table.rows:
                    for cell in row.cells:
                        paras.extend(cell.paragraphs)
    seen = set()
    for p in paras:
        if id(p._p) in seen:  # sammenslåtte celler gir samme avsnitt flere ganger
            continue
        seen.add(id(p._p))
        rep.replaced += _redact_paragraph(p, targets)
    _redact_link_targets(d.part, targets, rep)
    for section in d.sections:
        for part in (section.header, section.footer, section.first_page_header, section.first_page_footer):
            _redact_link_targets(part.part, targets, rep)
    cp = d.core_properties
    cp.author = cp.last_modified_by = cp.title = cp.subject = cp.keywords = cp.comments = ""
    d.save(str(dst))
    if any("comments" in str(part.partname) for part in d.part.package.iter_parts()):
        rep.warnings.append("Dokumentet har kommentarer. De er ikke sladdet.")


def _xlsx(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    from openpyxl import load_workbook

    wb = load_workbook(str(src))
    for ws in wb.worksheets:
        # Bare celler som finnes. iter_rows() lager alle tomme celler også, og tar da alt minnet
        # når det står én forvillet celle langt nede i arket.
        cells = list(ws._cells.values())
        for cell in cells:
            if isinstance(cell.value, str):
                new, k = _replace_all(cell.value, targets)
                if k:
                    cell.value = new
                    rep.replaced += k
            elif isinstance(cell.value, int | float) and not isinstance(cell.value, bool):
                # Tall som kontonummer eller fødselsnummer kan ligge lagret som tall.
                new, k = _replace_all(str(cell.value), targets)
                if k:
                    cell.value = new
                    rep.replaced += k
        for cell in cells:
            if cell.comment is not None:
                rep.warnings.append(f"Celle {ws.title}!{cell.coordinate} har en merknad. Den er fjernet.")
                cell.comment = None
    wb.properties.creator = ""
    wb.properties.lastModifiedBy = ""
    wb.properties.title = ""
    wb.save(str(dst))


def _pptx(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    from pptx import Presentation

    prs = Presentation(str(src))

    def frames(shapes):
        for shape in shapes:
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        yield cell.text_frame
            elif shape.shape_type == 6:  # gruppe
                yield from frames(shape.shapes)
            elif shape.has_text_frame:
                yield shape.text_frame

    for slide in prs.slides:
        tfs = list(frames(slide.shapes))
        if slide.has_notes_slide:
            tfs.append(slide.notes_slide.notes_text_frame)
        for tf in tfs:
            for para in tf.paragraphs:
                rep.replaced += _redact_paragraph(para, targets)
        _redact_link_targets(slide.part, targets, rep)
    cp = prs.core_properties
    cp.author = cp.last_modified_by = cp.title = cp.subject = cp.keywords = cp.comments = ""
    prs.save(str(dst))


def _text(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    text, enc = decode_text(src.read_bytes())
    new, k = _replace_all(text, targets)
    rep.replaced += k
    dst.write_text(new, encoding=enc, newline="")


def _eml(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    from email.message import EmailMessage

    msg = email.message_from_bytes(src.read_bytes(), policy=policy.default)
    out = EmailMessage()
    for name, value in msg.items():
        if name.lower() in {"content-type", "content-transfer-encoding", "mime-version"}:
            continue
        new, k = _replace_all(str(value), targets)
        rep.replaced += k
        out[name] = new
    body = msg.get_body(preferencelist=("plain", "html"))
    content = body.get_content() if body is not None else ""
    new, k = _replace_all(content, targets)
    rep.replaced += k
    out.set_content(new, subtype=body.get_content_subtype() if body is not None else "plain")
    dropped = [a.get_filename() or "uten navn" for a in msg.iter_attachments()]
    if dropped:
        rep.warnings.append("Vedlegg er fjernet fordi de ikke er kontrollert: " + ", ".join(dropped))
    dst.write_bytes(bytes(out))


# ------------------------------------------------------------------ PDF
_SCALE = 200 / 72  # rasteroppløsning for utsnitt: 200 dpi
_MAX_PIXELS = 60_000_000  # svært store sider får lavere oppløsning, ellers går minnet tomt
_PAD = 1.0  # punkter rundt hver sladdeboks


def _overlaps(a, b) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def _pdf(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from PIL import ImageDraw

    pdf = pdfium.PdfDocument(str(src))
    try:
        for page in pdf:
            w, h = page.get_size()
            tp = page.get_textpage()
            boxes = []
            for t in targets:
                search = tp.search(t.text, match_case=True, match_whole_word=False)
                while (hit := search.get_next()) is not None:
                    idx, cnt = hit
                    boxes += [tp.get_rect(i) for i in range(tp.count_rects(idx, cnt))]
                    rep.replaced += 1
            if not boxes:
                continue
            boxes = [(l - _PAD, b - _PAD, r + _PAD, t + _PAD) for l, b, r, t in boxes]
            scale = min(_SCALE, (_MAX_PIXELS / max(w * h, 1.0)) ** 0.5)
            img = page.render(scale=scale).to_pil().convert("RGB")
            draw = ImageDraw.Draw(img)
            for l, b, r, t in boxes:
                draw.rectangle([l * scale, (h - t) * scale, r * scale, (h - b) * scale], fill="black")
            removed = []
            for obj in list(page.get_objects()):
                if obj.type != raw.FPDF_PAGEOBJ_TEXT:
                    continue
                ob = obj.get_bounds()
                if any(_overlaps(ob, bx) for bx in boxes):
                    removed.append(ob)
                    page.remove_obj(obj)
            for l, b, r, t in removed:
                # Utsnittet dekker hele det fjernede tekstobjektet, så linjen ser lik ut, men er et bilde.
                l, b, r, t = l - _PAD, b - _PAD, r + _PAD, t + _PAD
                crop = img.crop((int(l * scale), int((h - t) * scale), int(r * scale) + 1, int((h - b) * scale) + 1))
                image = pdfium.PdfImage.new(pdf)
                image.set_bitmap(pdfium.PdfBitmap.from_pil(crop))
                image.set_matrix(pdfium.PdfMatrix().scale(r - l, t - b).translate(l, b))
                page.insert_obj(image)
            page.gen_content()
            tp.close()
        pdf.save(str(dst), version=17)
    finally:
        pdf.close()
    _strip_pdf_info(dst)
    rep.warnings.append(
        "Linjer med sladdet tekst er gjort om til bilder i PDF-en. Resten av teksten er fortsatt søkbar."
    )


def _strip_pdf_info(path: Path) -> None:
    """Fjerner dokumentinformasjon (forfatter, tittel ...) ved å nøytralisere /Info-ordboken.
    pypdfium2 lagrer den urørt, så vi overskriver verdiene i filen med like lange blanke."""
    data = bytearray(path.read_bytes())
    for key in (b"/Author", b"/Title", b"/Subject", b"/Keywords"):
        for m in re.finditer(re.escape(key) + rb"\s*\((?:\\.|[^\\)])*\)", bytes(data)):
            start = m.group(0).index(b"(") + m.start() + 1
            end = m.end() - 1
            data[start:end] = b" " * (end - start)
    path.write_bytes(bytes(data))


# ------------------------------------------------------------------ hovedfunksjon
_HANDLERS = {
    "docx": _docx,
    "xlsx": _xlsx,
    "pptx": _pptx,
    "pdf": _pdf,
    "eml": _eml,
    "txt": _text,
    "md": _text,
    "csv": _text,
}


def default_output(path: str | Path) -> Path:
    p = Path(path)
    return p.with_name(f"{p.stem}_sladdet{p.suffix}")


def redact(
    path: str | Path,
    output: str | Path | None = None,
    targets: list[Target] | None = None,
    include_possible: bool = True,
    settings=None,
) -> RedactionReport:
    src = Path(path)
    dst = Path(output) if output else default_output(src)
    if dst.resolve() == src.resolve():
        raise ValueError("Utfilen kan ikke være den samme som originalen.")
    fmt = src.suffix.lower().lstrip(".")
    if fmt not in _HANDLERS:
        raise ValueError(f"Sladding støttes ikke for .{fmt}")
    warnings: list[str] = []
    if targets is None:
        targets = collect_targets(src, include_possible=include_possible, settings=settings, warnings=warnings)
    rep = RedactionReport(str(src), str(dst), targets=targets, warnings=warnings)
    _HANDLERS[fmt](src, dst, targets, rep)
    # Kontroll: les kopien på nytt og let etter hver sladdet tekst, med samme grenser som
    # ved erstatningen (ellers gir «234» treff inne i et annet tall som ikke er et funn).
    where: dict[str, list[str]] = {}
    for b in extract(dst).blocks:
        low = b.text.casefold()
        for t in targets:
            if t.text.casefold() in low and re.search(_target_rx(t.text, t.category).pattern, b.text, re.IGNORECASE):
                where.setdefault(t.text, []).append(b.location)
    rep.residue = sorted(where)
    rep.residue_where = [f"«{t}» ({', '.join(dict.fromkeys(where[t]))})" for t in rep.residue]
    return rep


def main(argv: list[str] | None = None) -> int:
    """Kommandolinje: xlent-scanner-light-redact FIL [UTFIL] [--bare-sikre]"""
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    only_sure = "--bare-sikre" in args
    args = [a for a in args if a != "--bare-sikre"]
    if not args:
        print("Bruk: xlent-scanner-light-redact FIL [UTFIL] [--bare-sikre]")
        return 2
    from xlent_scanner_light.settings import load_settings

    settings = load_settings()
    rep = redact(args[0], args[1] if len(args) > 1 else None,
                 include_possible=settings.redact_possible and not only_sure, settings=settings)
    print(f"Skrev {rep.output}: {len(rep.targets)} funn, {rep.replaced} erstatninger.")
    for w in rep.warnings:
        print("Merk:", w)
    if rep.residue:
        print(f"FEIL: {len(rep.residue)} funn finnes fortsatt i kopien. Ikke del den.")
        return 1
    print("Kontrollert: ingen av funnene finnes i kopien.")
    return 0
