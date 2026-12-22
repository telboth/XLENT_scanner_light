"""Word, Excel og PowerPoint lest og sladdet som det de er: ZIP-filer med XML-deler.

Bibliotekene for Office viser det en leser ser. En kopi som skal deles, må også være ren i
det leseren ikke ser: kommentarer, slettet tekst, skjulte ark, egenskaper, arbeidsbøker bak
diagrammer og så videre. Her går vi derfor gjennom alle delene i filen.

Tre behandlinger:
- Fjernes: opplysninger om hvem som har laget filen (egenskaper, forfattere av kommentarer og
  endringer, lokale filstier, miniatyrbilde, skrivere), slettet tekst, egendefinert XML og
  innebygde filer som ikke kan leses.
- Sladdes som annen tekst: alt som er skrevet av noen, uansett hvor i filen det står.
- Meldes: bilder og andre data programmet ikke kan lese.

Følsomhetsetiketter fra Microsoft Purview røres ikke.
"""
from __future__ import annotations

import copy
import io
import posixpath
import re
import struct
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import unquote

from lxml import etree

from xlent_scanner_light.i18n import msg, plural, tr
from xlent_scanner_light.match import (
    Segment,
    Target,
    hits,
    loose_rx,
    replace_all,
    replace_segments,
    safe_name,
)

FORMATS = ("docx", "xlsx", "pptx")
MAX_DEPTH = 3
MAX_UNPACKED = 1024 * 1024 * 1024

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".emf", ".wmf", ".wdp", ".jfif", ".webp", ".ico")
_FONT_EXT = (".odttf", ".fntdata", ".ttf")
_LOCAL_PATH = re.compile(r"^(?:file:|[A-Za-z]:[\\/]|\\\\)", re.IGNORECASE)
_LOCAL_PATH_IN_TEXT = re.compile(r"(?:file:/{2,3})?(?:[A-Za-z]:\\|\\\\)[^\"<>|\r\n]+")

# Felt i attributter der noen har skrevet fri tekst. Andre attributter er tekniske, og en
# erstatning der kan ødelegge filen (et prosjekt som heter «Normal», et beløp lik en bredde).
_FREE_ATTRS = {
    "descr", "title", "tooltip", "alt", "prompt", "promptTitle", "error", "errorTitle", "instr", "displayText",
    "description", "comment", "sourceFile", "connection", "display", "caption", "string", "link", "macro",
    "altText", "altTextSummary", "statusText", "help", "url",
}
_FREE_VAL = {"alias", "tag", "tblCaption", "tblDescription", "docVar", "statusText", "helpText", "default", "filter",
             "customFilter", "listItem", "listEntry", "sheetName"}
_FREE_NAME = {"cNvPr", "docPr", "section", "custShow", "docVar", "cSld", "scenario", "protectedRange", "connection",
              "customWorkbookView", "bookmarkStart", "oleSize", "queryTable", "dbPr"}
_FORMULA_TAGS = {"f", "formula", "formula1", "formula2", "calculatedColumnFormula", "totalsRowFormula", "definedName"}
_DELETED = {"del", "moveFrom"}


def _local(el) -> str:
    tag = el.tag
    return tag.rpartition("}")[2] if isinstance(tag, str) else ""


def _ns(el) -> str:
    tag = el.tag
    return tag[: tag.find("}") + 1] or "{}" if isinstance(tag, str) else ""


def _ancestor(el, *tags):
    return next(el.iterancestors(*tags), None)


def _drop(el) -> None:
    """Fjerner elementet, men beholder teksten etter det (viktig bare for blandet innhold)."""
    parent = el.getparent()
    if parent is None:
        return
    if el.tail and el.tail.strip():
        prev = el.getprevious()
        if prev is not None:
            prev.tail = (prev.tail or "") + el.tail
        else:
            parent.text = (parent.text or "") + el.tail
    parent.remove(el)


class Package:
    """En Office-fil i minnet. Bare deler som er endret, skrives på nytt."""

    def __init__(self, data: bytes):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValueError(msg("Filen er for stor utpakket."))
            self.parts = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
        self._trees: dict[str, etree._Element | None] = {}
        self.unparsed: list[str] = []

    # ---------------------------------------------------------- deler
    def is_xml(self, name: str) -> bool:
        return name.lower().endswith((".xml", ".rels", ".vml", ".svg"))

    def tree(self, name: str):
        if name not in self._trees:
            root = None
            if name in self.parts and self.is_xml(name):
                parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True,
                                         recover=name.lower().endswith(".vml"))
                try:
                    root = etree.fromstring(self.parts[name], parser)
                except etree.XMLSyntaxError:
                    self.unparsed.append(name)
            self._trees[name] = root
        return self._trees[name]

    def xml_parts(self) -> Iterator[tuple[str, etree._Element]]:
        for name in list(self.parts):
            if self.is_xml(name) and name != "[Content_Types].xml" and not name.endswith(".rels"):
                root = self.tree(name)
                if root is not None:
                    yield name, root

    def save(self) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in self.parts.items():
                root = self._trees.get(name)
                if root is not None:
                    data = etree.tostring(root.getroottree(), xml_declaration=True, encoding="UTF-8", standalone=True)
                # Fast tidspunkt: ZIP-filen skal ikke fortelle når hver del ble laget.
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                z.writestr(info, data, zipfile.ZIP_DEFLATED)
        return out.getvalue()

    # ---------------------------------------------------------- relasjoner
    @staticmethod
    def rels_name(owner: str) -> str:
        folder, base = posixpath.split(owner)
        return posixpath.join(folder, "_rels", base + ".rels")

    @staticmethod
    def owner_of(rels: str) -> str:
        folder, base = posixpath.split(rels)
        return posixpath.join(posixpath.dirname(folder), base[: -len(".rels")])

    def rels(self, owner: str) -> list:
        root = self.tree(self.rels_name(owner))
        return [] if root is None else list(root.iter(_REL + "Relationship"))

    def all_rels(self) -> Iterator[tuple[str, etree._Element]]:
        for name in list(self.parts):
            if name.endswith(".rels"):
                owner = self.owner_of(name)
                for rel in self.rels(owner):
                    yield owner, rel

    @staticmethod
    def resolve(owner: str, rel) -> str | None:
        """Navnet på delen relasjonen peker på, eller None for eksterne mål."""
        if rel.get("TargetMode") == "External":
            return None
        target = unquote(rel.get("Target", ""))
        return posixpath.normpath(posixpath.join("/", posixpath.dirname(owner), target)).lstrip("/")

    def related(self, owner: str, rid: str | None) -> str | None:
        return next((self.resolve(owner, r) for r in self.rels(owner) if r.get("Id") == rid), None)

    def remove(self, name: str) -> list[tuple[str, str]]:
        """Fjerner en del, relasjonene til den og innholdstypen. Gir (eier, relasjons-id) for
        hver relasjon, så eieren kan rydde i egen XML."""
        refs = []
        self.parts.pop(name, None)
        self._trees.pop(name, None)
        own_rels = self.rels_name(name)
        self.parts.pop(own_rels, None)
        self._trees.pop(own_rels, None)
        for owner, rel in list(self.all_rels()):
            if self.resolve(owner, rel) == name:
                refs.append((owner, rel.get("Id")))
                rel.getparent().remove(rel)
        types = self.tree("[Content_Types].xml")
        if types is not None:
            for o in list(types):
                if o.get("PartName", "").lstrip("/") == name:
                    types.remove(o)
        return refs


# ------------------------------------------------------------------ tekst i XML
_CONTAINERS = {_W + "p", _A + "p", _S + "si", _S + "is", _S + "text"}
_VIRTUAL = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-", "softHyphen": ""}


def _is_numeric_value(el) -> bool:
    """Tallverdier i celler og diagrammer. De er ikke tekst, og håndteres for seg."""
    name = _local(el)
    parent = el.getparent()
    if name != "v" or parent is None:
        return False
    if _local(parent) in ("c", "cell"):  # celle i ark eller i mellomlageret for eksterne koblinger
        return parent.get("t") != "str"
    return _local(parent) == "pt" and _ancestor(el, "{*}numCache", "{*}numLit") is not None


def text_groups(root) -> Iterator[tuple[str, list[Segment], etree._Element]]:
    """All tekst i en XML-del, gruppert slik at et ord som er delt i flere biter kan leses samlet.
    Gir (slag, segmenter, element) der slag er "text", "deleted", "field" eller "formula"."""
    groups: dict[tuple, list[Segment]] = {}
    first: dict[tuple, etree._Element] = {}

    def setter(el):
        def write(value: str) -> None:
            el.text = value
            if value != value.strip() and _ns(el) in (_W, _S):
                el.set(_XML_SPACE, "preserve")
        return write

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        name = _local(el)
        if name in ("c", "row") and _ns(el) == _S:  # det meste i et stort regneark
            continue
        text = el.text or ""
        leaf = bool(text.strip()) or (text and name in ("t", "delText", "instrText", "delInstrText"))
        virtual = name in _VIRTUAL and _ns(el) in (_W, _A)
        if not leaf and not virtual:
            continue
        if leaf and (_is_numeric_value(el) or _ancestor(el, _S + "rPh") is not None):
            continue
        kind = "text"
        if name in ("instrText", "delInstrText"):
            kind = "field"
        elif name == "delText" or _ancestor(el, _W + "del", _W + "moveFrom") is not None:
            kind = "deleted"
        elif name in _FORMULA_TAGS and _ancestor(el, *_CONTAINERS) is None:
            kind = "formula"
        box = _ancestor(el, *_CONTAINERS)
        if virtual and box is None:
            continue
        # Elementet selv, ikke id(): lxml lager det på nytt når ingen holder på det, og da kan to ulike
        # elementer få samme id. Tekster som ikke hører sammen, ble da limt sammen til én.
        key = (box if box is not None else el, kind)
        first.setdefault(key, el)
        groups.setdefault(key, []).append(Segment(_VIRTUAL[name]) if virtual else Segment(text, setter(el)))
    for key, segments in groups.items():
        if any(s.write for s in segments):
            yield key[1], segments, first[key]


def _free_attrs(el) -> Iterator[str]:
    """Navnene på attributtene i elementet som inneholder fri tekst."""
    if not el.attrib:
        return
    tag = _local(el)
    if tag in ("c", "row"):
        return
    for key in el.attrib:
        a = key.rpartition("}")[2]
        if (a in _FREE_ATTRS or (a == "val" and tag in _FREE_VAL) or (a == "name" and tag in _FREE_NAME)
                or (a == "val" and tag == "name" and _local(el.getparent()) == "ffData")  # ikke navn på stiler
                or (a == "value" and tag == "listItem") or (a == "text" and tag == "cfRule")
                or (a == "v" and tag == "s" and _ns(el) == _S)):
            yield key


# ------------------------------------------------------------------ lesing
@dataclass
class Hidden:
    """Tekst som ikke leses av den vanlige lesingen, og det brukeren bør vite om filen."""

    blocks: list[tuple[str, str]] = field(default_factory=list)  # (plassering, tekst)
    notes: list[str] = field(default_factory=list)  # skjult innhold
    unchecked: list[str] = field(default_factory=list)  # innhold programmet ikke kan lese


_PART_LABELS = (("threadedcomment", "Kommentar"), ("comment", "Kommentar"), ("footnotes", "Fotnote"), ("endnotes", "Sluttnote"),
                ("header", "Topptekst"), ("footer", "Bunntekst"), ("glossary", "Byggekloss"), ("notesslide", "Talenotat, lysbilde"),
                ("slidemaster", "Lysbildemal"), ("slidelayout", "Lysbildeoppsett"), ("notesmaster", "Notatmal"),
                ("handoutmaster", "Utdelingsark"), ("slides/slide", "Lysbilde {n}, annen tekst"), ("diagrams/", "SmartArt"),
                ("externallink", "Ekstern kobling"), ("pivotcache", "Pivotdata"), ("tables/", "Tabell"),
                ("drawing", "Tegning"), ("charts/", "Diagram"), ("worksheets/", "Ark {n}, annen tekst"),
                ("workbook", "Arbeidsbok"), ("settings", "Dokumentvariabel"))


def _part_label(name: str, el=None) -> str:
    base = posixpath.basename(name)
    number = "".join(c for c in base.rpartition(".")[0] if c.isdigit())
    for key, label in _PART_LABELS:
        if key in name.lower():
            if el is not None and key not in ("comment", "threadedcomment") and _ancestor(el, "{*}txbxContent") is not None:
                return msg("Tekstboks")
            return msg(label, n=number) if "{n}" in label else msg(label)
    if el is not None and _ancestor(el, "{*}txbxContent") is not None:
        return msg("Tekstboks")
    return msg("Annen tekst")


_SKIP_READ = re.compile(r"^(?:docProps/|customXml/|_rels/|docMetadata/)|/theme/|/fontTable\.xml$|/styles\.xml$|/numbering\.xml$"
                        r"|/webSettings\.xml$|/people\.xml$|/persons/|/commentAuthors\.xml$|/authors\.xml$|/tableStyles\.xml$"
                        r"|/presProps\.xml$|/viewProps\.xml$|/calcChain\.xml$|/sharedStrings\.xml$|/colors\d*\.xml$|/style\d*\.xml$"
                        r"|/metadata\.xml$|/activeX/|/printerSettings/|/ctrlProps/")
_STRING = re.compile(r'"((?:[^"]|"")*)"')
_HEADER_CODE = re.compile(r'(&"[^"]*"|&\d+|&K[0-9A-Fa-f]{6}|&K\d\d[+-]\d{3}|&[A-Za-z&])')
_READ_ATTRS = {"descr", "title", "alt", "prompt", "promptTitle", "error", "errorTitle", "string", "tooltip", "comment"}
_MAILTO = re.compile(r"(?:mailto|tel):([^\s\"?&]+)", re.IGNORECASE)


def _placeholder_prompt(name: str, el) -> bool:
    """«Klikk for å redigere tittelstil» og lignende i maler er ikke innhold."""
    if not re.search(r"/(?:slideMasters|slideLayouts|notesMasters|handoutMasters)/", name):
        return False
    shape = _ancestor(el, "{*}sp")
    ph = shape.find(".//{*}nvPr/{*}ph") if shape is not None else None
    return ph is not None and ph.get("type") not in ("ftr", "hdr", "dt")


def read_hidden(data: bytes, seen: set[str], depth: int = 0) -> Hidden:
    """Tekst i alle deler av filen som ikke alt er i ``seen`` (linjer den vanlige lesingen ga)."""
    from xlent_scanner_light.extract import extract_bytes

    out = Hidden()
    pkg = Package(data)
    deleted = 0

    def add(where: str, text: str) -> None:
        for line in re.split(r"[\n\x0b]", text):
            line = line.strip()
            if line and line not in seen:
                seen.add(line)
                out.blocks.append((where, line))

    for name, root in pkg.xml_parts():
        deleted += sum(1 for _ in root.iter(_W + "del", _W + "moveFrom") if _.find(".//" + _W + "r") is not None)
        if _SKIP_READ.search(name):
            continue
        for kind, segments, el in text_groups(root):
            text = "".join(s.text for s in segments)
            where = _part_label(name, el)
            tag = _local(el)
            if kind == "field":
                for m in _MAILTO.finditer(text):
                    add(msg("Lenke"), unquote(m.group(1)))
            elif kind == "formula":
                for m in _STRING.finditer(text):
                    for piece in (m.group(1).split(",") if tag == "formula1" else [m.group(1)]):
                        add(msg("Valgliste") if tag == "formula1" else msg("Formel"), piece.replace('""', '"'))
            elif _ancestor(el, _S + "headerFooter") is not None:
                for piece in _HEADER_CODE.split(text)[::2]:
                    add(msg("Topp- eller bunntekst i ark"), piece)
            elif kind == "deleted":
                add(msg("Slettet tekst (sporet endring)"), text)
            elif tag == "v" and "/worksheets/" in name:
                continue  # lest som celle
            elif not _placeholder_prompt(name, el) and re.search(r"[^\W\d_]{2}|\d{5}", text):
                add(where, text)
        for el in root.iter():
            for key, value in el.attrib.items() if _local(el) not in ("", "c", "row") else ():
                a = key.rpartition("}")[2]
                if a in _READ_ATTRS and _local(el) not in ("property",):
                    if a in ("descr", "alt"):
                        where = msg("Alternativ tekst")
                    else:
                        where = msg("Ledetekst") if a.startswith(("prompt", "error")) else _part_label(name)
                    add(where, value)
                elif _local(el) == "docVar" and a == "val":
                    add(msg("Dokumentvariabel"), value)
                elif _local(el) == "s" and a == "v" and "pivotCache" in name:
                    add(msg("Pivotdata"), value)
                elif _local(el) == "sheet" and a == "name" and name.endswith("workbook.xml"):
                    add(msg("Arkfane"), value)
    for _owner, rel in pkg.all_rels():
        m = _MAILTO.match(rel.get("Target", ""))
        if m and rel.get("TargetMode") == "External":
            add(msg("Lenke"), unquote(m.group(1)))

    # Innebygde Office-filer leses på samme måte. Andre innebygde filer kan ikke leses.
    unreadable = 0
    for name in embedded_parts(pkg):
        fmt = office_format(pkg.parts[name])
        if fmt and depth < MAX_DEPTH:
            try:
                inner = extract_bytes(pkg.parts[name], fmt, depth + 1)
            except Exception:
                unreadable += 1
                continue
            for b in inner.blocks:
                if b.text not in seen:
                    seen.add(b.text)
                    out.blocks.append((msg("Innebygd fil, {where}", where=b.location), b.text))
        else:
            unreadable += 1
    _notes(pkg, out, deleted, unreadable)
    return out


def _notes(pkg: Package, out: Hidden, deleted: int, unreadable: int) -> None:
    comments = sum(1 for name, root in pkg.xml_parts() if re.search(r"/(?:comments|modernComment)", name) or name.endswith("comments.xml")
                   for el in root.iter() if _local(el) in ("comment", "cm") and _ns(el) != _MC)
    if comments:
        out.notes.append(plural(comments, "{n} kommentar", "{n} kommentarer"))
    if deleted:
        out.notes.append(plural(deleted, "{n} sporet sletting der teksten fortsatt ligger i filen",
                                "{n} sporede slettinger der teksten fortsatt ligger i filen"))
    book = pkg.tree("xl/workbook.xml")
    if book is not None:
        names = [s.get("name", "") for s in book.iter(_S + "sheet") if s.get("state", "visible") != "visible"]
        if names:
            out.notes.append(plural(len(names), "{n} skjult ark", "{n} skjulte ark"))
        if any(el.get("hidden") in ("1", "true") for n, root in pkg.xml_parts() if n.startswith("xl/worksheets/")
               for el in root.iter(_S + "row", _S + "col")):
            out.notes.append(msg("skjulte rader eller kolonner"))
    slides = sum(1 for n, root in pkg.xml_parts() if re.match(r"ppt/slides/slide\d+\.xml$", n) and root.get("show") in ("0", "false"))
    if slides:
        out.notes.append(plural(slides, "{n} skjult lysbilde", "{n} skjulte lysbilder"))
    images = [n for n in pkg.parts if n.lower().endswith(_IMAGE_EXT) and not n.startswith("docProps/")]
    if images:
        out.unchecked.append(plural(len(images), "{n} bilde", "{n} bilder"))
    if unreadable:
        out.unchecked.append(plural(unreadable, "{n} innebygd fil", "{n} innebygde filer"))
    other = _other_binaries(pkg)
    if other:
        out.unchecked.append(plural(len(other), "{n} annen datadel (lyd, video, makro eller kontroll)",
                                    "{n} andre datadeler (lyd, video, makro eller kontroll)"))


def office_format(data: bytes) -> str | None:
    if data[:4] != b"PK\x03\x04":
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
    except zipfile.BadZipFile:
        return None
    return next((f for f, n in (("docx", "word/document.xml"), ("xlsx", "xl/workbook.xml"), ("pptx", "ppt/presentation.xml"))
                 if n in names), None)


def embedded_parts(pkg: Package) -> list[str]:
    return [n for n in pkg.parts if "/embeddings/" in n and not n.endswith(".rels")]


def _other_binaries(pkg: Package) -> list[str]:
    return [n for n in pkg.parts if not pkg.is_xml(n) and "/embeddings/" not in n and "/printerSettings/" not in n
            and not n.startswith("docProps/") and not n.lower().endswith(_IMAGE_EXT + _FONT_EXT)]


# ------------------------------------------------------------------ sladding
@dataclass
class Result:
    replaced: int = 0
    warnings: list[str] = field(default_factory=list)


def redact_package(data: bytes, fmt: str, targets: list[Target], depth: int = 0) -> tuple[bytes, Result]:
    pkg = Package(data)
    res = Result()
    authors = _authors(pkg)
    _remove_metadata(pkg)
    if fmt == "docx":
        _accept_deletions(pkg, res)
        _word_settings(pkg)
    elif fmt == "xlsx":
        _excel(pkg, data, targets, res)
    _embedded(pkg, targets, res, depth)
    _external_targets(pkg, targets, res)
    _anonymize_authors(pkg, authors)
    for _name, root in pkg.xml_parts():
        res.replaced += _redact_tree(root, targets)
    if fmt == "xlsx":
        _excel_unique_names(pkg, targets)
    for name in list(pkg.parts):
        if name.lower().endswith((".jpg", ".jpeg", ".jfif", ".png")):
            pkg.parts[name] = strip_image_metadata(pkg.parts[name])
    if pkg.unparsed:
        raise ValueError(msg("En del av filen kan ikke leses, så kopien kan ikke kontrolleres."))
    return pkg.save(), res


def _redact_tree(root, targets: list[Target]) -> int:
    n = 0
    for kind, segments, el in list(text_groups(root)):
        if kind == "formula" and _local(el) in _FORMULA_TAGS and _ns(el) != _W:
            new, k, ok = redact_formula(el.text or "", targets, {})
            if not ok and _ancestor(el, "{*}chart", "{*}chartSpace") is not None:
                new, k = safe_name(new, targets), k + 1  # et diagram i Word peker på et ark med navn i
            if k:
                el.text = new
            n += k
            continue
        if kind == "field":
            for s in segments:
                clean = _LOCAL_PATH_IN_TEXT.sub("fil", s.text)
                if s.write and clean != s.text:
                    s.text = clean
                    s.write(clean)
        if _ancestor(el, _S + "headerFooter") is not None:
            pieces = _HEADER_CODE.split(el.text or "")
            for i in range(0, len(pieces), 2):
                pieces[i], k = replace_all(pieces[i], targets)
                n += k
            el.text = "".join(pieces)
            continue
        n += replace_segments(segments, targets)
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for key in list(_free_attrs(el)):
            value = _LOCAL_PATH_IN_TEXT.sub("fil", el.get(key))
            new, k = replace_all(value, targets, loose=True)
            if new != el.get(key):
                el.set(key, new)
            n += k
    # Tall i diagrammer: punktet fjernes, siden en tekst ikke kan stå der et tall skal stå.
    for v in list(root.iter("{*}v")):
        if _is_numeric_value(v) and _local(v.getparent()) in ("pt", "cell") and hits(v.text or "", targets):
            _drop(v.getparent())
            n += 1
    return n


# ---------------------------------------------------------- opplysninger om hvem som laget filen
_KEEP_CORE = {"created", "modified", "revision", "language"}
_KEEP_APP = {"Application", "AppVersion", "DocSecurity"}


def _remove_metadata(pkg: Package) -> None:
    for owner, rel in list(pkg.all_rels()):
        kind = rel.get("Type", "").rsplit("/", 1)[-1]
        part = pkg.resolve(owner, rel)
        if part is None or part not in pkg.parts:
            continue
        if kind == "core-properties":
            root = pkg.tree(part)
            for el in list(root) if root is not None else []:
                if _local(el) not in _KEEP_CORE:
                    root.remove(el)
        elif kind == "extended-properties":
            root = pkg.tree(part)
            for el in list(root) if root is not None else []:
                if _local(el) not in _KEEP_APP:
                    root.remove(el)
        elif kind == "custom-properties":
            root = pkg.tree(part)
            for el in list(root) if root is not None else []:
                # Følsomhetsetiketten beholdes, men ikke hvem som satte den.
                if not el.get("name", "").startswith("MSIP_Label_") or el.get("name", "").endswith("_Owner"):
                    root.remove(el)
            if root is not None and not len(root):
                pkg.remove(part)
        elif kind == "thumbnail" or kind == "printerSettings" or part.startswith("customXml/") or kind in (
                "revisionHeaders", "revisionLog", "usernames"):
            for own, rid in pkg.remove(part):
                root = pkg.tree(own)
                for el in list(root.iter()) if root is not None else []:
                    if isinstance(el.tag, str) and el.get(_R + "id") == rid:
                        if kind == "printerSettings" and _local(el) == "pageSetup":
                            del el.attrib[_R + "id"]
                        else:
                            _drop(el)
    for name in [n for n in pkg.parts if n.startswith("customXml/")]:
        pkg.remove(name)
    for _name, root in pkg.xml_parts():
        # Et innholdsfelt som er koblet til egenskapene, ville blitt fylt ut på nytt av Word.
        for el in list(root.iter("{*}dataBinding")):
            _drop(el)
        for el in list(root.iter("{*}absPath")):  # mappen arbeidsboken sist lå i, med brukernavn
            wrap = _ancestor(el, _MC + "AlternateContent")
            _drop(wrap if wrap is not None else el)
        for el in root.iter("{*}fileSharing"):
            el.attrib.pop("userName", None)


def _authors(pkg: Package) -> dict[str, str]:
    """Alle navngitte forfattere av kommentarer og endringer, med et nøytralt navn til hver."""
    names: list[str] = []
    for name, root in pkg.xml_parts():
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            tag = _local(el)
            if tag == "author" and _ns(el) == _S and el.text:
                names.append(el.text)
            elif tag in ("cmAuthor", "author") and el.get("name"):
                names.append(el.get("name"))
            elif tag == "person" and el.get("displayName"):
                names.append(el.get("displayName"))
            else:
                names += [v for k, v in el.attrib.items() if k.rpartition("}")[2] == "author" and v]
    return {n: tr(msg("Forfatter {n}", n=i)) for i, n in enumerate(dict.fromkeys(names), 1)}


def _anonymize_authors(pkg: Package, authors: dict[str, str]) -> None:
    # Ett enkelt ord («Bruker», «Author») byttes bare ut når det står først, slik Excel skriver det.
    rx = [(re.compile(rf"(?<!\w){re.escape(a)}(?!\w)" if " " in a.strip() else rf"^{re.escape(a)}(?=:)"), new)
          for a, new in sorted(authors.items(), key=lambda x: -len(x[0])) if len(a) > 1]
    for name, root in pkg.xml_parts():
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            tag = _local(el)
            if tag == "author" and _ns(el) == _S and el.text:
                el.text = authors[el.text]
            new = ""
            for key in list(el.attrib):
                a = key.rpartition("}")[2]
                if a == "author" and el.get(key) or (tag in ("cmAuthor", "author") and a == "name") or (tag == "person" and a == "displayName"):
                    new = authors.get(el.get(key), tr(msg("Forfatter")))
                    el.set(key, new)
            if new:
                for key in list(el.attrib):
                    a = key.rpartition("}")[2]
                    if a == "initials":
                        el.set(key, "F")
                    elif a == "date" and _ns(el) == _W or a == "dateUtc":
                        del el.attrib[key]
                    elif a == "userId":
                        el.set(key, new)
                    elif a == "providerId":
                        el.set(key, "None")
            if tag == "presenceInfo":
                for key in list(el.attrib):
                    a = key.rpartition("}")[2]
                    el.set(key, "None" if a == "providerId" else authors.get(el.getparent().get(key.replace("userId", "author")), tr(msg("Forfatter"))))
        if "comment" in name.lower():  # «Kari Hansen:» først i merknaden, og @-omtaler
            for _kind, segments, _el in list(text_groups(root)):
                _replace_plain(segments, rx)


def _replace_plain(segments: list[Segment], rx: list[tuple[re.Pattern, str]]) -> None:
    for s in segments:
        if s.write is None:
            continue
        new = s.text
        for r, repl in rx:
            new = r.sub(repl, new)
        if new != s.text:
            s.text = new
            s.write(new)


# ---------------------------------------------------------- lenker og innebygde filer
def _external_targets(pkg: Package, targets: list[Target], res: Result) -> None:
    """Adresser utenfor filen. Inneholder en lenke et funn, erstattes hele adressen."""
    keys = [t.text.casefold() for t in targets]
    loose = [loose_rx(t.text, t.category) for t in targets if t.distinctive and any(c.isalpha() for c in t.text)]
    for owner, rel in list(pkg.all_rels()):
        if rel.get("TargetMode") != "External":
            continue
        url = unquote(rel.get("Target", ""))
        kind = rel.get("Type", "").rsplit("/", 1)[-1]
        if kind in ("attachedTemplate", "mailMergeSource", "mailMergeHeaderSource"):
            continue  # fjernes i _word_settings
        local = bool(_LOCAL_PATH.match(url))
        if local or any(k in url.casefold() for k in keys) or any(r.search(url) for r in loose):
            is_book = kind.lower().startswith("externallink") or "externalLinks/" in owner
            rel.set("Target", "ekstern-fil.xlsx" if is_book else "about:blank")
            res.replaced += 0 if local else 1


def _embedded(pkg: Package, targets: list[Target], res: Result, depth: int) -> None:
    removed = 0
    for name in embedded_parts(pkg):
        fmt = office_format(pkg.parts[name])
        if fmt and depth < MAX_DEPTH:
            pkg.parts[name], inner = redact_package(pkg.parts[name], fmt, targets, depth=depth + 1)
            res.replaced += inner.replaced
            removed += sum(1 for w in inner.warnings if w.startswith("Innebygde filer"))
            continue
        removed += 1
        for owner, rid in pkg.remove(name):
            _remove_object(pkg.tree(owner), rid)
    if removed:
        res.warnings.append(msg("Innebygde filer som ikke kan leses, er fjernet. Bildet av dem står igjen i dokumentet."))


def _remove_object(root, rid: str | None) -> None:
    if root is None:
        return
    for el in list(root.iter()):
        if not isinstance(el.tag, str) or rid not in (el.get(_R + "id"), el.get(_R + "embed")):
            continue
        tag = _local(el)
        if tag == "oleObj":  # PowerPoint: behold bildet av objektet
            frame = _ancestor(el, "{*}graphicFrame")
            if frame is None or frame.getparent() is None:
                continue
            pic = frame.find(".//{*}oleObj/{*}pic")
            if pic is not None:
                pic = copy.deepcopy(pic)
                old, new = frame.find(".//{*}cNvPr"), pic.find(".//{*}cNvPr")
                if old is not None and new is not None:
                    new.set("id", old.get("id"))
                frame.getparent().replace(frame, pic)
            else:
                _drop(frame)
        elif tag == "oleObject":  # Excel
            box = _ancestor(el, "{*}oleObjects")
            wrap = _ancestor(el, _MC + "AlternateContent")
            _drop(wrap if wrap is not None and wrap.getparent() is box else el)
            if box is not None and not len(box):
                _drop(box)
        elif tag in ("OLEObject", "externalData", "embed", "control"):
            _drop(el)


# ---------------------------------------------------------- Word
def _accept_deletions(pkg: Package, res: Result) -> None:
    """Slettet tekst med sporing ligger fortsatt i filen. I kopien er slettingene utført."""
    n = 0
    for _name, root in pkg.xml_parts():
        for el in list(root.iter(_W + "tr")):
            if el.find(f"{_W}trPr/{_W}del") is not None:
                table = _ancestor(el, _W + "tbl")
                _drop(el)
                n += 1
                if table is not None and table.find(_W + "tr") is None and table.getparent() is not None:
                    after = table.getnext()
                    if _local(table.getparent()) == "tc" and (after is None or _local(after) != "p"):
                        table.addprevious(etree.Element(_W + "p"))  # en celle må slutte med et avsnitt
                    _drop(table)
        for el in list(root.iter(_W + "del", _W + "moveFrom")):
            if el.getparent() is not None:
                n += el.find(".//" + _W + "r") is not None
                _drop(el)
        for el in list(root.iter(*(_W + t for t in ("moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd")))):
            _drop(el)
        for el in list(root.iter(_W + "moveTo")):
            el.tag = _W + "ins"
    if n:
        res.warnings.append(msg("Slettet tekst med sporing er fjernet fra kopien."))


def _word_settings(pkg: Package) -> None:
    for name, root in pkg.xml_parts():
        if name.endswith("settings.xml"):
            for el in list(root.iter(_W + "attachedTemplate", _W + "mailMerge")):
                _drop(el)
    for _owner, rel in list(pkg.all_rels()):
        if rel.get("Type", "").rsplit("/", 1)[-1] in ("attachedTemplate", "mailMergeSource", "mailMergeHeaderSource"):
            rel.getparent().remove(rel)


# ---------------------------------------------------------- Excel
_FORMULA_TOKEN = re.compile(r"""("(?:[^"]|"")*")|('(?:[^']|'')+'!)|([^\W\d][\w.]*!)""")


def redact_formula(text: str, targets: list[Target], sheets: dict[str, str]) -> tuple[str, int, bool]:
    """Sladder tekst i anførselstegn og bytter arknavn. Gir (ny formel, antall, trygg). Formelen er
    ikke trygg når et funn står igjen utenfor anførselstegn, f.eks. som tall eller kolonnenavn."""
    n = 0

    def swap(m: re.Match) -> str:
        nonlocal n
        if m.group(1):
            new, k = replace_all(m.group(1), targets)
            n += k
            return new
        ref = m.group(0)[:-1]
        plain = ref[1:-1].replace("''", "'") if m.group(2) else ref
        book, sep, tail = plain.rpartition("]")
        parts = [sheets.get(p, p) for p in tail.split(":")]
        if parts == tail.split(":"):
            return m.group(0)
        n += 1
        return "'" + (book + sep + ":".join(parts)).replace("'", "''") + "'!"

    out = _FORMULA_TOKEN.sub(swap, text)
    rest = _FORMULA_TOKEN.sub(lambda m: " " if m.group(1) or m.group(0) else "", out)
    return out, n, not hits(rest, targets) and not any(t.distinctive for t in hits(out, targets, loose=True))


def _set_text(cell, value: str) -> None:
    for child in list(cell):
        if _local(child) in ("f", "v", "is"):
            cell.remove(child)
    cell.set("t", "inlineStr")
    box = etree.Element(_S + "is")
    t = etree.SubElement(box, _S + "t")
    t.text = value
    t.set(_XML_SPACE, "preserve")
    cell.insert(0, box)


def _sheet_parts(pkg: Package) -> dict[str, str]:
    """{arknavn: del}"""
    book = pkg.tree("xl/workbook.xml")
    if book is None:
        return {}
    return {s.get("name"): pkg.related("xl/workbook.xml", s.get(_R + "id")) or "" for s in book.iter(_S + "sheet")}


def _excel(pkg: Package, data: bytes, targets: list[Target], res: Result) -> None:
    """Det som er særegent for regneark: tall og datoer som er funn, arknavn og formler."""
    from openpyxl import load_workbook

    parts = _sheet_parts(pkg)
    # Tall og datoer må leses på samme måte som ved skanningen, ellers finner vi dem ikke igjen.
    values: dict[str, dict[str, str]] = {}
    if any(c.isdigit() for t in targets for c in t.text):
        wb = load_workbook(io.BytesIO(data), data_only=True)
        for ws in wb.worksheets:
            cells = values.setdefault(parts.get(ws.title, ""), {})
            for cell in list(ws._cells.values()):  # bare celler som finnes, ikke hele rutenettet
                if cell.value is None or isinstance(cell.value, str | bool):
                    continue
                new, k = replace_all(str(cell.value), targets)
                if k:
                    cells[cell.coordinate] = new
                    res.replaced += k

    # Arknavn med funn. Klammer er ikke lov i arknavn.
    sheets: dict[str, str] = {}
    used = {n.casefold() for n in parts}
    for old in parts:
        base = safe_name(old, targets)[:27]
        if safe_name(old, targets) == old:
            continue
        new, i = base, 2
        while new.casefold() in used:
            new, i = f"{base} {i}", i + 1
        used.add(new.casefold())
        sheets[old] = new
        res.replaced += 1
    book = pkg.tree("xl/workbook.xml")
    for s in book.iter(_S + "sheet") if book is not None else ():
        s.set("name", sheets.get(s.get("name"), s.get("name")))

    # Navngitte områder der selve navnet er et funn, fjernes. Formler som bruker dem, blir verdier.
    lost: list[str] = []
    for dn in list(book.iter(_S + "definedName")) if book is not None else []:
        if hits(dn.get("name", ""), targets, loose=True):
            lost.append(dn.get("name"))
            _drop(dn)
    lost_rx = re.compile(r"(?<![\w.])(?:" + "|".join(map(re.escape, lost)) + r")(?![\w.])", re.IGNORECASE) if lost else None

    frozen = 0
    for name, root in pkg.xml_parts():
        if not name.startswith("xl/"):
            continue
        cells = {c.get("r"): c for c in root.iter(_S + "c")} if name in values else {}
        drop_shared: set[str] = set()
        for el in list(root.iter()):
            if not isinstance(el.tag, str) or _local(el) not in _FORMULA_TAGS or not el.text:
                continue
            new, k, ok = redact_formula(el.text, targets, sheets)
            ok = ok and not (lost_rx and lost_rx.search(new))
            parent = _local(el.getparent())
            if ok or (parent != "c" and _local(el) != "calculatedColumnFormula" and _local(el) != "definedName"):
                if k:
                    el.text = new
                    res.replaced += k
            else:
                if el.get("t") == "shared" and el.get("si"):
                    drop_shared.add(el.get("si"))
                _drop(el)  # den lagrede verdien står igjen i cellen
                frozen += parent == "c"
        for el in list(root.iter(_S + "f")) if drop_shared else []:
            if el.get("t") == "shared" and el.get("si") in drop_shared:
                _drop(el)
                frozen += 1
        for ref, text in values.get(name, {}).items():
            if ref in cells:
                _set_text(cells[ref], text)
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            if _local(el) == "worksheetSource" and el.get("sheet") in sheets:
                el.set("sheet", sheets[el.get("sheet")])
            elif _local(el) == "hyperlink" and el.get("location"):
                loc, _k, ok = redact_formula(el.get("location"), targets, sheets)
                el.set("location", loc if ok else "A1")
    if frozen:
        res.warnings.append(plural(
            frozen, "{n} formel viste til et funn og er erstattet med verdien.",
            "{n} formler viste til et funn og er erstattet med verdien."))
    if "xl/calcChain.xml" in pkg.parts:
        pkg.remove("xl/calcChain.xml")  # Excel lager den på nytt


def _excel_unique_names(pkg: Package, targets: list[Target]) -> None:
    """Kolonnenavn i tabeller og verdier i pivotdata må være ulike, ellers melder Excel om feil i filen."""

    def unique(new: str, used: set[str]) -> str:
        candidate, i = new, 2
        while candidate.casefold() in used:
            candidate, i = f"{new} {i}", i + 1
        used.add(candidate.casefold())
        return candidate

    from openpyxl.utils import get_column_letter, range_boundaries

    for owner, rel in list(pkg.all_rels()):
        part = pkg.resolve(owner, rel)
        if not rel.get("Type", "").endswith("/table") or pkg.tree(part or "") is None:
            continue
        table, sheet = pkg.tree(part), pkg.tree(owner)
        for key in ("name", "displayName"):
            if hits(table.get(key, ""), targets, loose=True):
                table.set(key, "Tabell_" + re.sub(r"\D", "", posixpath.basename(part)))
        columns = list(table.iter(_S + "tableColumn"))
        renamed = {i: replace_all(c.get("name", ""), targets)[0] for i, c in enumerate(columns)}
        used = {c.get("name", "").casefold() for i, c in enumerate(columns) if renamed[i] == c.get("name", "")}
        if len(used) == len(columns) or sheet is None:
            continue
        col0, row0, _c, _r = range_boundaries(table.get("ref"))
        cells = {c.get("r"): c for c in sheet.iter(_S + "c")}
        for i, c in enumerate(columns):
            if renamed[i] == c.get("name", ""):
                continue
            c.set("name", unique(renamed[i], used))
            cell = cells.get(f"{get_column_letter(col0 + i)}{row0}")
            if cell is not None and table.get("headerRowCount") != "0":
                _set_text(cell, c.get("name"))
    for name, root in pkg.xml_parts():
        if "pivotCacheDefinition" not in name:
            continue
        used: set[str] = set()
        for f in root.iter(_S + "cacheField"):
            f.set("name", unique(replace_all(f.get("name", ""), targets)[0], used))
        for shared in root.iter(_S + "sharedItems"):
            seen: set[str] = set()
            for item in shared.iter(_S + "s"):
                item.set("v", unique(item.get("v", ""), seen))
    for name, root in pkg.xml_parts():
        if "pivotCache" not in name:
            continue
        for item in list(root.iter(_S + "n", _S + "d")):
            if hits(item.get("v", ""), targets):
                item.tag = _S + "m"
                item.attrib.clear()
                shared = _ancestor(item, _S + "sharedItems")
                if shared is not None:
                    shared.set("containsBlank", "1")
        for shared in root.iter(_S + "sharedItems"):
            for key in ("minValue", "maxValue", "minDate", "maxDate"):
                if hits(shared.get(key, ""), targets):
                    del shared.attrib[key]


# ---------------------------------------------------------- bilder
def strip_image_metadata(data: bytes) -> bytes:
    """Fjerner fotograf, sted, programvare og kommentarer fra JPEG og PNG uten å røre selve bildet."""
    try:
        if data[:2] == b"\xff\xd8":
            return _strip_jpeg(data)
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return _strip_png(data)
    except (struct.error, IndexError):
        pass
    return data


def _strip_jpeg(data: bytes) -> bytes:
    out, i, orientation = bytearray(data[:2]), 2, 1
    while i + 4 <= len(data) and data[i] == 0xFF and data[i + 1] != 0xDA:
        marker = data[i + 1]
        if marker == 0xFF:  # fyllbyte
            i += 1
            continue
        size = struct.unpack(">H", data[i + 2:i + 4])[0]
        segment = data[i:i + 2 + size]
        if marker == 0xE1 and segment[4:10] == b"Exif\0\0":
            orientation = _orientation(segment[10:]) or orientation
        if marker not in (0xE1, 0xED, 0xFE):
            out += segment
        i += 2 + size
    if i + 4 > len(data) or data[i] != 0xFF:
        return data
    if orientation != 1:  # uten denne ville bildet blitt liggende på siden
        tiff = b"MM\0*\0\0\0\x08\0\x01" + struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0) + b"\0\0\0\0"
        exif = b"Exif\0\0" + tiff
        out[2:2] = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
    return bytes(out) + data[i:]


def _orientation(tiff: bytes) -> int | None:
    order = "<" if tiff[:2] == b"II" else ">"
    start = struct.unpack(order + "I", tiff[4:8])[0]
    for k in range(struct.unpack(order + "H", tiff[start:start + 2])[0]):
        entry = tiff[start + 2 + 12 * k:start + 14 + 12 * k]
        if struct.unpack(order + "H", entry[:2])[0] == 0x0112:
            return struct.unpack(order + "H", entry[8:10])[0]
    return None


def _strip_png(data: bytes) -> bytes:
    out, i = bytearray(data[:8]), 8
    while i + 8 <= len(data):
        size = struct.unpack(">I", data[i:i + 4])[0]
        if data[i + 4:i + 8] not in (b"tEXt", b"iTXt", b"zTXt", b"eXIf", b"tIME"):
            out += data[i:i + 12 + size]
        i += 12 + size
    return bytes(out)


# ------------------------------------------------------------------ kontroll
def residue(data: bytes, targets: list[Target], depth: int = 0) -> dict[str, list[str]]:
    """{tekst: [plassering]} for mål som fortsatt finnes et sted i filen, også der den vanlige
    lesingen ikke ser. Særpregede mål letes det etter overalt, også i tekniske felt."""
    out: dict[str, list[str]] = {}
    pkg = Package(data)
    special = [t for t in targets if t.distinctive]

    def note(found: list[Target], where: str) -> None:
        for t in found:
            out.setdefault(t.text, []).append(where)

    for name, root in pkg.xml_parts():
        for _kind, segments, el in text_groups(root):
            note(hits("".join(s.text for s in segments), targets), _part_label(name, el))
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            free = set(_free_attrs(el))
            for key, value in el.attrib.items():
                note(hits(value, targets if key in free else special, loose=True), _part_label(name))
    for name in pkg.parts:
        note(hits(name, special, loose=True), msg("navn på en del av filen"))
    for _owner, rel in pkg.all_rels():
        if rel.get("TargetMode") == "External":
            note(hits(unquote(rel.get("Target", "")), special, loose=True), msg("Lenkeadresse"))
    for name in embedded_parts(pkg):
        if office_format(pkg.parts[name]) and depth < MAX_DEPTH:
            for text, where in residue(pkg.parts[name], targets, depth + 1).items():
                out.setdefault(text, []).extend(msg("Innebygd fil, {where}", where=w) for w in where)
    return out
