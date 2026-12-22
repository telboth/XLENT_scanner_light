"""Lokal testside: lim inn tekst eller velg en fil og se navnefunn med begrunnelse.

Start:  uv run xlent-scanner-light-test   (åpner nettleseren)

Siden er et utviklerverktøy, ikke det endelige programmet. Den lytter bare på
127.0.0.1, krever et tilfeldig token per oppstart (beskytter mot at andre
nettsider i nettleseren kan bruke den), sender ingenting ut og lagrer ingenting.
"""
from __future__ import annotations

import html
import json
import secrets
import shutil
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from xlent_scanner_light import (
    APP_NAME,
    __version__,
    desktop,
    dialogs,
    feedback,
    risk,
    update,
)
from xlent_scanner_light.dialogs import NoDialog
from xlent_scanner_light.extract import (
    SUPPORTED_SUFFIXES,
    UnsupportedFormat,
    extract,
    extract_text,
    unsupported,
)
from xlent_scanner_light.helptexts import all_texts
from xlent_scanner_light.i18n import (
    join,
    language,
    msg,
    set_language,
    strings,
    text_of,
    tr,
    tr_deep,
)
from xlent_scanner_light.instance import OpenQueue
from xlent_scanner_light.listimport import (
    LIST_SUFFIXES,
    MAX_LIST_BYTES,
    read_list,
    risk_reason,
    short_name,
)
from xlent_scanner_light.pattern_examples import (
    check_speed,
    examples_json,
    try_patterns,
)
from xlent_scanner_light.patterns import CATEGORIES
from xlent_scanner_light.pseudonym import Mapping, code_word, document_text
from xlent_scanner_light.redact import (
    copy_name,
    default_choice,
    redact,
    targets_from_findings,
)
from xlent_scanner_light.report import LEVEL_TEXT
from xlent_scanner_light.report import render as render_report
from xlent_scanner_light.scan import (
    LABELS,
    ZIP_SUFFIX,
    BatchResult,
    Finding,
    Scanner,
    default_redact_dir,
    find_all,
    redact_batch,
)
from xlent_scanner_light.settings import (
    MAX_ENTRIES,
    OPTIONAL_GROUPS,
    Settings,
    app_data_dir,
    clean_entries,
    format_patterns_text,
    load_settings,
    merge,
    parse_patterns_text,
    save_settings,
    settings_path,
    settings_problem,
)
from xlent_scanner_light.watch import FolderWatch, WatchConfig

MAX_UPLOAD = 250 * 1024 * 1024
# Så mange tekstblokker vises i dokumentvisningen; alle analyseres uansett.
MAX_SHOWN_BLOCKS = 3000
HOST = "127.0.0.1"
# Fast port når den er ledig, slik at en gammel fane etter omstart får en forståelig melding
# (last inn på nytt) i stedet for «fikk ikke kontakt».
PREFERRED_PORT = 8765


def finding_json(f: Finding, settings: Settings | None = None) -> dict:
    s = settings or Settings()
    return {
        # Om funnet sladdes uten at brukeren velger noe (None: kan ikke sladdes, f.eks. merker).
        "redact": default_choice(f, s.redact_possible, s.redact_companies),
        "category": f.label,
        "key": f.category,
        "kind": "name" if f.category == "person_name" else "email" if f.category == "email" else "other",
        "text": f.text,
        "level": LEVEL_TEXT[f.level],
        "severity": f.severity,
        "score": f.score,
        "location": f.location,
        "signals": [{"name": n, "weight": w} for n, w in f.signals],
        "reason": f.reason,
        "block": f.block_index,
        "start": f.start,
        "end": f.end,
        # Til tilbakemeldingen om feiltreff, som skal være lik uansett språk i grensesnittet.
        "feedback": {"key": f.category, "level": LEVEL_TEXT[f.level], "score": f.score, "reason": str(f.reason),
                     "signals": [{"name": str(n), "weight": w} for n, w in f.signals], "location": str(f.location)},
    }


def analyze_document(doc, settings: Settings | None = None) -> dict:
    found = find_all(doc, settings)
    findings = [finding_json(f, settings) for f in found]
    blocks = []
    for i, block in enumerate(doc.blocks[:MAX_SHOWN_BLOCKS]):
        # Mønsterfunn markeres foran navn når de overlapper (f.eks. navn inne i en e-postadresse).
        spans = sorted(
            (f["start"], f["kind"] == "name", -f["end"], f["end"], f["kind"], f["level"])
            for f in findings
            if f["block"] == i
        )
        out, pos = [], 0
        for start, _n, _e, end, kind, level in spans:
            if start < pos:
                continue
            out.append(html.escape(block.text[pos:start]))
            cls = kind
            if level == "mulig":
                cls += " possible"
            out.append(f'<mark class="{cls}">{html.escape(block.text[start:end])}</mark>')
            pos = end
        out.append(html.escape(block.text[pos:]))
        blocks.append({"kind": block.kind, "location": block.location, "html": "".join(out)})
    return {
        "status": doc.status,
        "warnings": doc.warnings
        + (
            [msg("Dokumentet har {n} tekstblokker. Alle er analysert, men bare de første {max} vises.",
                 n=len(doc.blocks), max=MAX_SHOWN_BLOCKS)]
            if len(doc.blocks) > MAX_SHOWN_BLOCKS
            else []
        ),
        "format": doc.format,
        "findings": findings,
        "blocks": blocks,
        "risk": risk.overall(f.severity for f in found),
        "summary": {
            "names_sure": sum(1 for f in found if f.category == "person_name" and f.level == "sure"),
            "names_possible": sum(1 for f in found if f.category == "person_name" and f.level == "possible"),
            "other": {
                label: n
                for label in [msg(LABELS[c]) for c in (*CATEGORIES, "blacklist")]
                if (n := sum(1 for f in found if f.label == label))
            },
        },
    }


# Listene som kan fylles fra en fil.
LIST_NAMES = {"allow": "Hvitelisten", "deny": "Svartelisten", "clients": "Kundelisten"}

# Så mange funn per fil sendes med i mappeoversikten; resten hentes ved behov.
MAX_FINDINGS_PER_FILE = 200

JSON_ROUTES = {
    "/analyze-text": "r_analyze_text",
    "/pick-folder": "r_pick_folder",
    "/scan-start": "r_scan_start",
    "/job-status": "r_job_status",
    "/job-cancel": "r_job_cancel",
    "/batch-file": "r_batch_file",
    "/batch-get": "r_batch_get",
    "/language-set": "r_language_set",
    "/report": "r_report",
    "/redact-batch": "r_redact_batch",
    "/settings-get": "r_settings_get",
    "/settings-save": "r_settings_save",
    "/allow-add": "r_allow_add",
    "/deny-add": "r_deny_add",
    "/list-add": "r_list_add",
    "/patterns-test": "r_patterns_test",
    "/settings-import": "r_settings_import",
    "/settings-export": "r_settings_export",
    "/feedback-export": "r_feedback_export",
    "/feedback-clear": "r_feedback_clear",
    "/ai-encode": "r_ai_encode",
    "/ai-restore": "r_ai_restore",
    "/ai-clear": "r_ai_clear",
    "/instance": "r_instance",
    "/pulse": "r_pulse",
    "/open-file": "r_open_file",
    "/watch-get": "r_watch_get",
    "/watch-set": "r_watch_set",
    "/watch-open": "r_watch_open",
    "/watch-existing": "r_watch_existing",
    "/autostart-set": "r_autostart_set",
    "/update-check": "r_update_check",
    "/update-open": "r_update_open",
}
TIMED_ROUTES = {"/analyze-text", "/analyze-file", "/redact-file", "/scan-upload", "/ai-encode", "/ai-encode-file", "/ai-restore"}


def _friendly(exc: Exception) -> str:
    if isinstance(exc, FileNotFoundError):
        return msg("Finner ikke mappen eller filen. Sjekk stien.")
    if isinstance(exc, PermissionError):
        return msg("Programmet har ikke tilgang til mappen eller filen.")
    if isinstance(exc, NotADirectoryError):
        return msg("Stien er ikke en mappe.")
    return text_of(exc)


def batch_json(batch: BatchResult) -> dict:
    files = []
    for i, f in enumerate(batch.files):
        files.append({
            "index": i,
            "file": f.rel,
            "risk": f.risk,
            "status": f.status,
            "error": f.error,
            "warnings": f.warnings,
            "counts": f.counts(),
            "total": len(f.findings),
            "findings": [finding_json(x) for x in f.findings[:MAX_FINDINGS_PER_FILE]],
        })
    default_out = default_redact_dir(batch)
    return {
        "source": batch.source,
        "default_out": str(default_out) if default_out else "",
        "risk": batch.risk,
        "risk_summary": msg(risk.SUMMARY[batch.risk]),
        "risk_counts": batch.risk_counts(),
        "seconds": batch.seconds,
        "cancelled": batch.cancelled,
        "files": files,
        "skipped": [{"file": s.rel, "reason": s.reason} for s in batch.skipped],
    }


class BatchState:
    """Siste mappeskanning og jobben som kjører (skanning eller sladding).
    Én jobb om gangen; en ny skanning rydder bort midlertidige filer fra forrige."""

    def __init__(self):
        self.lock = threading.Lock()
        self.scanner: Scanner | None = None
        self.batch: BatchResult | None = None
        self.extra_tmp: list[Path] = []
        self.job: dict = {"kind": None, "state": "idle"}
        self._cancel = threading.Event()

    def close(self) -> None:
        with self.lock:
            self._cancel.set()
            self._reset()

    def _reset(self) -> None:
        if self.scanner:
            self.scanner.close()
        for d in self.extra_tmp:
            shutil.rmtree(d, ignore_errors=True)
        self.scanner, self.batch, self.extra_tmp = None, None, []

    def _busy(self) -> bool:
        return self.job.get("state") == "running"

    def _progress(self, done: int, total: int, current: str) -> None:
        self.job.update(done=done, total=total, current=current)

    def start_scan(self, source: Path | list[Path], recursive: bool, extra_tmp: Path | None = None) -> dict:
        with self.lock:
            if self._busy():
                if extra_tmp:
                    shutil.rmtree(extra_tmp, ignore_errors=True)
                raise UnsupportedFormat(msg("En jobb kjører allerede. Vent eller avbryt den først."))
            self._reset()
            if extra_tmp:
                self.extra_tmp.append(extra_tmp)
            sources = source if isinstance(source, list) else [source]
            for s in sources:
                if not s.exists():
                    raise FileNotFoundError(str(s))
            self.scanner = Scanner(load_settings())
            self._cancel = threading.Event()
            self.job = {"kind": "scan", "state": "running", "done": 0, "total": 0, "current": "",
                        "source": sources[0].name if len(sources) == 1 else msg("{n} valgte", n=len(sources))}
            scanner, cancel = self.scanner, self._cancel

        def run():
            started = time.monotonic()
            try:
                batch = scanner.scan(source, recursive, progress=self._progress, cancel=cancel.is_set)
                if extra_tmp:
                    batch.root = ""  # opplastet ZIP i en midlertidig mappe: ingen standardmappe å foreslå
                with self.lock:
                    self.batch = batch
                    self.job.update(state="done", result=batch_json(batch))
                _log(f"Mappeskanning: {len(batch.files)} filer på {time.monotonic() - started:.1f} s")
            except Exception as exc:
                _log(f"Mappeskanning: FEIL {type(exc).__name__}")
                self.job.update(state="error", error=_friendly(exc))

        threading.Thread(target=run, daemon=True).start()
        return self.status()

    def start_redact(self, out_dir: Path, include_possible: bool) -> dict:
        with self.lock:
            if self._busy():
                raise UnsupportedFormat(msg("En jobb kjører allerede. Vent eller avbryt den først."))
            if self.batch is None:
                raise UnsupportedFormat(msg("Skann en mappe først."))
            batch = self.batch
            self._cancel = threading.Event()
            cancel = self._cancel
            self.job = {"kind": "redact", "state": "running", "done": 0, "total": len(batch.files), "current": ""}

        def run():
            try:
                outcomes = redact_batch(batch, out_dir, include_possible, progress=self._progress,
                                        redact_companies=load_settings().redact_companies, cancel=cancel.is_set)
                ok = sum(1 for o in outcomes if o.ok)
                self.job.update(state="done", result={
                    "out_dir": str(out_dir), "ok": ok, "total": len(outcomes), "files": len(batch.files),
                    "cancelled": len(outcomes) < len(batch.files),
                    "failed": [{"file": o.rel, "reason": o.message} for o in outcomes if not o.ok],
                })
                _log(f"Sladding av mappe: {ok} av {len(outcomes)} filer")
            except Exception as exc:
                _log(f"Sladding av mappe: FEIL {type(exc).__name__}")
                self.job.update(state="error", error=_friendly(exc))

        threading.Thread(target=run, daemon=True).start()
        return self.status()

    def cancel(self) -> None:
        self._cancel.set()

    def status(self) -> dict:
        return dict(self.job)

    def batch_for_report(self) -> BatchResult:
        if self.batch is None:
            raise UnsupportedFormat(msg("Skann en mappe først."))
        return self.batch

    def file_detail(self, index: int) -> dict:
        batch = self.batch_for_report()
        if not 0 <= index < len(batch.files):
            raise UnsupportedFormat(msg("Ukjent fil."))
        return {"findings": [finding_json(x) for x in batch.files[index].findings]}


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "xlent-light-test"
    token: str = ""
    page_key: str = ""  # må stå i adressen for å få siden, som inneholder tokenet
    # I programvinduet: funksjon som viser en lagre-dialog og returnerer valgt sti (eller None).
    save_dialog = None
    # I programvinduet: funksjon som viser en mappevelger og returnerer valgt sti (eller None).
    folder_dialog = None
    app_mode: bool = False
    state: BatchState
    # Koblingen mellom koder og ekte verdier («Person 1»). Bare i minnet; logges og lagres aldri.
    mapping: Mapping
    opener: OpenQueue
    watch: FolderWatch
    # I programvinduet: hent vinduet frem, og avslutt programmet.
    show_window = None
    quit_app = None
    # I programvinduet: oppdater menyen ved klokken og annet utenfor siden når språket byttes.
    language_changed = None
    # Henter releaselisten fra GitHub (byttes ut i tester).
    update_fetch = staticmethod(update._fetch)

    def log_message(self, fmt, *args):  # ingen logging av innhold
        pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in {"127.0.0.1", "localhost"}

    def _page_key_ok(self) -> bool:
        key = parse_qs(urlsplit(self.path).query).get("key", [""])[0]
        return secrets.compare_digest(key.encode("utf-8"), self.page_key.encode("utf-8"))

    def _send(self, status: int, body: bytes, ctype: str, nonce: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", 
                         "default-src 'self'; style-src 'unsafe-inline'; "
                         f"script-src {f"'nonce-{nonce}'" if nonce else "'none'"}; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(tr_deep(data), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._host_ok():
            return self._send(HTTPStatus.FORBIDDEN, b"Forbidden", "text/plain")
        route = self.path.split("?")[0]
        if route == "/logo.svg":
            return self._send(HTTPStatus.OK, LOGO, "image/svg+xml")
        if route != "/":
            return self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
        if not self._page_key_ok():
            # Siden inneholder tokenet, og 127.0.0.1 kan nås av alle som er logget på maskinen.
            # Adressen med nøkkelen kjenner bare vinduet (eller nettleseren) programmet åpnet selv.
            return self._send(HTTPStatus.FORBIDDEN, tr(msg("Siden må åpnes fra programmet. Er programmet startet på nytt, "
                              "bruk adressen det viser ved oppstart.")).encode(), "text/plain; charset=utf-8")
        nonce = secrets.token_urlsafe(16)
        page = PAGE.replace("__NONCE__", nonce).replace("__TOKEN__", self.token).replace("__VERSION__", __version__)
        page = page.replace("__I18N__", json.dumps(self._language_json(), ensure_ascii=False).replace("</", "<\\/"))
        page = page.replace("__DATA_DIR__", html.escape(str(app_data_dir())))
        page = page.replace("__APP__", "true" if self.app_mode else "false")
        page = page.replace("__APP_NAME__", APP_NAME)
        page = page.replace("__TITLE__", APP_NAME if self.app_mode else f"{APP_NAME} – {tr(msg('testside'))}")
        page = page.replace("__HEADING__", APP_NAME if self.app_mode else f"{APP_NAME} – {tr(msg('testside'))}")
        page = page.replace("__SUFFIXES__", ", ".join(sorted(SUPPORTED_SUFFIXES)))
        self._send(HTTPStatus.OK, page.encode("utf-8"), "text/html; charset=utf-8", nonce)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not self._host_ok() or not secrets.compare_digest(self.headers.get("X-Token", ""), self.token):
            self._drain(length)
            _log("Avvist forespørsel: siden er fra en tidligere oppstart, eller kom fra en annen side.")
            return self._json(
                HTTPStatus.FORBIDDEN,
                {"error": msg("Siden hører til en tidligere oppstart av testsiden. Bruk vinduet som åpnet seg sist.")},
            )
        if length > MAX_UPLOAD:
            self._drain(length)  # les ut hele forespørselen, ellers ser nettleseren et brutt samband
            _log(f"Avvist: filen er {length / 1e6:.1f} MB (grense {MAX_UPLOAD // 2**20} MB).")
            return self._json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": msg("Filen er større enn {mb} MB.", mb=MAX_UPLOAD // 2**20)}
            )
        started = time.monotonic()
        try:
            if self.path in JSON_ROUTES:
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    self._drain(length)
                    return self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": msg("Forventet JSON.")})
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                if not isinstance(body, dict):
                    raise UnsupportedFormat(msg("Forventet et JSON-objekt."))
                return getattr(self, JSON_ROUTES[self.path])(body)
            if self.path in {"/analyze-file", "/redact-file", "/ai-encode-file"}:
                # Filen strømmes rett til en midlertidig mappe og slettes når svaret er sendt.
                with tempfile.TemporaryDirectory(prefix="xlent-light-", ignore_cleanup_errors=True) as tmp:
                    name, src = self._receive_file(Path(tmp), length)
                    if self.path == "/redact-file":
                        return self._send_redacted(name, src, Path(tmp))
                    if self.path == "/ai-encode-file":
                        doc = extract(src)
                        if doc.status == "not_checked":
                            raise UnsupportedFormat(msg("Filen har ingen tekst som kan leses, så den kan ikke gjøres klar."))
                        skip = set(unquote(self.headers.get("X-Skip") or "").split(","))
                        keep, _add = self._choice()
                        result = self._ai_encode(document_text(doc), doc, skip, keep)
                        result["warnings"] = doc.warnings
                    else:
                        result = analyze_document(extract(src, name=name), load_settings())
                    result["file_name"] = name
                # Svaret sendes først når den midlertidige mappen er slettet.
                return self._json(HTTPStatus.OK, result)
            if self.path == "/list-read":
                return self._list_read(length)
            if self.path == "/scan-upload":
                # En ZIP-fil skannes som en mappe. Filen ligger i en midlertidig mappe til neste skanning.
                tmp = Path(tempfile.mkdtemp(prefix="xlent-light-upload-"))
                try:
                    _name, src = self._receive_file(tmp, length, suffixes={ZIP_SUFFIX}, keep_name=True)
                except Exception:
                    shutil.rmtree(tmp, ignore_errors=True)
                    raise
                return self._json(HTTPStatus.OK, self.state.start_scan(src, True, extra_tmp=tmp))
            self._drain(length)
        except (UnsupportedFormat, NoDialog) as exc:
            _log(f"{self.path}: {exc}")
            return self._json(HTTPStatus.BAD_REQUEST, {"error": text_of(exc)})
        except (FileNotFoundError, NotADirectoryError, PermissionError, ValueError) as exc:
            _log(f"{self.path}: {type(exc).__name__}")
            return self._json(HTTPStatus.BAD_REQUEST, {"error": _friendly(exc)})
        except Exception as exc:  # vis feilen i siden, ikke krasj serveren
            # Bare feiltype og sted logges, aldri innhold fra dokumentet.
            tb = traceback.extract_tb(exc.__traceback__)[-1]
            _log(f"{self.path}: FEIL {type(exc).__name__} i {Path(tb.filename).name}:{tb.lineno} ({length / 1e6:.1f} MB)")
            return self._json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": msg("Noe gikk galt ({error}). Se vinduet der programmet kjører.", error=type(exc).__name__)},
            )
        finally:
            if self.path in TIMED_ROUTES:
                _log(f"{self.path}: {length / 1e6:.1f} MB på {time.monotonic() - started:.2f} s")
        return self._json(HTTPStatus.NOT_FOUND, {"error": msg("Ukjent adresse.")})

    # ------------------------------------------------------------ JSON-ruter
    def _language_json(self) -> dict:
        return {"language": language(), "strings": strings(language()), "help": tr_deep(all_texts())}

    def r_language_set(self, body: dict):
        set_language(str(body.get("language")))
        if self.language_changed is not None:
            self.language_changed()
        return self._json(HTTPStatus.OK, self._language_json())

    def r_batch_get(self, body: dict):
        """Siste mappeskanning på nytt, når språket er byttet. Tom hvis det ikke finnes noen."""
        batch = self.state.batch
        return self._json(HTTPStatus.OK, {"result": batch_json(batch) if batch else None})

    def r_analyze_text(self, body: dict):
        text = body.get("text", "")
        if not isinstance(text, str):
            raise UnsupportedFormat(msg("Forventet tekst."))
        return self._json(HTTPStatus.OK, analyze_document(extract_text(text), load_settings()))

    # Tekst til AI og tilbake (se pseudonym.py)
    def _ai_encode(self, text: str, doc, skip: set[str], keep: set[str] = frozenset()) -> dict:
        settings = load_settings()
        # «keep»: verdier brukeren har tatt bort avkrysningen for i funnlisten. De byttes ikke ut.
        found = [f for f in find_all(doc, settings) if f.text not in keep]
        r = self.mapping.pseudonymize(text, found, settings, skip)
        return {"text": r.text, "names": {k: code_word(k) for k in {*r.counts, *skip} if k}, "replaced": r.replaced, "counts": r.counts, "remaining": r.remaining, "kept": r.kept,
                "already": r.already, "codes": [{"code": c, "value": v} for c, v in r.codes], "total": len(self.mapping)}

    def r_ai_encode(self, body: dict):
        text, skip, keep = body.get("text", ""), body.get("skip") or [], body.get("keep") or []
        if not isinstance(text, str) or not isinstance(skip, list) or not isinstance(keep, list) or not text.strip():
            raise UnsupportedFormat(msg("Lim inn tekst først."))
        return self._json(HTTPStatus.OK, self._ai_encode(text, extract_text(text), {str(s) for s in skip},
                                                         {str(s) for s in keep}))

    def r_ai_restore(self, body: dict):
        text = body.get("text", "")
        if not isinstance(text, str) or not text.strip():
            raise UnsupportedFormat(msg("Lim inn svaret fra AI-tjenesten først."))
        if not len(self.mapping):
            raise UnsupportedFormat(msg("Programmet har ingen koder å sette tilbake. Koblingen er tømt, eller "
                                        "programmet er startet på nytt. Gjør klar den opprinnelige teksten på nytt."))
        r = self.mapping.restore(text)
        return self._json(HTTPStatus.OK, {"text": r.text, "html": r.html, "replaced": r.replaced, "unknown": r.unknown,
                                          "uncertain": r.uncertain, "unused": r.unused})

    def r_ai_clear(self, body: dict):
        self.mapping.clear()
        return self._json(HTTPStatus.OK, {"total": 0})

    def r_pick_folder(self, body: dict):
        if self.folder_dialog is None:
            return self._json(HTTPStatus.BAD_REQUEST, {"error": msg("Skriv inn stien til mappen.")})
        path = self.folder_dialog()
        return self._json(HTTPStatus.OK, {"path": path or "", "cancelled": not path})

    def r_scan_start(self, body: dict):
        path = str(body.get("path") or "").strip().strip('"')
        if not path:
            raise UnsupportedFormat(msg("Velg eller skriv inn en mappe."))
        return self._json(HTTPStatus.OK, self.state.start_scan(Path(path), bool(body.get("recursive", True))))

    def r_job_status(self, body: dict):
        return self._json(HTTPStatus.OK, self.state.status())

    def r_job_cancel(self, body: dict):
        self.state.cancel()
        return self._json(HTTPStatus.OK, self.state.status())

    def r_batch_file(self, body: dict):
        """Alle funn for én fil i siste skanning (listen i oversikten er forkortet)."""
        return self._json(HTTPStatus.OK, self.state.file_detail(int(body.get("index", -1))))

    def r_report(self, body: dict):
        fmt = str(body.get("format", "html")).lower().lstrip(".")
        include_values = bool(body.get("include_values"))
        batch = self.state.batch_for_report()
        content = render_report(batch, fmt, include_values).encode("utf-8")
        name = f"{tr(msg('skannerapport'))}_{time.strftime('%Y%m%d_%H%M')}.{fmt}"
        return self._deliver(content, name)

    def r_redact_batch(self, body: dict):
        out_dir = str(body.get("out_dir") or "").strip().strip('"')
        if not out_dir and self.state.batch is not None:
            # Standard: «redacted» i den skannede mappen (eller ved siden av ZIP-filen).
            default = default_redact_dir(self.state.batch)
            out_dir = str(default) if default else ""
        if not out_dir:
            raise UnsupportedFormat(msg("Skriv inn mappen der de sladdede kopiene skal lagres."))
        return self._json(HTTPStatus.OK, self.state.start_redact(Path(out_dir), bool(body.get("include_possible", True))))

    def _settings_json(self, s: Settings) -> dict:
        return {**s.to_dict(), "problem": settings_problem(), "patterns_text": format_patterns_text(s.patterns), "path": str(settings_path()),
                "groups": {k: msg(v) for k, v in OPTIONAL_GROUPS.items()}, "examples": examples_json(), "feedback": len(feedback.entries())}

    def r_settings_get(self, body: dict):
        return self._json(HTTPStatus.OK, self._settings_json(load_settings()))

    def r_settings_save(self, body: dict):
        current = load_settings().to_dict()
        current.update({k: body[k] for k in ("allow", "deny", "ignore", "clients", "disabled", "redact_possible", "redact_companies",
                                             "check_updates") if k in body})
        if "patterns_text" in body:
            current["patterns"] = parse_patterns_text(str(body["patterns_text"]))
        s = Settings.from_dict(current)
        check_speed(s.patterns)
        save_settings(s)
        _log("Innstillinger lagret.")
        return self._json(HTTPStatus.OK, self._settings_json(s))

    def r_settings_import(self, body: dict):
        try:
            data = json.loads(str(body.get("content") or ""))
        except json.JSONDecodeError as exc:
            raise ValueError(msg("Filen er ikke gyldig JSON.")) from exc
        incoming = Settings.from_dict(data)
        check_speed(incoming.patterns)
        s = merge(load_settings(), incoming) if body.get("mode") == "merge" else incoming
        save_settings(s)
        _log("Innstillinger importert.")
        return self._json(HTTPStatus.OK, self._settings_json(s))

    def r_settings_export(self, body: dict):
        content = json.dumps(load_settings().to_dict(), ensure_ascii=False, indent=2).encode("utf-8")
        return self._deliver(content, f"redaction-scanner-{tr(msg('innstillinger'))}.json")

    def _deliver(self, content: bytes, name: str):
        """Lagre-dialog i programvinduet, nedlasting i nettleseren."""
        if self.save_dialog is not None:
            target = self.save_dialog(name)
            if not target:
                return self._json(HTTPStatus.OK, {"cancelled": True})
            Path(target).write_bytes(content)
            return self._json(HTTPStatus.OK, {"saved": str(target)})
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(name)}")
        self.end_headers()
        self.wfile.write(content)

    def r_allow_add(self, body: dict):
        text = str(body.get("text") or "").strip()
        if not text:
            raise UnsupportedFormat(msg("Mangler tekst."))
        s = load_settings()
        s = Settings.from_dict({**s.to_dict(), "allow": [*s.allow, text]})
        save_settings(s)
        if isinstance(body.get("finding"), dict):
            # Lokal tilbakemelding uten selve teksten (se feedback.py).
            feedback.record({**body["finding"], "text": text})
        _log("Hvitelisten er oppdatert.")
        return self._json(HTTPStatus.OK, {"allow": len(s.allow), "feedback": len(feedback.entries())})

    def r_deny_add(self, body: dict):
        """Legger markert tekst i svartelisten. Teksten lagres bare i de lokale innstillingene."""
        text = " ".join(str(body.get("text") or "").split())
        if len(text) < 2 or len(text) > 100:
            raise UnsupportedFormat(msg("Marker mellom 2 og 100 tegn."))
        s = load_settings()
        if text.casefold() not in {d.casefold() for d in s.deny}:
            s = Settings.from_dict({**s.to_dict(), "deny": [*s.deny, text]})
            save_settings(s)
        _log("Svartelisten er oppdatert.")
        return self._json(HTTPStatus.OK, {"deny": len(s.deny), "text": text})

    # Lister fra fil (se listimport.py)
    def _list_read(self, length: int):
        """Leser en liste fra en fil og sender forslaget tilbake. Ingenting lagres her."""
        kind = self.headers.get("X-List") or ""
        suffix = Path(unquote(self.headers.get("X-File-Name") or "")).suffix.lower()
        if kind not in LIST_NAMES:
            self._drain(length)
            raise UnsupportedFormat(msg("Ukjent liste."))
        if length > MAX_LIST_BYTES:
            self._drain(length)
            raise UnsupportedFormat(msg("Filen er større enn {mb} MB. Lag en fil med bare listen.", mb=MAX_LIST_BYTES // 2**20))
        with tempfile.TemporaryDirectory(prefix="xlent-light-", ignore_cleanup_errors=True) as tmp:
            name, src = self._receive_file(Path(tmp), length, suffixes={*LIST_SUFFIXES, suffix})
            found = read_list(src, kind)
        existing = {v.casefold() for v in getattr(load_settings(), kind)}
        columns = []
        for c in found.columns:
            new = [v for v in c.values if v.casefold() not in existing]
            # En hviteliste skjuler funn i stedet for å lage dem, så der er vanlige ord uproblematiske.
            risky = {v: r for v in new if (r := risk_reason(v))} if kind != "allow" else {}
            columns.append({
                "label": c.label, "values": [v for v in new if v not in risky],
                "risky": [{"text": v, "reason": r} for v, r in risky.items()],
                "existing": len(c.values) - len(new), "duplicates": c.duplicates, "truncated": c.truncated,
                "short_example": next((v for v in new if kind == "clients" and short_name(v)), ""),
            })
        return self._json(HTTPStatus.OK, {"file_name": name, "list": kind, "columns": columns, "notes": found.notes})

    def r_list_add(self, body: dict):
        """Legger bekreftede oppføringer til i en liste. Det som står der fra før, beholdes."""
        kind, raw = body.get("list"), body.get("values")
        if kind not in LIST_NAMES or not isinstance(raw, list):
            raise UnsupportedFormat(msg("Ukjent liste."))
        values = clean_entries(raw, limit=2 * MAX_ENTRIES)
        if not values:
            raise UnsupportedFormat(msg("Ingen oppføringer å legge til."))
        shorts, skipped = [], []
        if kind == "clients" and body.get("short_names"):
            for s in clean_entries(filter(None, map(short_name, values))):
                (skipped if risk_reason(s) else shorts).append(s)
        s = load_settings()
        old = getattr(s, kind)
        merged = clean_entries([*old, *values, *shorts], limit=10 * MAX_ENTRIES)
        if len(merged) > MAX_ENTRIES:
            raise UnsupportedFormat(msg("{list} ville fått {n} oppføringer. Grensen er {max}. Ingenting er lagt til.",
                                        list=msg(LIST_NAMES[kind]), n=len(merged), max=MAX_ENTRIES))
        save_settings(Settings.from_dict({**s.to_dict(), kind: merged}))
        added = merged[len(old):]
        short_keys = {x.casefold() for x in shorts} - {v.casefold() for v in values}
        n_short = sum(1 for a in added if a.casefold() in short_keys)
        _log(f"{LIST_NAMES[kind]} er oppdatert fra fil.")
        return self._json(HTTPStatus.OK, {"added": added, "names": len(added) - n_short, "shorts": n_short,
                                          "skipped_shorts": skipped, "total": len(merged)})

    def r_patterns_test(self, body: dict):
        return self._json(HTTPStatus.OK, try_patterns(str(body.get("patterns_text") or ""), str(body.get("text") or "")))

    def r_feedback_export(self, body: dict):
        return self._deliver(feedback.export().encode("utf-8"), f"{tr(msg('feiltreff'))}_{time.strftime('%Y%m%d')}.json")

    def r_feedback_clear(self, body: dict):
        feedback.clear()
        return self._json(HTTPStatus.OK, {"feedback": 0})

    # ------------------------------------------------------------ høyreklikk og mappevakt
    def r_instance(self, body: dict):
        """Fra en ny prosess av programmet (se instance.py): åpne filer, vis vinduet eller avslutt."""
        if body.get("quit"):
            self._json(HTTPStatus.OK, {})
            if self.quit_app is not None:
                self.quit_app()
            return None
        self.opener.add([Path(str(p)) for p in body.get("paths") or []])
        if self.show_window is not None and not body.get("minimized"):
            self.show_window()
        return self._json(HTTPStatus.OK, {})

    def r_pulse(self, body: dict):
        """Siden spør jevnlig: skal noe åpnes, og er det noe nytt fra mappevakten?"""
        action = {"kind": "watch"} if self.opener.take_show_watch() else None
        if self.state.status().get("state") != "running" and (paths := self.opener.take()):
            action = self._open(paths)
        w = self.watch.status()
        return self._json(HTTPStatus.OK, {
            "open": action, "watch": {k: w[k] for k in ("enabled", "unseen", "version")}})

    def _open(self, paths: list[Path]) -> dict:
        try:
            if len(paths) == 1 and paths[0].is_file() and paths[0].suffix.lower() != ZIP_SUFFIX:
                # Én fil vises som når den slippes i vinduet: med forhåndsvisning og sladding.
                self.opener.file = paths[0]
                return {"kind": "file", "name": paths[0].name}
            self.state.start_scan(paths, True)
            return {"kind": "scan"}
        except (OSError, UnsupportedFormat) as exc:
            return {"kind": "error", "error": _friendly(exc)}

    def r_open_file(self, body: dict):
        """Innholdet i filen som nettopp ble åpnet utenfra. Siden kan ikke velge sti selv."""
        path, self.opener.file = self.opener.file, None
        if path is None:
            raise UnsupportedFormat(msg("Ingen fil å åpne."))
        if path.suffix.lower() not in SUPPORTED_SUFFIXES:
            raise unsupported(path.suffix.lower())
        if path.stat().st_size > MAX_UPLOAD:
            raise UnsupportedFormat(msg("Filen er større enn {mb} MB.", mb=MAX_UPLOAD // 2**20))
        try:
            content = path.read_bytes()
        except PermissionError as exc:
            raise UnsupportedFormat(msg("Får ikke lest filen. Er den åpen i Word eller Excel, lukk den først.")) from exc
        return self._send(HTTPStatus.OK, content, "application/octet-stream")

    def _watch_json(self) -> dict:
        return {**self.watch.status(), "tray": self.show_window is not None and sys.platform == "win32",
                "autostart": desktop.autostart_enabled(), "autostart_available": desktop.autostart_available()}

    def r_watch_get(self, body: dict):
        if body.get("seen"):
            self.watch.unseen = 0
        return self._json(HTTPStatus.OK, self._watch_json())

    def r_watch_set(self, body: dict):
        self.watch.configure(WatchConfig.from_dict(body))
        _log("Mappevakten er " + ("på." if self.watch.enabled else "av."))
        return self._json(HTTPStatus.OK, self._watch_json())

    def r_watch_open(self, body: dict):
        path = self.watch.run.path_of(int(body.get("id", -1))) if self.watch.run else None
        if path is None:
            raise UnsupportedFormat(msg("Filen er ikke i listen lenger."))
        if not path.exists():
            raise FileNotFoundError(str(path))
        self.opener.add([path], gather=False)
        return self._json(HTTPStatus.OK, {})

    def r_watch_existing(self, body: dict):
        return self._json(HTTPStatus.OK, {"files": self.watch.include_existing()})

    def r_update_check(self, body: dict):
        """Ser etter ny versjon (update.py). Ved oppstart bare når det er slått på; knappen på
        Om-siden spør alltid. Siden venter ikke på svaret før den vises."""
        force = bool(body.get("force"))
        if not force and not load_settings().check_updates:
            return self._json(HTTPStatus.OK, {"off": True, "update": None})
        return self._json(HTTPStatus.OK, update.check(force=force, fetch=self.update_fetch))

    def r_update_open(self, body: dict):
        """Åpner releasesiden i nettleseren. Bare sider for dette repoet."""
        url = str(body.get("url") or "")
        if not update.is_release_page(url):
            raise UnsupportedFormat(msg("Ugyldig lenke."))
        webbrowser.open(url)
        return self._json(HTTPStatus.OK, {})

    def r_autostart_set(self, body: dict):
        desktop.set_autostart(bool(body.get("on")))
        return self._json(HTTPStatus.OK, self._watch_json())

    def _drain(self, length: int) -> None:
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 1 << 20))
            if not chunk:
                break
            remaining -= len(chunk)

    def _receive_file(self, folder: Path, length: int, suffixes=SUPPORTED_SUFFIXES,
                      keep_name: bool = False) -> tuple[str, Path]:
        """Leser en rå filopplasting (application/octet-stream) til disk i biter.
        Filnavnet kommer URL-kodet i X-File-Name; ellers brukes bare endelsen på disk."""
        name = Path(unquote(self.headers.get("X-File-Name") or "").replace("\\", "/")).name
        suffix = Path(name).suffix.lower()
        if suffix not in suffixes:
            self._drain(length)
            raise unsupported(suffix)
        path = folder / (name if keep_name and name not in {".", ".."} else f"opplastet{suffix}")
        remaining = length
        with path.open("wb") as fh:
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 1 << 20))
                if not chunk:
                    raise UnsupportedFormat(msg("Opplastingen ble avbrutt."))
                fh.write(chunk)
                remaining -= len(chunk)
        return name, path

    def _choice(self) -> tuple[set[str], set[str]]:
        """Brukerens avkrysning i funnlisten: verdier som skal stå (skip) og som skal sladdes (add)."""
        raw = unquote(self.headers.get("X-Choice") or "")
        if not raw:
            return set(), set()
        try:
            data = json.loads(raw)
            return ({str(x) for x in data.get("skip", [])}, {str(x) for x in data.get("add", [])})
        except (ValueError, AttributeError, TypeError):
            raise UnsupportedFormat(msg("Valget av funn kunne ikke leses. Analyser dokumentet på nytt.")) from None

    def _send_redacted(self, name: str, src: Path, folder: Path) -> None:
        """Sladder filen og sender kopien tilbake. Ingenting lagres etter svaret."""
        suffix = src.suffix
        dst = folder / f"sladdet{suffix}"
        settings = load_settings()
        skip, add = self._choice()
        # Filen ligger under et midlertidig navn her, så det egentlige navnet må tas med for seg.
        found = find_all(extract(src, name=name), settings)
        targets = targets_from_findings(found, settings.redact_possible, settings.redact_companies, skip, add)
        # Verdier som ellers ville blitt sladdet, men som brukeren har valgt å la stå.
        kept = {t.text for t in targets_from_findings(found, settings.redact_possible, settings.redact_companies)}
        kept -= {t.text for t in targets}
        rep = redact(src, dst, targets=targets)
        report = {
            "replaced": rep.replaced,
            "targets": len(rep.targets),
            "residue": len(rep.residue),
            "kept": len(kept),
            "warnings": rep.warnings,
        }
        if not rep.ok:
            residue = join(rep.residue_where[:10], "; ")
            if len(rep.residue_where) > 10:
                residue = msg("{items} og {n} til", items=residue, n=len(rep.residue_where) - 10)
            return self._json(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                {"error": msg("Sladdingen er ikke komplett, så kopien er ikke lagret. Disse funnene står fortsatt i "
                              "kopien: {where}. Legg dem i hvitelisten hvis de ikke er sensitive, eller meld fra om feilen.",
                              where=residue),
                 "residue": rep.residue_where},
            )
        new_name = copy_name(name, rep.targets)
        report["file_name"] = new_name
        if self.save_dialog is not None:
            # Programvinduet: brukeren velger hvor kopien lagres; ingen nedlasting via nettleseren.
            target = self.save_dialog(new_name)
            if not target:
                return self._json(HTTPStatus.OK, {**report, "cancelled": True})
            target = Path(target)
            if target.resolve() == src.resolve():
                raise UnsupportedFormat(msg("Kopien kan ikke lagres over filen som ble sladdet."))
            shutil.copyfile(dst, target)
            _log(f"Sladdet kopi lagret ({dst.stat().st_size / 1e6:.1f} MB).")
            return self._json(HTTPStatus.OK, {**report, "saved": str(target)})
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(dst.stat().st_size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Redaction-Report", quote(json.dumps(tr_deep(report), ensure_ascii=False)))
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(new_name)}")
        self.end_headers()
        with dst.open("rb") as fh:
            shutil.copyfileobj(fh, self.wfile, 1 << 20)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_close(self) -> None:
        super().server_close()
        self.RequestHandlerClass.watch.close()
        self.RequestHandlerClass.state.close()  # slett midlertidige filer fra ZIP-skanning
        self.RequestHandlerClass.mapping.clear()


def page_url(server: Server) -> str:
    return f"http://{HOST}:{server.server_address[1]}/?key={server.RequestHandlerClass.page_key}"


def serve(port: int = 0, open_browser: bool = True, save_dialog=None, folder_dialog=None) -> Server:
    """Starter den lokale serveren. Med ``save_dialog`` kjører siden som programvindu:
    tilfeldig port, og filer lagres via dialoger i stedet for nedlasting."""
    attrs = {"token": secrets.token_urlsafe(24), "page_key": secrets.token_urlsafe(24),
             "app_mode": save_dialog is not None, "state": BatchState(),
             "mapping": Mapping(),
             "opener": OpenQueue(),
             # Testsiden i nettleseren skal ikke overta oppsettet til det installerte programmet.
             "watch": FolderWatch(persist=save_dialog is not None)}
    if save_dialog is not None:
        attrs["save_dialog"] = staticmethod(save_dialog)
    # I nettleseren åpner serveren systemets mappevelger (nettsiden kan ikke få vite stien selv).
    attrs["folder_dialog"] = staticmethod(folder_dialog or (lambda: dialogs.choose_folder()))
    handler = type("TokenHandler", (Handler,), attrs)
    preferred = port or (0 if save_dialog is not None else PREFERRED_PORT)
    try:
        server = Server((HOST, preferred), handler)
    except OSError:  # porten er opptatt: la systemet velge
        server = Server((HOST, 0), handler)
    url = page_url(server)
    if save_dialog is None:
        print(f"{APP_NAME} testside: {url}  (Ctrl+C for å avslutte)")
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    return server


def main() -> int:
    no_browser = "--no-browser" in sys.argv
    port = 0
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    server = serve(port, open_browser=not no_browser)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


# Siden ligger i web/index.html (følger med pakken og PyInstaller-bygget som datafil).
WEB = resources.files("xlent_scanner_light") / "web"
PAGE = (WEB / "index.html").read_text(encoding="utf-8")
LOGO = (WEB / "logo.svg").read_bytes()

if __name__ == "__main__":
    sys.exit(main())
