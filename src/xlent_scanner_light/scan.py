"""Skanning av én fil, en mappe eller en ZIP-fil, med samlet resultat og risikonivå.

Alt leses lokalt. ZIP-filer pakkes ut i en midlertidig mappe som slettes etterpå;
stier i arkivet som peker ut av mappen («zip slip») avvises, og det er grenser for
antall filer og utpakket størrelse.

Kommandolinje:
  xlent-scanner-light-scan MAPPE|FIL|ZIP [--rapport FIL.html|.csv|.json ...]
      [--ikke-rekursiv] [--med-verdier] [--sladd-til MAPPE] [--bare-sikre]
"""
from __future__ import annotations

import dataclasses
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from xlent_scanner_light import APP_NAME, risk
from xlent_scanner_light.address import detect_addresses
from xlent_scanner_light.business import CATEGORIES as BUSINESS_CATEGORIES
from xlent_scanner_light.business import detect_business
from xlent_scanner_light.conduct import detect_conduct
from xlent_scanner_light.extract import (
    SUPPORTED_SUFFIXES,
    Block,
    Document,
    UnsupportedFormat,
    extract,
    unsupported,
)
from xlent_scanner_light.i18n import join, msg, text_of
from xlent_scanner_light.itinfo import detect_it
from xlent_scanner_light.medical import detect_medical
from xlent_scanner_light.names import detect_names
from xlent_scanner_light.patterns import CATEGORIES, detect_patterns
from xlent_scanner_light.personal import detect_personal
from xlent_scanner_light.settings import Settings
from xlent_scanner_light.special import detect_special

ZIP_SUFFIX = ".zip"
MAX_FILE_BYTES = 250 * 1024 * 1024
MAX_FILES = 10_000
ZIP_MAX_FILES = 2_000
ZIP_MAX_TOTAL_BYTES = 1024 * 1024 * 1024
ZIP_MAX_RATIO = 200  # utpakket/pakket per fil; høyere tyder på en «ZIP-bombe»

LABELS = {"person_name": "Navn", "blacklist": "Svarteliste", "address": "Adresse", "medical": "Helseopplysning", "birth_date": "Fødselsdato", "ethnicity": "Etnisitet", "religion": "Religion/livssyn", "political_opinion": "Politisk oppfatning", "trade_union": "Fagforening", "sexual_orientation": "Seksuell orientering", "education": "Utdanning", "criminal": "Straffbart forhold", "personnel": "Personalsak", "username": "Brukernavn", "server_name": "Servernavn", "file_path": "Filsti", **CATEGORIES, **BUSINESS_CATEGORIES}


@dataclass
class Finding:
    category: str  # intern nøkkel, f.eks. "person_name", "email", "blacklist"
    text: str
    level: str  # "sure" eller "possible"
    location: str
    block_index: int
    start: int
    end: int
    reason: str = ""
    score: float | None = None
    signals: list[tuple[str, float]] = field(default_factory=list)
    custom_label: str | None = None  # egendefinerte mønstre har eget navn ...
    custom_severity: str | None = None  # ... og egen alvorlighet

    @property
    def label(self) -> str:
        return self.custom_label or msg(LABELS.get(self.category, self.category))

    @property
    def severity(self) -> str:
        if self.custom_severity:
            return self.custom_severity
        return risk.severity(self.category, self.level)


# ------------------------------------------------------------------ linjer brutt midt i avsnitt
@dataclass
class _Piece:
    start: int  # i den sammenslåtte teksten
    end: int
    block: int  # blokken i originalen
    offset: int  # der biten starter i blokken


def join_wrapped_lines(doc: Document) -> tuple[Document, list[list[_Piece]]]:
    """Slår sammen linjer som er brutt midt i et avsnitt (PDF, e-post og tekst med faste linjeskift),
    slik at et navn, et nummer eller en setning som fortsetter på neste linje, leses i ett.
    Orddeling («Elbo-» + «th») tas bort; bindestrek foran stor bokstav («Rentch-» + «Smith») beholdes.
    Returnerer det sammenslåtte dokumentet og hvor hver bit kommer fra."""
    blocks: list[Block] = []
    pieces: list[list[_Piece]] = []
    i = 0
    while i < len(doc.blocks):
        b = doc.blocks[i]
        text, parts = b.text, [_Piece(0, len(b.text), i, 0)]
        while doc.blocks[i].joins_next and i + 1 < len(doc.blocks) and not doc.blocks[i + 1].hidden \
                and doc.blocks[i + 1].kind == b.kind:
            nxt = doc.blocks[i + 1].text
            if re.search(r"[^\W\d_]-$", text) and nxt[:1].islower():
                text = text[:-1]  # orddeling
                parts[-1].end -= 1
                sep = ""
            elif text.endswith(("-", "/")):
                sep = ""
            else:
                sep = " "
            text += sep
            parts.append(_Piece(len(text), len(text) + len(nxt), i + 1, 0))
            text += nxt
            i += 1
        if len(parts) == 1:
            blocks.append(b)
        else:
            blocks.append(dataclasses.replace(b, text=text, joins_next=False))
        pieces.append(parts)
        i += 1
    return Document(doc.path, doc.format, blocks, doc.status, doc.warnings), pieces


def find_all(doc: Document, settings: Settings | None = None) -> list[Finding]:
    """Alle funn i dokumentet: navn, mønstre og svarteliste, uten hvitelistede treff.
    Linjer som er brutt midt i et avsnitt, leses i ett. Et funn som går over et linjeskift,
    deles i én bit per linje, slik at hver bit kan vises og sladdes der den står."""
    if not any(b.joins_next for b in doc.blocks):
        return _find_all(doc, settings)
    joined, pieces = join_wrapped_lines(doc)
    out: list[Finding] = []
    for f in _find_all(joined, settings):
        for p in pieces[f.block_index]:
            s, e = max(f.start, p.start), min(f.end, p.end)
            if s >= e:
                continue
            orig = doc.blocks[p.block]
            bs, be = p.offset + s - p.start, p.offset + e - p.start
            raw = orig.text[bs:be]
            lead = len(raw) - len(raw.lstrip(" -"))
            part = raw.strip(" -")
            if not part:
                continue
            bs += lead
            out.append(dataclasses.replace(f, text=part, block_index=p.block, start=bs, end=bs + len(part),
                                           location=orig.location))
    out.sort(key=lambda f: (f.block_index, f.start, -f.end))
    return out


def _find_all(doc: Document, settings: Settings | None = None) -> list[Finding]:
    settings = settings or Settings()
    out: list[Finding] = [
        Finding("person_name", f.text, f.level, f.location, f.block_index, f.start, f.end,
                score=f.score, signals=list(f.signals))
        for f in detect_names(doc)
    ]
    out += [
        Finding(p.category, p.text, p.level, p.location, p.block_index, p.start, p.end, reason=p.reason)
        for p in detect_patterns(doc)
    ]
    # Mønsterfunn (ID-numre, konto, e-post ...) går foran: et beløp eller en nettadresse som
    # overlapper et slikt funn, tas ikke med to ganger.
    taken: dict[int, list[tuple[int, int]]] = {}
    for f in out:
        if f.category != "person_name":
            taken.setdefault(f.block_index, []).append((f.start, f.end))

    def free(block: int, start: int, end: int) -> bool:
        return not any(start < e and s < end for s, e in taken.get(block, ()))

    for i, block in enumerate(doc.blocks):
        for start, end, text in settings.deny_matches(block.text):
            out.append(Finding("blacklist", text, "sure", block.location, i, start, end,
                               reason=msg("Står på svartelisten i innstillingene.")))
            taken.setdefault(i, []).append((start, end))
    for h in sorted(detect_business(doc, settings, settings.enabled_groups()),
                    key=lambda h: (not h.category.startswith("custom:"), h.category != "client")):
        if not free(h.block_index, h.start, h.end):
            continue
        taken.setdefault(h.block_index, []).append((h.start, h.end))
        out.append(Finding(h.category, h.text, h.level, h.location, h.block_index, h.start, h.end, reason=h.reason,
                           custom_label=h.label, custom_severity=h.severity))
    if "address" in settings.enabled_groups():
        person_blocks = {f.block_index for f in out if f.category == "person_name"}
        company_blocks = {f.block_index for f in out if f.category in ("company", "org_nr_no", "org_nr_se", "cvr_dk")}
        for a in detect_addresses(doc, person_blocks, company_blocks):
            if free(a.block_index, a.start, a.end):
                taken.setdefault(a.block_index, []).append((a.start, a.end))
                out.append(Finding("address", a.text, a.level, doc.blocks[a.block_index].location, a.block_index,
                                   a.start, a.end, reason=a.reason))
    if "medical" in settings.enabled_groups():
        person_blocks = {f.block_index for f in out if f.category == "person_name"}
        for m in detect_medical(doc, person_blocks):
            if free(m.block_index, m.start, m.end):
                taken.setdefault(m.block_index, []).append((m.start, m.end))
                out.append(Finding("medical", m.text, m.level, doc.blocks[m.block_index].location, m.block_index,
                                   m.start, m.end, reason=m.reason))
    groups = settings.enabled_groups() & {"birth_date", "ethnicity"}
    if groups:
        person_blocks = {f.block_index for f in out if f.category == "person_name"}
        for h in detect_personal(doc, person_blocks, groups):
            if free(h.block_index, h.start, h.end):
                taken.setdefault(h.block_index, []).append((h.start, h.end))
                out.append(Finding(h.category, h.text, h.level, doc.blocks[h.block_index].location, h.block_index,
                                   h.start, h.end, reason=h.reason))
    if "special" in settings.enabled_groups():
        name_spans: dict[int, list[tuple[int, int]]] = {}
        for f in out:
            if f.category == "person_name":
                name_spans.setdefault(f.block_index, []).append((f.start, f.end))
        for h in detect_special(doc, name_spans, settings.enabled_groups()):
            if free(h.block_index, h.start, h.end):
                taken.setdefault(h.block_index, []).append((h.start, h.end))
                out.append(Finding(h.category, h.text, h.level, doc.blocks[h.block_index].location, h.block_index,
                                   h.start, h.end, reason=h.reason))
    groups = settings.enabled_groups()
    if groups & {"education", "criminal", "hr"}:
        name_spans = {}
        for f in out:
            if f.category == "person_name":
                name_spans.setdefault(f.block_index, []).append((f.start, f.end))
        for h in detect_conduct(doc, name_spans, groups):
            if h.category == "salary":
                # «Kari tjener 720 000 kr» er allerede et beløp; nå vet vi at det er lønnen til en person.
                same = next((f for f in out if f.block_index == h.block_index and f.category == "amount"
                             and f.start < h.end and h.start < f.end), None)
                if same is not None:
                    same.category, same.level, same.reason = "salary", h.level, h.reason
                    continue
            if free(h.block_index, h.start, h.end):
                taken.setdefault(h.block_index, []).append((h.start, h.end))
                out.append(Finding(h.category, h.text, h.level, doc.blocks[h.block_index].location, h.block_index,
                                   h.start, h.end, reason=h.reason))
    if "it" in groups:
        for h in detect_it(doc):
            if free(h.block_index, h.start, h.end):
                taken.setdefault(h.block_index, []).append((h.start, h.end))
                out.append(Finding(h.category, h.text, h.level, doc.blocks[h.block_index].location, h.block_index,
                                   h.start, h.end, reason=h.reason))
    out = [f for f in out if not settings.is_allowed(f.text)]
    out.sort(key=lambda f: (f.block_index, f.start, -f.end))
    return out


# ------------------------------------------------------------------ resultater
@dataclass
class FileResult:
    path: str  # full sti på disk (for ZIP: i den midlertidige mappen)
    rel: str  # vises i rapporter, relativt til det som ble skannet
    size: int = 0
    format: str = ""
    status: str = "ok"  # "ok", "not_checked" (f.eks. skannet PDF uten tekst) eller "error"
    error: str = ""
    warnings: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def risk(self) -> str:
        if self.status == "error":
            return "gul"  # ukjent innhold: ikke grønt
        return risk.overall(f.severity for f in self.findings)

    def counts(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for f in self.findings:
            c[f.label] = c.get(f.label, 0) + 1
        return c


@dataclass
class Skipped:
    rel: str
    reason: str


@dataclass
class BatchResult:
    source: str  # det brukeren valgte (mappe, fil eller ZIP)
    root: str = ""  # full sti til det som ble skannet
    files: list[FileResult] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    started: float = field(default_factory=time.time)
    seconds: float = 0.0
    cancelled: bool = False

    @property
    def risk(self) -> str:
        return risk.overall(f.risk for f in self.files)

    def risk_counts(self) -> dict[str, int]:
        c = {lvl: 0 for lvl in risk.LEVELS}
        for f in self.files:
            c[f.risk] += 1
        return c


Progress = Callable[[int, int, str], None]


def scan_file(path: str | Path, rel: str | None = None, settings: Settings | None = None) -> FileResult:
    p = Path(path)
    res = FileResult(str(p), rel or p.name, format=p.suffix.lower().lstrip("."))
    started = time.monotonic()
    try:
        res.size = p.stat().st_size
        if res.size > MAX_FILE_BYTES:
            res.status, res.error = "error", msg("Filen er større enn {mb} MB.", mb=MAX_FILE_BYTES // 2**20)
            return res
        doc = extract(p)
        res.status, res.warnings = doc.status, list(doc.warnings)
        res.findings = find_all(doc, settings)
        res.warnings = list(doc.warnings)  # også meldinger om egne mønstre som ikke ble ferdige
    except Exception as exc:  # én ødelagt fil skal ikke stoppe en mappeskanning
        tb = traceback.extract_tb(exc.__traceback__)
        res.status = "error"
        if isinstance(exc, UnsupportedFormat):
            res.error = text_of(exc)
            return res
        res.error = msg("Kunne ikke lese filen ({error}).", error=type(exc).__name__)
        if tb:
            res.warnings.append(msg("Teknisk: {error} i {where}", error=type(exc).__name__,
                                    where=f"{Path(tb[-1].filename).name}:{tb[-1].lineno}"))
    finally:
        res.seconds = round(time.monotonic() - started, 3)
    return res


# ------------------------------------------------------------------ mapper og ZIP
# Sladdede kopier legges som standard i en undermappe «redacted». En markørfil i mappen gjør
# at en ny skanning av samme mappe hopper over kopiene.
REDACTED_DIR = "redacted"
REDACTED_MARKER = ".xlent-sladdet"


def default_redact_dir(batch: BatchResult) -> Path | None:
    """Foreslått mappe for sladdede kopier: «redacted» i den skannede mappen, eller
    «<navn>_redacted» ved siden av en skannet ZIP-fil eller enkeltfil."""
    if not batch.root:
        return None
    root = Path(batch.root)
    if root.is_dir():
        return root / REDACTED_DIR
    return root.parent / f"{root.stem}_{REDACTED_DIR}"


def mark_redacted_dir(path: Path) -> None:
    """Merker mappen med sladdede kopier, slik at en ny skanning hopper over den."""
    marker = path / REDACTED_MARKER
    if not marker.exists():
        try:
            marker.write_text(f"Sladdede kopier laget av {APP_NAME}. Hoppes over ved skanning.\n",
                              encoding="utf-8")
        except OSError:
            pass


def _free_path(path: Path) -> Path:
    """Overskriver aldri en eksisterende kopi: «a_sladdet.docx» blir «a_sladdet (2).docx»."""
    if not path.exists():
        return path
    n = 2
    while (candidate := path.with_name(f"{path.stem} ({n}){path.suffix}")).exists():
        n += 1
    return candidate


def _walk(root: Path, settings: Settings, recursive: bool, skipped: list[Skipped], prefix: str = ""):
    """Gir (sti, relativ sti) for filer som skal skannes, sortert for stabil rekkefølge."""
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        rel_dir = here.relative_to(root)
        keep = []
        for d in sorted(dirnames):
            rel = (rel_dir / d).as_posix()
            if settings.is_ignored(rel):
                skipped.append(Skipped(prefix + rel + "/", msg("Ignorert i innstillingene.")))
            elif (here / d / REDACTED_MARKER).exists():
                skipped.append(Skipped(prefix + rel + "/", msg("Sladdede kopier fra {app}.", app=APP_NAME)))
            elif (here / d).is_symlink():
                skipped.append(Skipped(prefix + rel + "/", msg("Snarvei til mappe følges ikke.")))
            else:
                keep.append(d)
        dirnames[:] = keep if recursive else []
        for name in sorted(filenames):
            if name == REDACTED_MARKER:
                continue
            rel = (rel_dir / name).as_posix()
            yield here / name, prefix + rel


class ZipError(ValueError):
    pass


def _safe_target(root: Path, member: str) -> Path:
    norm = member.replace("\\", "/")
    parts = PurePosixPath(norm).parts
    if norm.startswith("/") or (parts and (":" in parts[0] or ".." in parts)):
        raise ZipError(msg("Usikker sti i ZIP-filen: {path}", path=member))
    target = (root / norm).resolve()
    if root.resolve() not in target.parents:
        raise ZipError(msg("Usikker sti i ZIP-filen: {path}", path=member))
    return target


def extract_zip(zip_path: Path, dest: Path, settings: Settings, skipped: list[Skipped], prefix: str) -> None:
    """Pakker ut støttede filer fra ZIP-filen til ``dest``. Andre filer listes som hoppet over."""
    if not zipfile.is_zipfile(zip_path):
        raise ZipError(msg("Filen er ikke en gyldig ZIP-fil."))
    total = 0
    with zipfile.ZipFile(zip_path) as zf:
        members = [i for i in zf.infolist() if not i.is_dir()]
        if len(members) > ZIP_MAX_FILES:
            raise ZipError(msg("ZIP-filen har {n} filer. Grensen er {max}.", n=len(members), max=ZIP_MAX_FILES))
        for info in members:
            rel = prefix + info.filename.replace("\\", "/")
            target = _safe_target(dest, info.filename)
            if info.flag_bits & 0x1:
                skipped.append(Skipped(rel, msg("Kryptert i ZIP-filen.")))
                continue
            if settings.is_ignored(info.filename):
                skipped.append(Skipped(rel, msg("Ignorert i innstillingene.")))
                continue
            suffix = Path(info.filename).suffix.lower()
            if suffix not in SUPPORTED_SUFFIXES:
                skipped.append(Skipped(rel, msg("Nøstet ZIP-fil skannes ikke.") if suffix == ZIP_SUFFIX
                                       else text_of(unsupported(suffix))))
                continue
            if info.file_size > MAX_FILE_BYTES:
                skipped.append(Skipped(rel, msg("Større enn {mb} MB.", mb=MAX_FILE_BYTES // 2**20)))
                continue
            if info.compress_size and info.file_size / info.compress_size > ZIP_MAX_RATIO and info.file_size > 10 * 2**20:
                skipped.append(Skipped(rel, msg("Uvanlig høy komprimering; hoppet over for sikkerhets skyld.")))
                continue
            total += info.file_size
            if total > ZIP_MAX_TOTAL_BYTES:
                raise ZipError(msg("ZIP-filen er større enn {gb} GB utpakket.", gb=ZIP_MAX_TOTAL_BYTES // 2**30))
            if target.exists():
                # Uten denne ville den siste overskrevet den første, som da aldri ble kontrollert.
                skipped.append(Skipped(rel, msg("Filnavnet finnes flere ganger i ZIP-filen; bare den første er skannet.")))
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as dst:
                # Les i biter og stopp hvis innholdet er større enn oppgitt i arkivet.
                written = 0
                while chunk := src.read(1 << 20):
                    written += len(chunk)
                    if written > info.file_size:
                        raise ZipError(msg("Størrelsen stemmer ikke for {file}.", file=info.filename))
                    dst.write(chunk)


class Scanner:
    """Skanner en mappe, en fil eller en ZIP-fil. Midlertidige mapper for ZIP-filer
    beholdes til ``close()`` kalles, slik at funnene kan sladdes etterpå."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings()
        self._tmp: list[Path] = []

    def close(self) -> None:
        for d in self._tmp:
            shutil.rmtree(d, ignore_errors=True)
        self._tmp.clear()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _unzip(self, zip_path: Path, prefix: str, skipped: list[Skipped]) -> Path | None:
        dest = Path(tempfile.mkdtemp(prefix="xlent-light-zip-"))
        self._tmp.append(dest)
        try:
            extract_zip(zip_path, dest, self.settings, skipped, prefix)
        except (ZipError, zipfile.BadZipFile, OSError) as exc:
            skipped.append(Skipped(prefix.rstrip("/"), msg("ZIP-filen kunne ikke pakkes ut: {error}", error=text_of(exc))))
            return None
        return dest

    def _targets(self, source: Path, recursive: bool, skipped: list[Skipped]) -> list[tuple[Path, str]]:
        if source.is_file():
            if source.suffix.lower() == ZIP_SUFFIX:
                dest = self._unzip(source, source.name + "/", skipped)
                return list(_walk(dest, Settings(ignore=[]), True, skipped, source.name + "/")) if dest else []
            return [(source, source.name)]
        out: list[tuple[Path, str]] = []
        for path, rel in _walk(source, self.settings, recursive, skipped):
            if self.settings.is_ignored(rel):
                skipped.append(Skipped(rel, msg("Ignorert i innstillingene.")))
            elif path.is_symlink():
                skipped.append(Skipped(rel, msg("Snarvei følges ikke.")))
            elif path.suffix.lower() == ZIP_SUFFIX:
                dest = self._unzip(path, rel + "/", skipped)
                if dest:
                    out += list(_walk(dest, Settings(ignore=[]), True, skipped, rel + "/"))
            elif path.suffix.lower() in SUPPORTED_SUFFIXES:
                out.append((path, rel))
            else:
                skipped.append(Skipped(rel, text_of(unsupported(path.suffix.lower()))))
            if len(out) > MAX_FILES:
                raise ValueError(msg("Mappen har mer enn {n} støttede filer. Velg en mindre mappe.", n=MAX_FILES))
        return out

    def _many_targets(self, sources: list[Path], recursive: bool, skipped: list[Skipped]) -> list[tuple[Path, str]]:
        """Flere filer og mapper skannet sammen. Filer i en mappe vises med mappenavnet foran,
        og like navn fra ulike steder får et nummer, så de sladdede kopiene ikke kolliderer."""
        out: list[tuple[Path, str]] = []
        used: set[str] = set()
        for n, src in enumerate(sources, 1):
            prefix = "" if src.name.casefold() not in used else f"{n}/"
            used.add(src.name.casefold())
            if src.is_dir():
                prefix += src.name + "/"
            mine: list[Skipped] = []
            out += [(path, prefix + rel) for path, rel in self._targets(src, recursive, mine)]
            skipped += [Skipped(prefix + s.rel, s.reason) for s in mine]
        return out

    def scan(
        self,
        source: str | Path | list[Path],
        recursive: bool = True,
        progress: Progress | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> BatchResult:
        sources = [Path(s).expanduser() for s in (source if isinstance(source, list) else [source])]
        for src in sources:
            if not src.exists():
                raise FileNotFoundError(msg("Finner ikke {path}.", path=src))
        batch = BatchResult((sources[0].name or str(sources[0])) if len(sources) == 1 else msg("{n} valgte", n=len(sources)),
                            root=str(sources[0].resolve()) if len(sources) == 1 else "")
        started = time.monotonic()
        if len(sources) == 1:
            targets = self._targets(sources[0], recursive, batch.skipped)
        else:
            targets = self._many_targets(sources, recursive, batch.skipped)
        for i, (path, rel) in enumerate(targets):
            if cancel and cancel():
                batch.cancelled = True
                break
            if progress:
                progress(i, len(targets), rel)
            batch.files.append(scan_file(path, rel, self.settings))
        if progress and not batch.cancelled:
            progress(len(targets), len(targets), "")
        batch.seconds = round(time.monotonic() - started, 2)
        return batch


def scan_path(source: str | Path, settings: Settings | None = None, recursive: bool = True) -> BatchResult:
    """Skanner og rydder opp med en gang (uten mulighet for sladding etterpå)."""
    with Scanner(settings) as s:
        return s.scan(source, recursive)


# ------------------------------------------------------------------ sladding av mange filer
@dataclass
class RedactOutcome:
    rel: str
    output: str = ""
    replaced: int = 0
    ok: bool = False
    message: str = ""


def redact_batch(batch: BatchResult, out_dir: str | Path, include_possible: bool = True,
                 progress: Progress | None = None, redact_companies: bool = False,
                 cancel: Callable[[], bool] | None = None) -> list[RedactOutcome]:
    """Lager sladdede kopier av alle skannede filer i ``out_dir`` med samme mappestruktur.
    Filer i ZIP-filer legges i en mappe med ZIP-filens navn. Kopier med rester slettes.
    Avbrytes det, stopper det mellom to filer: kopiene som er laget, er komplette, og resten
    av filene er ikke med i resultatet."""
    from xlent_scanner_light.match import safe_name
    from xlent_scanner_light.redact import copy_name, redact, targets_from_findings

    out_root = Path(out_dir).expanduser()
    out_root.mkdir(parents=True, exist_ok=True)
    mark_redacted_dir(out_root)
    results: list[RedactOutcome] = []
    for i, f in enumerate(batch.files):
        if cancel and cancel():
            return results
        if progress:
            progress(i, len(batch.files), f.rel)
        o = RedactOutcome(f.rel)
        results.append(o)
        if f.status == "error":
            o.message = f.error or msg("Filen kunne ikke leses.")
            continue
        if f.status == "not_checked":
            # En «sladdet» kopi av noe som aldri er lest, ville sett trygg ut uten å være det.
            o.message = msg("Ikke kontrollert (ingen tekst funnet), så det er ikke laget noen kopi.")
            continue
        rel = PurePosixPath(f.rel)
        # «arkiv.zip/a.docx» blir «arkiv_zip/a_sladdet.docx»: en mappe, ikke noe som ser ut som en ZIP-fil.
        parts = [p[:-4] + "_zip" if p.lower().endswith(ZIP_SUFFIX) else p for p in rel.parent.parts]
        targets = targets_from_findings(f.findings, include_possible, redact_companies)
        parts = [safe_name(p, targets) for p in parts]  # «Ansatte/Kari Hansen/avtale.docx»
        dst = _free_path(out_root.joinpath(*parts) / copy_name(rel.name, targets))
        try:
            if Path(f.path).resolve() == dst.resolve():
                raise ValueError(msg("Utfilen kan ikke være den samme som originalen."))
            dst.parent.mkdir(parents=True, exist_ok=True)
            rep = redact(f.path, dst, targets=targets)
        except Exception as exc:
            o.message = msg("Sladding feilet ({error}).", error=type(exc).__name__)
            continue
        o.replaced = rep.replaced
        if rep.ok:
            o.ok, o.output = True, str(dst)
            o.message = join(rep.warnings, " ")
        else:
            dst.unlink(missing_ok=True)
            o.message = msg("Ikke komplett: {n} funn fantes fortsatt ({where}). Kopien er slettet.",
                            n=len(rep.residue), where=join(rep.residue_where[:5], "; "))
    if progress:
        progress(len(batch.files), len(batch.files), "")
    return results


# ------------------------------------------------------------------ kommandolinje
USAGE = (
    "Bruk: xlent-scanner-light-scan MAPPE|FIL|ZIP [--rapport FIL.html|.csv|.json ...]\n"
    "       [--ikke-rekursiv] [--med-verdier] [--sladd-til MAPPE] [--bare-sikre]"
)


def main(argv: list[str] | None = None) -> int:
    from xlent_scanner_light.report import write_report
    from xlent_scanner_light.settings import load_settings

    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print(USAGE)
        return 2
    reports: list[str] = []
    redact_to = None
    flags = {"--ikke-rekursiv", "--med-verdier", "--bare-sikre"}
    positional: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--rapport", "--sladd-til"):
            if i + 1 >= len(args):
                print(USAGE)
                return 2
            if a == "--rapport":
                reports.append(args[i + 1])
            else:
                redact_to = args[i + 1]
            i += 2
            continue
        if a.startswith("--") and a not in flags:
            print(f"Ukjent valg: {a}\n{USAGE}")
            return 2
        positional.append(a)
        i += 1
    opts = {a for a in positional if a in flags}
    positional = [a for a in positional if a not in flags]
    if len(positional) != 1:
        print(USAGE)
        return 2

    settings = load_settings()
    with Scanner(settings) as scanner:
        batch = scanner.scan(positional[0], recursive="--ikke-rekursiv" not in opts)
        for f in batch.files:
            counts = ", ".join(f"{k} {v}" for k, v in f.counts().items()) or "ingen funn"
            extra = f" – {f.error}" if f.error else ""
            print(f"[{f.risk:5}] {f.rel}: {counts}{extra}")
        for s in batch.skipped:
            print(f"[hoppet over] {s.rel}: {s.reason}")
        rc = batch.risk_counts()
        print(f"\n{len(batch.files)} filer på {batch.seconds} s. "
              + ", ".join(f"{k}: {v}" for k, v in rc.items()) + f". Samlet: {batch.risk}.")
        for r in reports:
            write_report(batch, r, include_values="--med-verdier" in opts)
            print(f"Rapport skrevet: {r}")
        if redact_to:
            include_possible = settings.redact_possible and "--bare-sikre" not in opts
            outcomes = redact_batch(batch, redact_to, include_possible=include_possible,
                                    redact_companies=settings.redact_companies)
            bad = [o for o in outcomes if not o.ok]
            for o in bad:
                print(f"[ikke sladdet] {o.rel}: {o.message}")
            print(f"Sladdede kopier: {len(outcomes) - len(bad)} av {len(outcomes)} i {redact_to}")
            if bad:
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
