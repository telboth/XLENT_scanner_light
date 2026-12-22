"""Det i en PDF som ikke står på sidene: egenskaper, bokmerker, merknader, skjemafelt, vedlegg.

Teksten på sidene sladdes med pypdfium2 i redact.py. Her brukes pypdf, som gir tilgang til
objektene i filen. Kopien bygges opp på nytt av det som fortsatt er i bruk, så tidligere
versjoner av dokumentet (som PDF-programmer ofte lar ligge i filen) følger ikke med.
"""
from __future__ import annotations

import io
import logging
import re
from collections.abc import Iterator
from pathlib import Path

from xlent_scanner_light.i18n import msg, plural
from xlent_scanner_light.match import Target, hits, loose_rx, replace_all

logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # meldingene kan inneholde tekst fra dokumentet

_LOCAL_PATH = re.compile(r"^(?:file:|[A-Za-z]:[\\/]|/[A-Za-z]/|\\\\)", re.IGNORECASE)
_ACTUAL_TEXT = re.compile(rb"/(?:ActualText|Alt|E)\s*(\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]*>)", re.S)
_MAX_CONTENT = 200 * 1024 * 1024


def _reader(source: Path | bytes):
    from pypdf import PdfReader

    data = source if isinstance(source, bytes) else source.read_bytes()
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:  # PDF-er som kan leses, men er sperret for endring
        reader = PdfReader(io.BytesIO(unlock(data)))
    return reader


def unlock(data: bytes) -> bytes:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    pdf = pdfium.PdfDocument(data)
    try:
        out = io.BytesIO()
        pdf.save(out, flags=raw.FPDF_REMOVE_SECURITY)
        return out.getvalue()
    finally:
        pdf.close()


def _get(obj, key):
    from pypdf.generic import DictionaryObject

    obj = obj.get_object() if obj is not None else None
    if not isinstance(obj, DictionaryObject) or key not in obj:
        return None
    value = obj[key]
    return value.get_object() if value is not None else None


def _outline(reader) -> Iterator[str]:
    todo, seen = [_get(_get(reader.trailer, "/Root"), "/Outlines")], set()
    while todo:
        node = todo.pop()
        if node is None or id(node) in seen:
            continue
        seen.add(id(node))
        if _get(node, "/Title") is not None:
            yield str(_get(node, "/Title"))
        todo += [_get(node, "/Next"), _get(node, "/First")]


def _fields(reader) -> Iterator:
    todo, seen = list(_get(_get(_get(reader.trailer, "/Root"), "/AcroForm"), "/Fields") or []), set()
    while todo:
        f = todo.pop(0).get_object()
        if f is None or id(f) in seen:
            continue
        seen.add(id(f))
        yield f
        todo += list(_get(f, "/Kids") or [])


def _images(resources, seen: set[int], depth: int = 0) -> int:
    n = 0
    for x in (_get(resources, "/XObject") or {}).values():
        x = x.get_object()
        if x is None or id(x) in seen:
            continue
        seen.add(id(x))
        if x.get("/Subtype") == "/Image":
            n += 1
        elif depth < 5:
            n += _images(_get(x, "/Resources"), seen, depth + 1)
    return n


def read_hidden(path: Path, seen: set[str]) -> tuple[list[tuple[str, str]], list[str], list[str]]:
    """(blokker, skjult innhold, ikke kontrollert) for det som ikke står på sidene."""
    blocks: list[tuple[str, str]] = []
    notes: list[str] = []
    unchecked: list[str] = []

    def add(where: str, text) -> None:
        for line in re.split(r"[\r\n]+", str(text)):
            if line.strip() and line.strip() not in seen:
                seen.add(line.strip())
                blocks.append((where, line.strip()))

    try:
        reader = _reader(path)
        for title in _outline(reader):
            add(msg("Bokmerke"), title)
        comments = attached = images = 0
        used: set[int] = set()
        for i, page in enumerate(reader.pages, 1):
            images += _images(_get(page, "/Resources"), used)
            for a in _get(page, "/Annots") or []:
                a = a.get_object()
                kind = _get(a, "/Subtype")
                if kind == "/FileAttachment":
                    attached += 1
                elif kind not in ("/Widget", "/Link", "/Popup", None) and _get(a, "/Contents"):
                    comments += 1
                if _get(a, "/Contents"):
                    add(msg("Side {n}, merknad", n=i), _get(a, "/Contents"))
        fields = 0
        for f in _fields(reader):
            value = _get(f, "/V")
            if isinstance(value, str) and value.strip() and not value.startswith("/"):
                fields += 1
                add(msg("Skjemafelt"), value)
        names = _get(_get(_get(reader.trailer, "/Root"), "/Names"), "/EmbeddedFiles")
        attached += len(_get(names, "/Names") or []) // 2 + (1 if _get(names, "/Kids") else 0)
        if comments:
            notes.append(plural(comments, "{n} merknad", "{n} merknader"))
        if fields:
            notes.append(plural(fields, "{n} utfylt skjemafelt", "{n} utfylte skjemafelt"))
        if attached:
            unchecked.append(msg("vedlegg i PDF-en"))
        if images:
            unchecked.append(plural(images, "{n} bilde", "{n} bilder"))
    except Exception:
        unchecked.append(msg("bokmerker, merknader og skjemafelt (kunne ikke leses)"))
    return blocks, notes, unchecked


# ------------------------------------------------------------------ sladding
_ROOT_REMOVE = ("/Metadata", "/PieceInfo", "/AF", "/AA", "/Perms", "/DSS", "/Collection", "/SpiderInfo", "/Threads")
_PAGE_REMOVE = ("/Metadata", "/PieceInfo", "/AF", "/AA", "/Thumb", "/LastModified", "/B")


def _text_strings(obj) -> Iterator[tuple]:
    """(beholder, nøkkel, verdi) for alle tekststrenger direkte i ordboken eller listen."""
    from pypdf.generic import (
        ArrayObject,
        ByteStringObject,
        DictionaryObject,
        TextStringObject,
    )

    stack = [obj]
    while stack:
        o = stack.pop()
        items = o.items() if isinstance(o, DictionaryObject) else enumerate(o) if isinstance(o, ArrayObject) else ()
        for key, value in list(items):
            if isinstance(value, TextStringObject | ByteStringObject):
                yield o, key, value
            elif isinstance(value, DictionaryObject | ArrayObject):
                stack.append(value)


def _as_text(value) -> str:
    return value.decode("latin-1") if isinstance(value, bytes) else str(value)


def _find(text: str, targets: list[Target], loose: list[Target]) -> bool:
    return bool(hits(text, targets)) or any(loose_rx(t.text, t.category).search(text) for t in loose)


def clean(data: bytes, targets: list[Target], image_pages: set[int]) -> tuple[bytes, int, list[str]]:
    """Rydder i PDF-en etter at teksten på sidene er sladdet. ``image_pages`` er sider som er gjort om
    til ett bilde; ressurser den gamle siden brukte, fjernes. Gir (ny fil, antall erstatninger, varsler)."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (
        BooleanObject,
        DictionaryObject,
        NameObject,
        StreamObject,
        TextStringObject,
    )

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    warnings: list[str] = []
    n = 0
    root = writer._root_object
    loose = [t for t in targets if t.distinctive and any(c.isalpha() for c in t.text)]
    for key in _ROOT_REMOVE:
        root.pop(NameObject(key), None)
    names = _get(root, "/Names")
    attached = False
    if names is not None:
        attached = "/EmbeddedFiles" in names
        for key in ("/EmbeddedFiles", "/JavaScript"):
            names.pop(NameObject(key), None)
    if _get(_get(root, "/OpenAction"), "/S") in ("/JavaScript", "/Launch"):
        root.pop(NameObject("/OpenAction"), None)
    form = _get(root, "/AcroForm")
    if form is not None:
        form.pop(NameObject("/XFA"), None)

    for i, page in enumerate(writer.pages):
        for key in _PAGE_REMOVE:
            page.pop(NameObject(key), None)
        if i in image_pages:
            _only_used_resources(page)
        annots = _get(page, "/Annots")
        for a in list(annots or []):
            o = a.get_object()
            if _get(o, "/Subtype") == "/FileAttachment":
                attached = True
                annots.remove(a)
            elif _get(o, "/Subtype") not in ("/Widget", "/Link"):
                o.pop(NameObject("/T"), None)  # hvem som skrev merknaden
                o.pop(NameObject("/RC"), None)  # samme tekst med formatering
    if attached:
        warnings.append(msg("Vedlegg i PDF-en er fjernet fordi de ikke er kontrollert."))

    for obj in list(writer._objects):
        if obj is None:
            continue
        if isinstance(obj, DictionaryObject):
            for key in ("/Metadata", "/PieceInfo"):
                obj.pop(NameObject(key), None)
            if obj.get("/FT") == "/Sig":  # signaturen gjelder originalen, og har navn og sertifikat
                obj.pop(NameObject("/V"), None)
        changed = False
        for box, key, value in _text_strings(obj):
            text = _as_text(value)
            if key in ("/URI", "/F", "/UF"):
                if _LOCAL_PATH.match(text) or _find(text, targets, loose) or any(t.text.casefold() in text.casefold() for t in targets):
                    box[NameObject(key)] = TextStringObject("about:blank")
                    n += 1
                continue
            new, k = replace_all(text, targets)
            if k and isinstance(key, str):
                box[NameObject(key)] = TextStringObject(new)
            elif k:
                box[key] = TextStringObject(new)
            changed |= bool(k)
            n += k
        if changed and isinstance(obj, DictionaryObject) and obj.get("/Subtype") in ("/FreeText", "/Widget"):
            obj.pop(NameObject("/AP"), None)  # ferdig tegnet utseende med den gamle teksten
        elif changed and "/Kids" in obj and "/FT" in obj:
            for kid in obj["/Kids"]:
                kid.get_object().pop(NameObject("/AP"), None)
        if changed and form is not None:
            form[NameObject("/NeedAppearances")] = BooleanObject(True)
        if isinstance(obj, StreamObject) and obj.get("/Subtype") != "/Image":
            n += _clean_marked_text(obj, targets)
    writer.metadata = None

    first = io.BytesIO()
    writer.write(first)
    # Bare objekter som er i bruk, blir med når filen bygges på nytt.
    final = PdfWriter(clone_from=PdfReader(io.BytesIO(first.getvalue())))
    final.metadata = None
    out = io.BytesIO()
    final.write(out)
    return out.getvalue(), n, warnings


def _stream_data(obj) -> bytes:
    try:
        return obj.get_data()[:_MAX_CONTENT]
    except Exception:
        return b""


def _decode_literal(raw: bytes) -> str:
    if raw[:1] == b"<":
        digits = re.sub(rb"\s", b"", raw[1:-1])
        data = bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode("ascii"))
    else:
        data = re.sub(rb"\\([0-7]{1,3})", lambda m: bytes([int(m.group(1), 8) & 255]), raw[1:-1])
        data = re.sub(rb"\\([^0-7])", rb"\1", data)
    return data[2:].decode("utf-16-be", "ignore") if data[:2] == b"\xfe\xff" else data.decode("latin-1")


def _clean_marked_text(obj, targets: list[Target]) -> int:
    """Tekst for skjermlesere kan ligge ved siden av den synlige teksten i sideinnholdet."""
    data = _stream_data(obj)
    if b"/ActualText" not in data and b"/Alt" not in data:
        return 0
    n = 0

    def swap(m: re.Match) -> bytes:
        nonlocal n
        if hits(_decode_literal(m.group(1)), targets):
            n += 1
            return b"/ActualText ()"
        return m.group(0)

    new = _ACTUAL_TEXT.sub(swap, data)
    if n:
        obj.set_data(new)
    return n


def _only_used_resources(page) -> None:
    from pypdf.generic import DictionaryObject, NameObject

    content = page.get_contents()
    data = content.get_data() if content is not None else b""
    used = {"/" + m.decode("latin-1") for m in re.findall(rb"/([^\s/<>\[\]()]+)\s+Do\b", data)}
    old = _get(page, "/Resources")
    images = _get(old, "/XObject") or {}
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/XObject"): DictionaryObject({NameObject(k): v for k, v in images.items() if k in used})})
    for key in ("/StructParents", "/Group"):
        page.pop(NameObject(key), None)


# ------------------------------------------------------------------ kontroll
def residue(data: bytes, targets: list[Target]) -> dict[str, list[str]]:
    """{tekst: [plassering]} for mål som finnes i objektene i filen."""
    from pypdf import PdfReader
    from pypdf.generic import StreamObject

    out: dict[str, list[str]] = {}
    reader = PdfReader(io.BytesIO(data))
    special = [t for t in targets if t.distinctive]
    if data.count(b"%%EOF") > 1 and data.rstrip().count(b"startxref") > 1:
        out[msg("(tidligere versjon av dokumentet)")] = [msg("PDF-filen")]
    for ids in list(reader.xref.values()) + [reader.xref_objStm]:
        for idnum in list(ids):
            from pypdf.generic import IndirectObject

            obj = reader.get_object(IndirectObject(idnum, 0, reader))
            if obj is None:
                continue
            for _box, _key, value in _text_strings(obj):
                for t in hits(_as_text(value), targets):
                    out.setdefault(t.text, []).append(msg("egenskaper, bokmerker, merknader eller skjemafelt"))
            if isinstance(obj, StreamObject) and obj.get("/Subtype") != "/Image":
                body = _stream_data(obj)
                for t in special:
                    raw = t.text.casefold()
                    if any(raw in body.decode(enc, "ignore").casefold() for enc in ("latin-1", "utf-8")):
                        out.setdefault(t.text, []).append(msg("sideinnhold eller metadata"))
    return out
