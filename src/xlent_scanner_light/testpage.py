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
from pathlib import Path
from urllib.parse import quote, unquote

from xlent_scanner_light import __version__
from xlent_scanner_light.extract import (
    SUPPORTED_SUFFIXES,
    UnsupportedFormat,
    extract,
    extract_text,
)
from xlent_scanner_light.names import detect_names
from xlent_scanner_light.patterns import CATEGORIES, detect_patterns
from xlent_scanner_light.redact import redact

MAX_UPLOAD = 250 * 1024 * 1024
# Så mange tekstblokker vises i dokumentvisningen; alle analyseres uansett.
MAX_SHOWN_BLOCKS = 3000
HOST = "127.0.0.1"
# Fast port når den er ledig, slik at en gammel fane etter omstart får en forståelig melding
# (last inn på nytt) i stedet for «fikk ikke kontakt».
PREFERRED_PORT = 8765


def analyze_document(doc) -> dict:
    names = detect_names(doc)
    patterns = detect_patterns(doc)
    findings = [
        {
            "category": "Navn",
            "kind": "name",
            "text": f.text,
            "level": "sikker" if f.level == "sure" else "mulig",
            "score": f.score,
            "location": f.location,
            "signals": [{"name": n, "weight": w} for n, w in f.signals],
            "reason": "",
            "block": f.block_index,
            "start": f.start,
            "end": f.end,
        }
        for f in names
    ] + [
        {
            "category": CATEGORIES[p.category],
            "kind": "email" if p.category == "email" else "other",
            "text": p.text,
            "level": "sikker" if p.level == "sure" else "mulig",
            "score": None,
            "location": p.location,
            "signals": [],
            "reason": p.reason,
            "block": p.block_index,
            "start": p.start,
            "end": p.end,
        }
        for p in patterns
    ]
    findings.sort(key=lambda f: (f["block"], f["start"]))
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
            [f"Dokumentet har {len(doc.blocks)} tekstblokker. Alle er analysert, men bare de første {MAX_SHOWN_BLOCKS} vises."]
            if len(doc.blocks) > MAX_SHOWN_BLOCKS
            else []
        ),
        "format": doc.format,
        "findings": findings,
        "blocks": blocks,
        "summary": {
            "names_sure": sum(1 for f in names if f.level == "sure"),
            "names_possible": sum(1 for f in names if f.level == "possible"),
            "other": {
                label: sum(1 for p in patterns if CATEGORIES[p.category] == label)
                for label in CATEGORIES.values()
                if any(CATEGORIES[p.category] == label for p in patterns)
            },
        },
    }


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "xlent-light-test"
    token: str = ""
    # I programvinduet: funksjon som viser en lagre-dialog og returnerer valgt sti (eller None).
    save_dialog = None
    app_mode: bool = False

    def log_message(self, fmt, *args):  # ingen logging av innhold
        pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in {"127.0.0.1", "localhost"}

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._host_ok():
            return self._send(HTTPStatus.FORBIDDEN, b"Forbidden", "text/plain")
        if self.path.split("?")[0] != "/":
            return self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
        page = PAGE.replace("__TOKEN__", self.token).replace("__VERSION__", __version__)
        page = page.replace("__APP__", "true" if self.app_mode else "false")
        page = page.replace("__TITLE__", "XLENT scanner light" if self.app_mode else "XLENT scanner light – testside")
        page = page.replace("__SUFFIXES__", ", ".join(sorted(SUPPORTED_SUFFIXES)))
        self._send(HTTPStatus.OK, page.encode("utf-8"), "text/html; charset=utf-8")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not self._host_ok() or not secrets.compare_digest(self.headers.get("X-Token", ""), self.token):
            self._drain(length)
            _log("Avvist forespørsel: siden er fra en tidligere oppstart, eller kom fra en annen side.")
            return self._json(
                HTTPStatus.FORBIDDEN,
                {"error": "Siden hører til en tidligere oppstart av testsiden. Last inn siden på nytt (F5)."},
            )
        if length > MAX_UPLOAD:
            self._drain(length)  # les ut hele forespørselen, ellers ser nettleseren et brutt samband
            _log(f"Avvist: filen er {length / 1e6:.1f} MB (grense {MAX_UPLOAD // 2**20} MB).")
            return self._json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": f"Filen er større enn {MAX_UPLOAD // 2**20} MB."}
            )
        started = time.monotonic()
        try:
            if self.path == "/analyze-text":
                body = self.rfile.read(length)
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    return self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Forventet JSON."})
                text = json.loads(body.decode("utf-8")).get("text", "")
                return self._json(HTTPStatus.OK, analyze_document(extract_text(text)))
            if self.path in {"/analyze-file", "/redact-file"}:
                # Filen strømmes rett til en midlertidig mappe og slettes når svaret er sendt.
                with tempfile.TemporaryDirectory(prefix="xlent-light-", ignore_cleanup_errors=True) as tmp:
                    name, src = self._receive_file(Path(tmp), length)
                    if self.path == "/redact-file":
                        return self._send_redacted(name, src, Path(tmp))
                    result = analyze_document(extract(src))
                    result["file_name"] = name
                # Svaret sendes først når den midlertidige mappen er slettet.
                return self._json(HTTPStatus.OK, result)
            self._drain(length)
        except UnsupportedFormat as exc:
            _log(f"{self.path}: {exc}")
            return self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:  # vis feilen i siden, ikke krasj serveren
            # Bare feiltype og sted logges, aldri innhold fra dokumentet.
            tb = traceback.extract_tb(exc.__traceback__)[-1]
            _log(f"{self.path}: FEIL {type(exc).__name__} i {Path(tb.filename).name}:{tb.lineno} ({length / 1e6:.1f} MB)")
            return self._json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": f"Kunne ikke lese filen ({type(exc).__name__}). Se vinduet der testsiden kjører."},
            )
        finally:
            if self.path in {"/analyze-text", "/analyze-file", "/redact-file"}:
                _log(f"{self.path}: {length / 1e6:.1f} MB på {time.monotonic() - started:.2f} s")
        return self._json(HTTPStatus.NOT_FOUND, {"error": "Ukjent adresse."})

    def _drain(self, length: int) -> None:
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 1 << 20))
            if not chunk:
                break
            remaining -= len(chunk)

    def _receive_file(self, folder: Path, length: int) -> tuple[str, Path]:
        """Leser en rå filopplasting (application/octet-stream) til disk i biter.
        Filnavnet kommer URL-kodet i X-File-Name; bare endelsen brukes på disk."""
        name = Path(unquote(self.headers.get("X-File-Name") or "")).name
        suffix = Path(name).suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            self._drain(length)
            raise UnsupportedFormat(f"Filtypen {suffix or '(ingen)'} støttes ikke.")
        path = folder / f"opplastet{suffix}"
        remaining = length
        with path.open("wb") as fh:
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 1 << 20))
                if not chunk:
                    raise UnsupportedFormat("Opplastingen ble avbrutt.")
                fh.write(chunk)
                remaining -= len(chunk)
        return name, path

    def _send_redacted(self, name: str, src: Path, folder: Path) -> None:
        """Sladder filen og sender kopien tilbake. Ingenting lagres etter svaret."""
        suffix = src.suffix
        dst = folder / f"sladdet{suffix}"
        rep = redact(src, dst)
        report = {
            "replaced": rep.replaced,
            "targets": len(rep.targets),
            "residue": len(rep.residue),
            "warnings": rep.warnings,
        }
        if not rep.ok:
            return self._json(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                {"error": f"Sladdingen er ikke komplett: {len(rep.residue)} funn finnes fortsatt i kopien. Filen er ikke sendt."},
            )
        stem = Path(name).stem
        if self.save_dialog is not None:
            # Programvinduet: brukeren velger hvor kopien lagres; ingen nedlasting via nettleseren.
            target = self.save_dialog(f"{stem}_sladdet{suffix}")
            if not target:
                return self._json(HTTPStatus.OK, {**report, "cancelled": True})
            target = Path(target)
            if target.resolve() == src.resolve():
                raise UnsupportedFormat("Kopien kan ikke lagres over filen som ble sladdet.")
            shutil.copyfile(dst, target)
            _log(f"Sladdet kopi lagret ({dst.stat().st_size / 1e6:.1f} MB).")
            return self._json(HTTPStatus.OK, {**report, "saved": str(target)})
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(dst.stat().st_size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Redaction-Report", quote(json.dumps(report, ensure_ascii=False)))
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(stem + '_sladdet' + suffix)}")
        self.end_headers()
        with dst.open("rb") as fh:
            shutil.copyfileobj(fh, self.wfile, 1 << 20)


def serve(port: int = 0, open_browser: bool = True, save_dialog=None) -> ThreadingHTTPServer:
    """Starter den lokale serveren. Med ``save_dialog`` kjører siden som programvindu:
    tilfeldig port, og sladdede kopier lagres via en lagre-dialog i stedet for nedlasting."""
    attrs = {"token": secrets.token_urlsafe(24), "app_mode": save_dialog is not None}
    if save_dialog is not None:
        attrs["save_dialog"] = staticmethod(save_dialog)
    handler = type("TokenHandler", (Handler,), attrs)
    preferred = port or (0 if save_dialog is not None else PREFERRED_PORT)
    try:
        server = ThreadingHTTPServer((HOST, preferred), handler)
    except OSError:  # porten er opptatt: la systemet velge
        server = ThreadingHTTPServer((HOST, 0), handler)
    url = f"http://{HOST}:{server.server_address[1]}/"
    if save_dialog is None:
        print(f"XLENT scanner light testside: {url}  (Ctrl+C for å avslutte)")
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


PAGE = """<!DOCTYPE html>
<html lang="no"><head><meta charset="utf-8">
<title>__TITLE__</title>
<style>
:root { --ink:#1d2330; --muted:#5d6675; --line:#d9dde4; --bg:#f6f7f9; --accent:#0b5cad; --name:#ffe08a; --possible:#fff3c9; --email:#cfe8ff; }
* { box-sizing:border-box; }
body { margin:0; font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; color:var(--ink); background:var(--bg); }
header { padding:16px 28px; background:#fff; border-bottom:1px solid var(--line); display:flex; align-items:baseline; gap:12px; }
header h1 { margin:0; font-size:18px; } header span { color:var(--muted); font-size:13px; }
main { display:grid; grid-template-columns: minmax(320px, 1fr) minmax(420px, 1.3fr); gap:20px; padding:20px 28px; }
section { background:#fff; border:1px solid var(--line); border-radius:8px; padding:16px; }
h2 { font-size:15px; margin:0 0 10px; }
textarea { width:100%; min-height:260px; font:14px/1.45 ui-monospace,Consolas,monospace; border:1px solid var(--line); border-radius:6px; padding:10px; }
button { background:var(--accent); color:#fff; border:0; border-radius:6px; padding:8px 14px; font-weight:600; cursor:pointer; }
.row { display:flex; gap:10px; align-items:center; margin-top:10px; flex-wrap:wrap; }
.drop { margin-top:14px; border:2px dashed var(--line); border-radius:8px; padding:18px; text-align:center; color:var(--muted); }
.drop.over { border-color:var(--accent); color:var(--accent); }
.note { color:var(--muted); font-size:13px; }
.summary { display:flex; gap:10px; margin-bottom:12px; flex-wrap:wrap; }
.pill { border:1px solid var(--line); border-radius:999px; padding:3px 10px; font-size:13px; }
.warn { background:#fff4e5; border:1px solid #f0c27b; border-radius:6px; padding:8px 10px; margin-bottom:10px; font-size:14px; }
.err { background:#fdecec; border-color:#e9a3a3; }
table { width:100%; border-collapse:collapse; font-size:14px; }
th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
th { color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; letter-spacing:.03em; }
.sig { color:var(--muted); font-size:12.5px; }
.pos { color:#1f7a3a; } .neg { color:#b42318; }
mark.name { background:var(--name); padding:0 2px; border-radius:3px; }
mark.name.possible { background:var(--possible); outline:1px dashed #d4a72c; }
mark.email { background:var(--email); padding:0 2px; border-radius:3px; }
mark.other { background:#f8c9c4; padding:0 2px; border-radius:3px; }
mark.other.possible, mark.email.possible { outline:1px dashed #b5473a; }
.doc { max-height:380px; overflow:auto; border:1px solid var(--line); border-radius:6px; padding:8px 10px; margin-top:12px; font-size:14px; }
.doc div { padding:1px 0; } .doc .loc { color:var(--muted); font-size:11px; margin-right:8px; }
.empty { color:var(--muted); }
</style></head>
<body>
<header><h1>__TITLE__</h1><span>v__VERSION__ · alt kjøres lokalt på denne maskinen</span></header>
<main>
<section>
  <h2>Lim inn tekst</h2>
  <textarea id="text" placeholder="Lim inn tekst her ..."></textarea>
  <div class="row"><button id="btn-text">Analyser tekst</button><span class="note">Teksten sendes bare til denne maskinen (127.0.0.1).</span></div>
  <div class="drop" id="drop">Slipp en fil her, eller <label style="color:var(--accent);cursor:pointer;text-decoration:underline">velg fil<input id="file" type="file" hidden></label><br><span class="note">Støttet: __SUFFIXES__</span></div>
</section>
<section>
  <h2>Funn</h2>
  <div id="result"><p class="empty">Ingen analyse ennå.</p></div>
</section>
</main>
<script>
const TOKEN = "__TOKEN__";
const APP = __APP__;
const result = document.getElementById("result");
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function render(data, label) {
  if (data.error) { result.innerHTML = `<div class="warn err">${esc(data.error)}</div>`; return; }
  const s = data.summary;
  let h = `<div class="summary"><span class="pill">${esc(label)}</span><span class="pill">Navn, sikre: ${s.names_sure}</span><span class="pill">Navn, mulige: ${s.names_possible}</span>` + Object.entries(s.other).map(([k, v]) => `<span class="pill">${esc(k)}: ${v}</span>`).join("") + `</div>`;
  if (data.status === "not_checked") h += `<div class="warn">Ikke kontrollert.</div>`;
  for (const w of data.warnings) h += `<div class="warn">${esc(w)}</div>`;
  if (!data.findings.length) h += `<p class="empty">Ingen funn.</p>`;
  else {
    h += `<table><thead><tr><th>Funn</th><th>Type</th><th>Nivå</th><th>Hvor</th><th>Begrunnelse</th></tr></thead><tbody>`;
    for (const f of data.findings) {
      const sig = f.signals.map(x => `<span class="${x.weight >= 0 ? "pos" : "neg"}">${esc(x.name)} (${x.weight > 0 ? "+" : ""}${x.weight})</span>`).join(", ");
      h += `<tr><td><b>${esc(f.text)}</b></td><td>${esc(f.category)}</td><td>${esc(f.level)}${f.score !== null ? ` (${f.score})` : ""}</td><td class="sig">${esc(f.location)}</td><td class="sig">${sig || esc(f.reason)}</td></tr>`;
    }
    h += `</tbody></table>`;
  }
  h += `<div class="doc">` + data.blocks.map(b => `<div><span class="loc">${esc(b.location)}</span>${b.html}</div>`).join("") + `</div>`;
  result.innerHTML = h;
}
async function post(path, body, headers, label) {
  result.innerHTML = `<p class="empty">Analyserer ...</p>`;
  let r;
  try {
    r = await fetch(path, { method: "POST", body, headers: { "X-Token": TOKEN, ...headers } });
  } catch (e) {
    render({ error: APP ? `Fikk ikke kontakt med programmets motor (${e.message}). Start programmet på nytt.`
      : `Fikk ikke kontakt med testsiden (${e.message}). Kjører vinduet med testsiden fortsatt? Er den startet på nytt, bruk fanen som åpnet seg sist, eller last inn siden på nytt.` }, label);
    return false;
  }
  let data;
  try { data = await r.json(); }
  catch (e) { data = { error: `Uventet svar (HTTP ${r.status}).` }; }
  render(data, label);
  return r.ok;
}
document.getElementById("btn-text").onclick = () =>
  post("/analyze-text", JSON.stringify({ text: document.getElementById("text").value }), { "Content-Type": "application/json" }, "Innlimt tekst");
let lastFile = null;
const MAX_MB = 250;
async function readFile(file) {
  // Les filen før sending. Filer i OneDrive som ikke er lastet ned, eller som endres mens de
  // lastes opp, gir ellers en uforståelig nettverksfeil i nettleseren.
  if (file.size > MAX_MB * 1024 * 1024) throw new Error(`Filen er ${(file.size / 1048576).toFixed(1)} MB. Grensen er ${MAX_MB} MB.`);
  try { await file.slice(0, 1).arrayBuffer(); await file.slice(Math.max(0, file.size - 1)).arrayBuffer(); return file; }
  catch (e) { throw new Error(`Nettleseren fikk ikke lest filen (${e.name}). Ligger den i OneDrive eller SharePoint uten å være lastet ned? Høyreklikk filen og velg «Behold alltid på denne enheten», eller kopier den til en lokal mappe. Er den åpen i Word eller Excel, lukk den først.`); }
}
const fileHeaders = f => ({ "Content-Type": "application/octet-stream", "X-File-Name": encodeURIComponent(f.name) });
async function sendFile(file) {
  try { lastFile = await readFile(file); }
  catch (e) { render({ error: e.message }, file.name); return; }
  post("/analyze-file", lastFile, fileHeaders(lastFile), file.name).then(() => {
    if (!result.querySelector(".err")) result.insertAdjacentHTML("afterbegin",
      `<p><button id="btn-redact">${APP ? "Sladd og lagre kopi" : "Sladd og last ned kopi"}</button> <span class="note" id="redact-note">Originalen endres ikke. «Mulige» funn sladdes også.</span></p>`);
    const b = document.getElementById("btn-redact"); if (b) b.onclick = redactFile;
  });
}
async function redactFile() {
  const note = document.getElementById("redact-note");
  note.textContent = "Sladder ...";
  try {
    const r = await fetch("/redact-file", { method: "POST", body: lastFile, headers: { "X-Token": TOKEN, ...fileHeaders(lastFile) } });
    // I programvinduet åpnes en lagre-dialog; svaret kommer når brukeren har valgt.
    if (!r.ok) { note.textContent = (await r.json()).error; return; }
    if (APP) {
      const rep = await r.json();
      note.textContent = rep.cancelled ? "Avbrutt. Ingen fil er lagret."
        : `Lagret: ${rep.saved}. ${rep.replaced} erstatninger, kontrollert uten rester.` + (rep.warnings || []).map(w => " " + w).join("");
      return;
    }
    const rep = JSON.parse(decodeURIComponent(r.headers.get("X-Redaction-Report") || "%7B%7D"));
    const blob = await r.blob();
    const a = document.createElement("a");
    const dot = lastFile.name.lastIndexOf(".");
    a.href = URL.createObjectURL(blob);
    a.download = lastFile.name.slice(0, dot) + "_sladdet" + lastFile.name.slice(dot);
    a.click();
    note.textContent = `Ferdig: ${rep.replaced} erstatninger, kontrollert uten rester.` + (rep.warnings || []).map(w => " " + w).join("");
  } catch (e) { note.textContent = "Sladdingen feilet."; }
}
document.getElementById("file").onchange = e => e.target.files[0] && sendFile(e.target.files[0]);
const drop = document.getElementById("drop");
drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); e.dataTransfer.files[0] && sendFile(e.dataTransfer.files[0]); };
</script>
</body></html>
"""

if __name__ == "__main__":
    sys.exit(main())
