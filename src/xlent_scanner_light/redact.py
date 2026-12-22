"""Sladding: lager en kopi av dokumentet der funnene er fjernet.

Prinsipper:
- Originalen endres aldri. Resultatet skrives til en ny fil i samme format.
- Sladdet tekst skal være borte fra filen, ikke bare skjult. For PDF betyr det at
  tekstobjektene fjernes; et overlag med svart boks alene er ikke sladding.
- Etter sladding leses kopien inn på nytt, og hver sladdet tekst søkes etter.
  Finnes noe igjen, står det i rapporten som "rester", og resultatet regnes som ikke OK.
- Kopien skal være ren også der leseren ikke ser: kommentarer, slettet tekst, egenskaper, innebygde
  filer og tidligere versjoner. Se ooxml.py og pdfclean.py.

PDF bruker en hybrid med pypdfium2: tekstobjekter som overlapper en sladdeboks
fjernes, og et rasterutsnitt av de berørte linjene (med svart boks) settes inn i
stedet. Resten av siden beholder tekst og vektorgrafikk, slik at den fortsatt er
søkbar.
"""
from __future__ import annotations

import email
import io
import re
from dataclasses import dataclass, field
from email import policy
from pathlib import Path

from xlent_scanner_light import ooxml, pdfclean
from xlent_scanner_light.business import NOT_REDACTED, REDACT_ON_REQUEST, SHOW_ONLY
from xlent_scanner_light.extract import FILE_NAME, decode_text, extract
from xlent_scanner_light.i18n import Msg, join, language, msg
from xlent_scanner_light.match import Segment as _Segment
from xlent_scanner_light.match import (
    Target,
    loose_rx,
    replace_all,
    replace_segments,
    safe_name,
    target_rx,
)

# Tekst som må kunne erstattes i PDF krever minst så mange tegn, ellers sladdes for mye.
_MIN_LEN = 2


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


def default_choice(f, include_possible: bool = True, redact_companies: bool = False) -> bool | None:
    """Om funnet sladdes uten at brukeren har valgt noe. None: kan ikke sladdes (f.eks. merker)."""
    if f.category in NOT_REDACTED:
        return None
    if f.category in REDACT_ON_REQUEST and not redact_companies:
        return False
    if f.category in SHOW_ONLY:
        return False
    return include_possible or f.level == "sure"


def targets_from_findings(findings, include_possible: bool = True, redact_companies: bool = False,
                          skip: set[str] | frozenset = frozenset(), add: set[str] | frozenset = frozenset()) -> list[Target]:
    """Sladdemål fra funn (se scan.find_all), lengste først og uten duplikater.
    Firmanavn sladdes bare med ``redact_companies``. Brukerens valg gjelder per tekst: ``skip`` er
    verdier som skal stå, ``add`` er verdier som skal sladdes selv om de ellers ikke ville blitt det."""
    found: dict[str, str] = {}
    for f in findings:
        default = default_choice(f, include_possible, redact_companies)
        if default is None:
            continue
        if (default and f.text not in skip) or f.text in add:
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


# ------------------------------------------------------------------ Office
def _office(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    data, res = ooxml.redact_package(src.read_bytes(), src.suffix.lower().lstrip("."), targets)
    dst.write_bytes(data)
    rep.replaced += res.replaced
    rep.warnings += res.warnings


def _text(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    text, enc = decode_text(src.read_bytes())
    new, k = replace_all(text, targets)
    rep.replaced += k
    dst.write_text(new, encoding=enc, newline="")


# Hoder mottakeren ser. De andre forteller om maskiner, brukerkontoer og ruten e-posten tok.
_KEEP_HEADERS = {"from", "to", "cc", "bcc", "reply-to", "sender", "subject", "date"}


def _html(source: str, targets: list[Target]) -> tuple[str, int]:
    """Sladder en HTML-del. Navn delt av formatering («<b>Kari</b> Hansen») behandles samlet."""
    from lxml import html as lx

    from xlent_scanner_light.extract import _BLOCK_TAGS

    root = lx.document_fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", source))
    for el in list(root.iter()):
        if not isinstance(el.tag, str) or el.tag in ("script", "meta", "base", "link"):
            if el.getparent() is not None:
                el.drop_tree()
    groups: list[list[_Segment]] = [[]]

    def segment(el, attr: str) -> None:
        if getattr(el, attr):
            groups[-1].append(_Segment(re.sub(r"\s+", " ", getattr(el, attr)), lambda v: setattr(el, attr, v)))

    def walk(el) -> None:
        if el.tag == "style":
            return
        if el.tag in _BLOCK_TAGS:
            groups.append([])
        segment(el, "text")
        for child in el:
            walk(child)
            segment(child, "tail")
        if el.tag in _BLOCK_TAGS:
            groups.append([])

    walk(root)
    n = sum(replace_segments(g, targets) for g in groups)
    for el in root.iter():
        for key, value in list(el.attrib.items()):
            if key in ("href", "src", "background", "action", "cite"):
                if any(t.text.casefold() in value.casefold() or (t.distinctive and loose_rx(t.text, t.category).search(value)) for t in targets):
                    el.set(key, "about:blank")
                    n += 1
            elif key not in ("style", "class", "width", "height"):
                new, k = replace_all(value, targets)
                if k:
                    el.set(key, new)
                    n += k
    return lx.tostring(root, encoding="unicode", doctype="<!DOCTYPE html>"), n


def _eml(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    from email.message import EmailMessage

    mail = email.message_from_bytes(src.read_bytes(), policy=policy.default)
    out = EmailMessage()
    for name, value in mail.items():
        if name.lower() not in _KEEP_HEADERS:
            continue
        new, k = replace_all(str(value), targets)
        rep.replaced += k
        out[name] = new
    plain, rich = mail.get_body(preferencelist=("plain",)), mail.get_body(preferencelist=("html",))
    if plain is not None or rich is None:
        new, k = replace_all(plain.get_content() if plain is not None else "", targets)
        rep.replaced += k
        out.set_content(new)
    if rich is not None and rich.get_content().strip():
        new, k = _html(rich.get_content(), targets)
        rep.replaced += k
        out.add_alternative(new, subtype="html") if plain is not None else out.set_content(new, subtype="html")
    dropped = [a.get_filename() or msg("uten navn") for a in mail.iter_attachments()]
    if dropped:
        names = join(d if isinstance(d, Msg) else replace_all(d, targets)[0] for d in dropped)
        rep.warnings.append(msg("Vedlegg er fjernet fordi de ikke er kontrollert: {files}", files=names))
    dst.write_bytes(bytes(out))


# ------------------------------------------------------------------ PDF
_SCALE = 200 / 72  # rasteroppløsning for utsnitt: 200 dpi
_MAX_PIXELS = 60_000_000  # svært store sider får lavere oppløsning, ellers går minnet tomt
_PAD = 1.0  # punkter rundt hver sladdeboks
_SCAN_MARGIN = 0.35  # ekstra margin over bilder, som andel av teksthøyden


def _overlaps(a, b) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def _pdf(src: Path, dst: Path, targets: list[Target], rep: RedactionReport) -> None:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    pdf = pdfium.PdfDocument(str(src))
    image_pages: set[int] = set()
    lines = False
    try:
        for number, page in enumerate(pdf):
            # Koordinatene for tekst gjelder siden før den roteres.
            rotation = page.get_rotation()
            page.set_rotation(0)
            boxes, n = _pdf_boxes(page, targets)
            rep.replaced += n
            if boxes:
                if _pdf_lines(pdf, page, boxes):
                    lines = True
                else:
                    image_pages.add(number)
            page.set_rotation(rotation)
            if boxes:
                page.gen_content()
        buf = io.BytesIO()
        pdf.save(buf, version=17, flags=raw.FPDF_REMOVE_SECURITY)
    finally:
        pdf.close()
    # Bildene telles i originalen: i kopien er også de sladdede linjene bilder.
    _blocks, _notes, unchecked = pdfclean.read_hidden(src, set())
    unchecked = [u for u in unchecked if not u.startswith("vedlegg")]
    if unchecked:
        rep.warnings.append(msg("Ikke kontrollert, se over selv: {what}.", what=join(unchecked)))
    data, n, warnings = pdfclean.clean(buf.getvalue(), targets, image_pages)
    dst.write_bytes(data)
    rep.replaced += n
    rep.warnings += warnings
    if lines:
        rep.warnings.append(
            msg("Linjer med sladdet tekst er gjort om til bilder i PDF-en. Resten av teksten er fortsatt søkbar.")
        )
    if image_pages:
        pages = ", ".join(str(i + 1) for i in sorted(image_pages))
        rep.warnings.append(msg(
            "Side {pages} er gjort om til bilde fordi teksten lå over et bilde eller i et sammensatt element.", pages=pages))


def _pdf_boxes(page, targets: list[Target]) -> tuple[list[tuple], int]:
    tp = page.get_textpage()
    boxes, n = [], 0
    try:
        for t in targets:
            exact = not target_rx(t.text, t.category).flags & re.IGNORECASE
            for word in dict.fromkeys((t.text, t.text.upper()) if exact else (t.text,)):
                search = tp.search(word, match_case=exact, match_whole_word=False)
                while (hit := search.get_next()) is not None:
                    idx, cnt = hit
                    boxes += [tp.get_rect(i) for i in range(tp.count_rects(idx, cnt))]
                    n += 1
    finally:
        tp.close()
    return [(l - _PAD, b - _PAD, r + _PAD, t + _PAD) for l, b, r, t in boxes], n


def _pdf_lines(pdf, page, boxes: list[tuple]) -> bool:
    """Fjerner tekstobjektene under boksene og setter inn et bilde av linjen med svart boks. Ligger
    teksten over et bilde (skannet side med tekstlag) eller i et gjenbrukt element, ville innholdet
    blitt liggende under; da gjøres hele siden om til ett bilde. Gir usann i det tilfellet."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from PIL import ImageDraw

    left, bottom, right, top = page.get_bbox()
    scale = min(_SCALE, (_MAX_PIXELS / max((right - left) * (top - bottom), 1.0)) ** 0.5)
    # Merknader tegnes ikke inn i bildet: de sladdes for seg.
    img = page.render(scale=scale, may_draw_forms=False, draw_annots=False).to_pil().convert("RGB")
    draw = ImageDraw.Draw(img)
    objects = list(page.get_objects(max_depth=1))
    covered = [(o, o.get_bounds()) for o in objects]
    pictures = [ob for o, ob in covered if o.type == raw.FPDF_PAGEOBJ_IMAGE]
    for l, b, r, t in boxes:
        if any(_overlaps((l, b, r, t), p) for p in pictures):
            # Tekstlaget fra tekstgjenkjenning ligger sjelden nøyaktig over bokstavene i bildet.
            extra = (t - b) * _SCAN_MARGIN
            l, b, r, t = l - extra, b - extra, r + extra, t + extra
        draw.rectangle([(l - left) * scale, (top - t) * scale, (r - left) * scale, (top - b) * scale], fill="black")

    def insert(l, b, r, t) -> None:
        if not _overlaps((l, b, r, t), (left, bottom, right, top)):
            return  # teksten lå utenfor siden og skal bare bort
        crop = img.crop((int((l - left) * scale), int((top - t) * scale), int((r - left) * scale) + 1, int((top - b) * scale) + 1))
        image = pdfium.PdfImage.new(pdf)
        image.set_bitmap(pdfium.PdfBitmap.from_pil(crop))
        image.set_matrix(pdfium.PdfMatrix().scale(r - l, t - b).translate(l, b))
        page.insert_obj(image)

    flat = any(o.type in (raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_FORM) and any(_overlaps(ob, bx) for bx in boxes)
               for o, ob in covered)
    if flat:
        for o in objects:
            page.remove_obj(o)
        insert(left, bottom, right, top)
        return False
    removed = []
    for o, ob in covered:
        if o.type == raw.FPDF_PAGEOBJ_TEXT and any(_overlaps(ob, bx) for bx in boxes):
            removed.append(ob)
            page.remove_obj(o)
    for l, b, r, t in removed:
        # Utsnittet dekker hele det fjernede tekstobjektet, så linjen ser lik ut, men er et bilde.
        insert(l - _PAD, b - _PAD, r + _PAD, t + _PAD)
    return True


# ------------------------------------------------------------------ hovedfunksjon
_HANDLERS = {
    "docx": _office,
    "xlsx": _office,
    "pptx": _office,
    "pdf": _pdf,
    "eml": _eml,
    "txt": _text,
    "md": _text,
    "csv": _text,
}


def default_output(path: str | Path, targets: list[Target] | None = None) -> Path:
    p = Path(path)
    return p.with_name(copy_name(p.name, targets or []))


# Slutten på navnet til en kopi, på alle språkene: en kopi skal kjennes igjen også etter et språkbytte.
COPY_SUFFIXES = {"nb": "_sladdet", "sv": "_maskerad", "da": "_maskeret", "en": "_redacted"}


def copy_suffix() -> str:
    return COPY_SUFFIXES[language()]


def copy_name(name: str, targets: list[Target]) -> str:
    """Navnet på kopien. Funn i filnavnet sladdes også: «Kari_Hansen_CV.docx» blir «NAVN_CV_sladdet.docx»."""
    p = Path(name)
    return f"{safe_name(p.stem, targets)}{copy_suffix()}{p.suffix}"


def redact(
    path: str | Path,
    output: str | Path | None = None,
    targets: list[Target] | None = None,
    include_possible: bool = True,
    settings=None,
) -> RedactionReport:
    src = Path(path)
    fmt = src.suffix.lower().lstrip(".")
    if fmt not in _HANDLERS:
        raise ValueError(msg("Sladding støttes ikke for {suffix}", suffix=f".{fmt}"))
    warnings: list[str] = []
    if targets is None:
        targets = collect_targets(src, include_possible=include_possible, settings=settings, warnings=warnings)
    dst = Path(output) if output else default_output(src, targets)
    if dst.resolve() == src.resolve():
        raise ValueError(msg("Utfilen kan ikke være den samme som originalen."))
    rep = RedactionReport(str(src), str(dst), targets=targets, warnings=warnings)
    _HANDLERS[fmt](src, dst, targets, rep)
    _verify(dst, fmt, targets, rep)
    return rep


def _verify(dst: Path, fmt: str, targets: list[Target], rep: RedactionReport) -> None:
    """Leser kopien på nytt og leter etter hver sladdet tekst, med samme regler som ved erstatningen.
    Kontrollen går i tillegg gjennom filen utenom den vanlige lesingen: en lesing som ikke ser et
    sted i filen, kan heller ikke si at stedet er rent."""
    where: dict[str, list[str]] = {}
    doc = extract(dst)
    for b in doc.blocks:
        if b.kind == FILE_NAME:
            continue
        for t in targets:
            if target_rx(t.text, t.category).search(b.text):
                where.setdefault(t.text, []).append(b.location)
    raw = {}
    if fmt in ooxml.FORMATS:
        raw = ooxml.residue(dst.read_bytes(), targets)
    elif fmt == "pdf":
        raw = pdfclean.residue(dst.read_bytes(), targets)
    for text, places in raw.items():
        where.setdefault(text, []).extend(places)
    rep.residue = sorted(where)
    rep.residue_where = [msg("«{text}» ({where})", text=t, where=join(dict.fromkeys(where[t]))) for t in rep.residue]
    if fmt in ooxml.FORMATS:
        rep.warnings += [w for w in doc.warnings if w.startswith("Ikke kontrollert")]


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
