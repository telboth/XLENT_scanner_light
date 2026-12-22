"""Mappevakt: skanner nye og endrede dokumenter i én valgt mappe mens programmet kjører.

Vakten varsler, og flytter eller endrer aldri originalene. Mappen leses med jevne mellomrom
(bare standardbiblioteket, ingen egen overvåkingspakke):

- Dokumenter som ligger der når vakten slås på, røres ikke før de endres.
- En fil skannes først når størrelse og endringstid har stått stille en hel runde og den kan
  åpnes. Er den låst av et annet program, venter den.
- Samme innhold skannes ikke to ganger, og en omdøpt fil regnes ikke som ny.
- Filer som bare ligger i skyen (OneDrive), åpnes ikke, for da ville de blitt lastet ned.
- Var programmet lukket, tas filer som kom til i mellomtiden når det starter igjen.

Vakten kan i tillegg lage en sladdet kopi av hver fil den skanner. Kopiene legges i en egen
mappe som vakten holder seg unna. Når originalen endres, erstattes kopien; går ikke det,
fjernes den, slik at en utdatert kopi ikke blir liggende. Kopier brukeren selv har endret,
røres ikke.

Oppsettet ligger i ``mappevakt.json`` ved siden av innstillingene, men er ikke en del av dem:
innstillingene kan eksporteres til kolleger, og stier hører ikke hjemme der. Filen har stier og
filnavn, aldri dokumentinnhold. Resultatlisten finnes bare i minnet.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

from xlent_scanner_light import risk
from xlent_scanner_light.extract import SUPPORTED_SUFFIXES, extract
from xlent_scanner_light.i18n import join, msg, plural, text_of, tr
from xlent_scanner_light.redact import COPY_SUFFIXES, targets_from_findings
from xlent_scanner_light.scan import (
    MAX_FILE_BYTES,
    REDACTED_DIR,
    ZIP_SUFFIX,
    BatchResult,
    Scanner,
    mark_redacted_dir,
    redact_batch,
)
from xlent_scanner_light.settings import (
    Settings,
    app_data_dir,
    load_settings,
    settings_path,
)

STATE_FILE = "mappevakt.json"
POLL_SECONDS = 5.0
MAX_POLL_SECONDS = 120.0
MAX_WATCHED_FILES = 50_000
MAX_RESULTS = 200
MAX_COPIES = 5_000
SAVE_EVERY = 60.0
DEFAULT_COPY_DIR = REDACTED_DIR  # samme navn som «Sladd alle» i Mappe-fanen
NOTIFY_LEVELS = ("gul", "rød", "svart")

# Windows-attributter for filer der innholdet ligger i skyen: OFFLINE, RECALL_ON_OPEN og
# RECALL_ON_DATA_ACCESS. Å lese attributtene laster ikke ned filen; å åpne den gjør det.
CLOUD_ATTRIBUTES = 0x1000 | 0x40000 | 0x400000

WAIT_WRITING = msg("Lagres fortsatt")
WAIT_EMPTY = msg("Tom fil")
WAIT_CLOUD = msg("Ligger bare i skyen (OneDrive). Skannes når den er lastet ned")
WAIT_LOCKED = msg("Kan ikke åpnes ennå. Den er trolig åpen i et annet program")
WAIT_COPY = msg("Den sladdede kopien kan ikke skrives ennå. Den er trolig åpen i et annet program")


class WatchError(ValueError):
    """Feil i oppsettet, med en melding som kan vises til brukeren."""


@dataclass
class WatchConfig:
    folder: str = ""
    enabled: bool = False
    recursive: bool = True
    notify: str = "rød"  # laveste nivå som gir varsel
    redact: bool = False  # lag sladdet kopi av hver fil som skannes
    copy_folder: str = ""  # tom: undermappen «redacted»

    @classmethod
    def from_dict(cls, data: dict) -> WatchConfig:
        cfg = cls(
            folder=str(data.get("folder") or "").strip().strip('"'),
            enabled=data.get("enabled") is True,
            recursive=data.get("recursive") is not False,
            notify=data.get("notify") if data.get("notify") in NOTIFY_LEVELS else "rød",
            redact=data.get("redact") is True,
            copy_folder=str(data.get("copy_folder") or "").strip().strip('"'),
        )
        return cfg

    def copy_dir(self) -> Path:
        return Path(self.copy_folder) if self.copy_folder else Path(self.folder) / DEFAULT_COPY_DIR

    def validate(self) -> None:
        if not self.folder:
            raise WatchError(msg("Velg mappen som skal overvåkes."))
        root = Path(self.folder)
        if not root.is_absolute() or not root.is_dir():
            raise WatchError(msg("Finner ikke mappen som skal overvåkes. Sjekk stien."))
        if self.redact:
            out = self.copy_dir()
            if not out.is_absolute():
                raise WatchError(msg("Skriv hele stien til mappen for sladdede kopier."))
            if out.resolve() == root.resolve() or out.resolve() in root.resolve().parents:
                raise WatchError(msg("Sladdede kopier må ligge i en egen mappe: en undermappe, eller et helt annet sted."))


@dataclass(frozen=True)
class Meta:
    key: tuple[int, int]  # (endringstid i ns, størrelse)
    stamp: float  # når filen sist ble endret eller kom til på denne maskinen
    cloud: bool


@dataclass
class Pending:
    key: tuple[int, int]
    reason: str = WAIT_WRITING
    tries: int = 0
    not_before: float = 0.0


@dataclass
class Copy:
    path: str  # relativt til kopimappen
    key: tuple[int, int]
    text: str  # fingeravtrykk av teksten; SharePoint kan endre Office-filer uten å endre teksten


def _is_cloud(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_file_attributes", 0) & CLOUD_ATTRIBUTES)


def _key(st: os.stat_result) -> tuple[int, int]:
    return (st.st_mtime_ns, st.st_size)


def _meta(st: os.stat_result) -> Meta:
    # En kopiert fil beholder gammel endringstid, så tiden den ble opprettet her teller også.
    arrived = getattr(st, "st_birthtime", None) if os.name == "nt" else st.st_ctime
    return Meta(_key(st), max(st.st_mtime, arrived or 0.0), _is_cloud(st))


def _text_digest(path: Path) -> str:
    return hashlib.sha256(extract(path).text.encode("utf-8", "replace")).hexdigest()


class WatchRun:
    """Tilstanden for én periode med overvåking. ``round()`` er én gjennomgang av mappen."""

    def __init__(self, cfg: WatchConfig, saved: dict | None = None,
                 get_settings: Callable[[], Settings] = load_settings):
        self.cfg = cfg
        self.root = Path(cfg.folder)
        self.stop = threading.Event()
        self.lock = threading.RLock()
        self.get_settings = get_settings
        self.version = 0
        self.error = ""
        self.current = ""
        self.results: list[dict] = []
        self.pending: dict[str, Pending] = {}
        self.copies: dict[str, dict[str, Copy]] = {}
        self.excluded: set[str] = set()  # kopimapper som har vært i bruk; aldri originaler
        self.last_seen: float | None = None  # None: første gang, alt som ligger der er gammelt
        self._resume: set[str] = set()
        self._prev: dict[str, Meta] | None = None
        self._known: dict[str, tuple[int, int]] = {}
        self._digests: dict[str, str] = {}
        self._ignored: tuple[Settings | None, dict[str, bool]] = (None, {})
        self._next_id = 1
        if saved:
            self._load(saved)
        self.update_config(cfg)

    # ------------------------------------------------------------ lagret tilstand
    def _load(self, saved: dict) -> None:
        try:
            self.last_seen = float(saved["last_seen"]) if saved.get("last_seen") else None
            self._resume = {str(r) for r in saved.get("pending", [])}
            self.excluded = {str(r) for r in saved.get("excluded", [])}
            self.copies = {
                rel: {base: Copy(c[0], (int(c[1]), int(c[2])), str(c[3])) for base, c in items.items()}
                for rel, items in saved.get("copies", {}).items()
            }
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            self.last_seen, self._resume, self.copies = None, set(), {}

    def dump(self) -> dict:
        with self.lock:
            if self._prev is None:  # ingen runde er fullført: behold det som var lagret
                pending = sorted(self._resume)
            else:
                pending = sorted(self.pending)
            return {
                "last_seen": self.last_seen,
                "pending": pending,
                "excluded": sorted(self.excluded),
                "copies": {rel: {base: [c.path, *c.key, c.text] for base, c in items.items()}
                           for rel, items in list(self.copies.items())[-MAX_COPIES:]},
            }

    def update_config(self, cfg: WatchConfig) -> None:
        """Valg som ikke krever ny start: varselnivå og sladdede kopier."""
        with self.lock:
            if cfg.copy_dir() != self.cfg.copy_dir():
                self.copies = {}  # kopiene i den gamle mappen er ikke lenger vaktens ansvar
            self.cfg = cfg
            if cfg.redact:
                self.excluded.add(os.path.normcase(str(cfg.copy_dir())))
            self.version += 1

    # ------------------------------------------------------------ lese mappen
    def _is_ignored(self, settings: Settings, rel: str) -> bool:
        if self._ignored[0] is not settings:
            self._ignored = (settings, {})
        cache = self._ignored[1]
        if rel not in cache:
            cache[rel] = settings.is_ignored(rel)
        return cache[rel]

    def _snapshot(self, settings: Settings) -> dict[str, Meta]:
        out: dict[str, Meta] = {}
        stack = [(str(self.root), "")]
        while stack:
            folder, prefix = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                if not prefix:
                    raise
                continue  # en undermappe uten tilgang stopper ikke resten
            for e in entries:
                if e.name.startswith(("~$", ".")):
                    continue
                rel = prefix + e.name
                try:
                    if e.is_symlink() or e.is_junction():
                        continue
                    if e.is_dir():
                        if (self.cfg.recursive and os.path.normcase(e.path) not in self.excluded
                                and not self._is_ignored(settings, rel)):
                            stack.append((e.path, rel + "/"))
                        continue
                    suffix = os.path.splitext(e.name)[1].lower()
                    if suffix not in SUPPORTED_SUFFIXES and suffix != ZIP_SUFFIX:
                        continue
                    if self._is_ignored(settings, rel):
                        continue
                    out[rel] = _meta(e.stat())
                except OSError:
                    continue  # filen forsvant mens vi så på den
                if len(out) > MAX_WATCHED_FILES:
                    raise WatchError(msg("Mappen har mer enn {n} dokumenter. Velg en mindre mappe.", n=MAX_WATCHED_FILES))
        return out

    # ------------------------------------------------------------ én runde
    def round(self) -> list[dict]:
        """Går gjennom mappen én gang og skanner det som er klart. Returnerer nye resultater
        som er annerledes enn sist, altså de det kan være grunn til å varsle om."""
        started = time.time()
        settings = self.get_settings()
        try:
            current = self._snapshot(settings)
        except WatchError as exc:
            self._set_error(text_of(exc))
            return []
        except OSError:
            self._set_error(msg("Får ikke lest mappen. Er den flyttet, eller er disken koblet fra? Vakten prøver igjen."))
            return []
        self._set_error("")
        with self.lock:
            before = {r: p.reason for r, p in self.pending.items()}
            ready = self._classify(current)
            self._prev = current
            if before != {r: p.reason for r, p in self.pending.items()}:
                self.version += 1
        news = []
        for rel in ready:
            if self.stop.is_set():
                return news
            with self.lock:
                self.current = rel
                self.version += 1
            try:
                entry = self._process(rel, current[rel], settings)
            finally:
                with self.lock:
                    self.current = ""
                    self.version += 1
            if entry:
                news.append(entry)
        with self.lock:
            self.last_seen = started
        return news

    def _set_error(self, text: str) -> None:
        with self.lock:
            if self.error != text:
                self.error = text
                self.version += 1

    def _classify(self, current: dict[str, Meta]) -> list[str]:
        if self._prev is None:
            for rel, m in current.items():
                if self.last_seen is not None and (m.stamp > self.last_seen or rel in self._resume):
                    self.pending[rel] = Pending(m.key)
                else:
                    self._known[rel] = m.key
            return []

        gone = {m.key: rel for rel, m in self._prev.items() if rel not in current and m.key[1] > 0}
        now, ready = time.time(), []
        for rel, m in current.items():
            if rel not in self._prev and rel not in self._known and m.key in gone:
                self._rename(gone.pop(m.key), rel)
            if self._known.get(rel) == m.key:
                self.pending.pop(rel, None)
                continue
            p = self.pending.get(rel)
            if p is None or p.key != m.key:
                self.pending[rel] = Pending(m.key)
            elif m.key[1] == 0:
                p.reason = WAIT_EMPTY
            elif m.cloud:
                p.reason = WAIT_CLOUD
            elif now >= p.not_before:
                ready.append(rel)
        for rel in [r for r in self.pending if r not in current]:
            del self.pending[rel]
        return sorted(ready)

    def _rename(self, old: str, new: str) -> None:
        for d in (self._known, self._digests, self.pending, self.copies):
            if old in d:
                d[new] = d.pop(old)
        for r in self.results:
            if r["file"] == old:
                r["file"] = new

    def include_existing(self) -> int:
        """Tar med dokumentene som allerede lå i mappen da vakten ble slått på."""
        with self.lock:
            if self._prev is None:
                raise WatchError(msg("Vakten er ikke klar ennå. Prøv igjen om noen sekunder."))
            for rel, m in self._prev.items():
                self.pending[rel] = Pending(m.key)
                self._known.pop(rel, None)
            self._digests.clear()
            self.version += 1
            return len(self._prev)

    # ------------------------------------------------------------ én fil
    def _wait(self, rel: str, reason: str, delay: bool = False) -> None:
        with self.lock:
            p = self.pending.get(rel)
            if p:
                p.reason = reason
                if delay:
                    p.tries += 1
                    p.not_before = time.time() + min(30 * 2 ** (p.tries - 1), 600)

    def _done(self, rel: str, meta: Meta) -> None:
        with self.lock:
            self._known[rel] = meta.key
            self.pending.pop(rel, None)

    def _process(self, rel: str, meta: Meta, settings: Settings) -> dict | None:
        src = self.root / rel
        if meta.key[1] > MAX_FILE_BYTES:
            self._done(rel, meta)
            return self._add(rel, status="error", level="gul",
                             error=msg("Filen er større enn {mb} MB og er ikke skannet.", mb=MAX_FILE_BYTES // 2**20),
                             copy=self._no_copy(rel, msg("Filen er for stor.")) if self.cfg.redact else None)
        with tempfile.TemporaryDirectory(prefix="xlent-light-vakt-", ignore_cleanup_errors=True) as tmp:
            # Alt gjøres på et øyeblikksbilde: da er det sikkert at det som sladdes, er det som
            # ble skannet, og brukerens fil holdes åpen så kort som mulig.
            snap = Path(tmp) / "inn" / src.name
            snap.parent.mkdir()
            try:
                st = src.stat()
                if _is_cloud(st) or _key(st) != meta.key:
                    return None  # endret siden runden startet; tas i en senere runde
                shutil.copyfile(src, snap)
                if _key(src.stat()) != meta.key:
                    return None
            except FileNotFoundError:
                return None
            except OSError:
                self._wait(rel, WAIT_LOCKED)
                return None
            with snap.open("rb") as fh:
                digest = hashlib.file_digest(fh, "sha256").hexdigest()
            if self._digests.get(rel) == digest:
                self._done(rel, meta)
                return None
            with Scanner(settings) as scanner:
                batch = scanner.scan(snap)
                if self.stop.is_set():
                    return None
                copy, retry = None, False
                if self.cfg.redact and not src.stem.endswith(tuple(COPY_SUFFIXES.values())):
                    copy, retry = self._make_copies(rel, batch, settings, Path(tmp) / "ut")
        if retry:
            self._wait(rel, WAIT_COPY, delay=True)
        else:
            self._done(rel, meta)
            with self.lock:
                self._digests[rel] = digest
        return self._add_batch(rel, batch, copy)

    def _add_batch(self, rel: str, batch: BatchResult, copy: dict | None) -> dict | None:
        counts: dict[str, int] = {}
        for f in batch.files:
            for label, n in f.counts().items():
                counts[label] = counts.get(label, 0) + n
        unchecked = sum(1 for f in batch.files if f.status != "ok") + len(batch.skipped)
        status, error = "ok", ""
        if not batch.files:
            status, error = "error", batch.skipped[0].reason if batch.skipped else msg("Ingen filer som kan skannes.")
        elif len(batch.files) == 1 and not batch.skipped:
            f = batch.files[0]
            status, error = f.status, f.error or (msg("Ingen tekst funnet (skannet PDF?).") if f.status == "not_checked" else "")
        elif unchecked:
            error = plural(unchecked, "{n} fil i ZIP-filen er ikke kontrollert.", "{n} filer i ZIP-filen er ikke kontrollert.")
        level = batch.risk if batch.files else "gul"
        return self._add(rel, status=status, level=level, error=error, counts=counts, copy=copy)

    def _add(self, rel: str, *, status: str, level: str, error: str = "", counts: dict | None = None,
             copy: dict | None = None) -> dict | None:
        """Legger resultatet øverst i listen, i stedet for et eldre for samme fil. Returnerer det
        bare når det sier noe nytt, slik at gjentatte lagringer ikke gir gjentatte varsler."""
        with self.lock:
            old = next((r for r in self.results if r["file"] == rel), None)
            entry = {"id": self._next_id, "file": rel, "time": time.time(), "status": status, "risk": level,
                     "error": error, "counts": counts or {}, "total": sum((counts or {}).values()), "copy": copy}
            self._next_id += 1
            self.results = [entry, *(r for r in self.results if r is not old)][:MAX_RESULTS]
            self.version += 1

            def gist(r: dict) -> tuple:
                return (r["status"], r["risk"], r["counts"], (r["copy"] or {}).get("ok"))

            return None if old and gist(old) == gist(entry) else entry

    # ------------------------------------------------------------ sladdede kopier
    def _still_ours(self, copy: Copy) -> bool:
        """Sann når kopien er slik vakten laget den, og trygt kan erstattes eller fjernes."""
        path = self.cfg.copy_dir() / copy.path
        st = path.stat()
        if _key(st) == copy.key:
            return True
        return not _is_cloud(st) and _text_digest(path) == copy.text

    def _discard(self, copy: Copy) -> bool:
        """Fjerner en utdatert kopi. Usann når den er beholdt fordi brukeren har endret den."""
        path = self.cfg.copy_dir() / copy.path
        try:
            if not self._still_ours(copy):
                return False
        except FileNotFoundError:
            return True
        except OSError:
            raise
        except Exception:  # kan ikke leses som dokument lenger: ikke vår
            return False
        path.unlink()
        return True

    def _no_copy(self, rel: str, reason: str) -> dict:
        """Ingen ny kopi kan lages. En eldre kopi er da utdatert og fjernes."""
        kept = False
        for base, c in list(self.copies.get(rel, {}).items()):
            try:
                kept |= not self._discard(c)
            except OSError:
                kept = True
                continue
            with self.lock:
                self.copies[rel].pop(base, None)
        notes = [msg("Ingen sladdet kopi: {reason}", reason=reason)]
        if kept:
            notes.append(msg("En eldre kopi ligger igjen og er utdatert."))
        return {"ok": False, "path": "", "message": join(notes, " ")}

    def _make_copies(self, rel: str, batch: BatchResult, settings: Settings, staging: Path) -> tuple[dict, bool]:
        """Lager sladdede kopier. Returnerer (resultat, prøv igjen senere)."""
        outcomes = redact_batch(batch, staging, settings.redact_possible, redact_companies=settings.redact_companies)
        good = [o for o in outcomes if o.ok]
        bad = [o for o in outcomes if not o.ok]
        if not good:
            return self._no_copy(rel, bad[0].message if bad else msg("Filen har ikke noe innhold som kan skannes.")), False
        out = self.cfg.copy_dir()
        old = dict(self.copies.get(rel, {}))
        notes = [] if not bad else [msg("{n} av {total} filer ble ikke sladdet og er ikke med.", n=len(bad), total=len(outcomes))]
        last = ""
        try:
            for o in good:
                staged = Path(o.output)
                base = (PurePosixPath(rel).parent / staged.relative_to(staging).as_posix()).as_posix()
                target, previous = out / base, old.pop(base, None)
                if previous:
                    target = out / previous.path
                if target.exists() and not (previous and self._owned(previous)):
                    if previous:
                        notes.append(msg("Den forrige kopien er beholdt fordi den var endret, men er utdatert."))
                    target = _free_name(out / base)
                target.parent.mkdir(parents=True, exist_ok=True)
                mark_redacted_dir(out)
                part = target.with_name(target.name + ".del")
                try:
                    shutil.copyfile(staged, part)
                    os.replace(part, target)
                finally:
                    part.unlink(missing_ok=True)
                made = Copy(target.relative_to(out).as_posix(), _key(target.stat()), _text_digest(staged))
                with self.lock:
                    self.copies[rel] = {**self.copies.pop(rel, {}), base: made}
                last = str(target)
            for base, c in old.items():  # f.eks. filer som ikke lenger er med i ZIP-filen
                self._discard(c)
                with self.lock:
                    self.copies[rel].pop(base, None)
        except OSError:
            notes = [msg("Kopien kan ikke skrives ennå. Vakten prøver igjen.")]
            if self.copies.get(rel):
                notes.append(msg("Kopien som ligger der, er utdatert."))
            return {"ok": False, "path": "", "message": join(notes, " ")}, True
        notes += sorted({o.message for o in good if o.message})
        left = sum(self._left_in_copy(f.findings, settings) for f in batch.files)
        if left:
            notes.append(msg("{n} funn er ikke sladdet (konfidensialitetsmarkører, firmanavn eller «mulige» funn).", n=left))
        return {"ok": not bad, "path": last if len(good) == 1 else str(Path(last).parent), "message": join(notes, " ")}, False

    def _owned(self, copy: Copy) -> bool:
        try:
            return self._still_ours(copy)
        except OSError:
            raise
        except Exception:
            return False

    @staticmethod
    def _left_in_copy(findings, settings: Settings) -> int:
        done = {t.text for t in targets_from_findings(findings, settings.redact_possible, settings.redact_companies)}
        return sum(1 for f in findings if f.text not in done)

    def path_of(self, result_id: int) -> Path:
        with self.lock:
            for r in self.results:
                if r["id"] == result_id:
                    return self.root / r["file"]
        raise WatchError(msg("Filen er ikke i listen lenger."))


def _free_name(path: Path) -> Path:
    n = 2
    while (p := path.with_name(f"{path.stem} ({n}){path.suffix}")).exists():
        n += 1
    return p


class _CachedSettings:
    """Leser innstillingene på nytt bare når filen er endret."""

    def __init__(self):
        self._stamp: object = self
        self._settings = Settings()

    def __call__(self) -> Settings:
        try:
            stamp = _key(settings_path().stat())
        except OSError:
            stamp = None
        if stamp != self._stamp:
            self._settings, self._stamp = load_settings(), stamp
        return self._settings


@dataclass
class FolderWatch:
    """Styrer vakten: oppsett, tråd, lagring og varsler."""

    notifier: Callable[[str, str], None] | None = None
    persist: bool = True
    on_change: Callable[[bool], None] | None = None  # kalles med av/på når oppsettet endres
    cfg: WatchConfig = field(default_factory=WatchConfig)
    run: WatchRun | None = None
    unseen: int = 0
    _guard: threading.RLock = field(default_factory=threading.RLock)
    _base: int = 0

    @property
    def enabled(self) -> bool:
        return self.run is not None

    @staticmethod
    def state_path() -> Path:
        return app_data_dir() / STATE_FILE

    def resume(self) -> None:
        """Leser lagret oppsett og fortsetter der programmet slapp."""
        try:
            data = json.loads(self.state_path().read_text(encoding="utf-8"))
            cfg = WatchConfig.from_dict(data["config"])
            saved = data.get("state") or {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return
        with self._guard:
            self.cfg = cfg
            if cfg.enabled and cfg.folder:
                self._start(saved)

    def configure(self, cfg: WatchConfig) -> None:
        if cfg.enabled:
            cfg.validate()
        with self._guard:
            old, self.cfg = self.cfg, cfg
            same = (old.folder, old.recursive) == (cfg.folder, cfg.recursive)
            if self.run and cfg.enabled and same:
                self.run.update_config(cfg)
            else:
                self._stop_run()
                if cfg.enabled:
                    self._start(None)
            self._save()
        if self.on_change:
            self.on_change(self.enabled)

    def close(self) -> None:
        with self._guard:
            self._save()
            self._stop_run()

    def include_existing(self) -> int:
        if not self.run:
            raise WatchError(msg("Slå på mappevakten først."))
        return self.run.include_existing()

    def status(self) -> dict:
        with self._guard:
            run = self.run
            out = {**asdict(self.cfg), "enabled": run is not None, "unseen": self.unseen, "version": self._base,
                   "default_copy_dir": DEFAULT_COPY_DIR, "error": "", "current": "", "ready": False,
                   "results": [], "waiting": []}
        if run:
            with run.lock:
                out.update(error=run.error, current=run.current, ready=run._prev is not None,
                           version=self._base + run.version, results=[dict(r) for r in run.results],
                           waiting=[{"file": r, "reason": p.reason} for r, p in sorted(run.pending.items())])
        return out

    # ------------------------------------------------------------ internt
    def _start(self, saved: dict | None) -> None:
        run = WatchRun(self.cfg, saved, _CachedSettings())
        self.run, self.unseen = run, 0
        threading.Thread(target=self._loop, args=(run,), daemon=True, name="mappevakt").start()

    def _stop_run(self) -> None:
        if self.run:
            self.run.stop.set()
            self._base += self.run.version + 1
            self.run = None
        self.unseen = 0

    def _loop(self, run: WatchRun) -> None:
        saved_at, saved_pending = 0.0, None
        while not run.stop.is_set():
            started = time.monotonic()
            try:
                news = run.round()
            except Exception as exc:  # vakten skal ikke stoppe i stillhet
                run._set_error(msg("Noe gikk galt i mappevakten ({error}). Den prøver igjen.", error=type(exc).__name__))
                news = []
            with self._guard:
                if run.stop.is_set():
                    return
                self._notify(run, news)
                pending = set(run.pending)
                if news or pending != saved_pending or time.monotonic() - saved_at > SAVE_EVERY:
                    self._save()
                    saved_at, saved_pending = time.monotonic(), pending
            # Store mapper leses sjeldnere, slik at vakten ikke belaster maskinen.
            run.stop.wait(min(max(POLL_SECONDS, 20 * (time.monotonic() - started)), MAX_POLL_SECONDS))

    def _notify(self, run: WatchRun, news: list[dict]) -> None:
        limit = risk.order(run.cfg.notify)
        hits = [r for r in news if r["status"] == "ok" and risk.order(r["risk"]) >= limit]
        failed = [r for r in news if r["copy"] and not r["copy"]["ok"]]
        self.unseen += len({r["id"] for r in hits + failed})
        if not (hits or failed) or not self.notifier:
            return
        # Varselet vises på skjermen og blir liggende i Windows. Filnavn og funn kan være
        # sensitive («Oppsigelse Kari Nordmann.docx»), så de står bare i programmet.
        parts = []
        if hits:
            top = max((r["risk"] for r in hits), key=risk.order)
            parts.append(plural(len(hits), "{n} dokument har sensitive funn. Høyeste nivå: {level}.",
                                "{n} dokumenter har sensitive funn. Høyeste nivå: {level}.", level=msg(top)))
        if failed:
            parts.append(plural(len(failed), "{n} fil kunne ikke sladdes.", "{n} filer kunne ikke sladdes."))
        try:
            self.notifier(tr(msg("Mappevakt")), tr(join([*parts, msg("Klikk for å se.")], " ")))
        except Exception:
            pass  # et varsel som ikke kan vises, skal ikke stoppe vakten; listen viser funnet

    def _save(self) -> None:
        if not self.persist:
            return
        data = {"config": asdict(self.cfg), "state": self.run.dump() if self.run else {}}
        p = self.state_path()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(p)
        except OSError:
            pass  # prøves igjen ved neste lagring
