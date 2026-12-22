"""Rapporter fra en skanning: JSON, CSV og HTML.

Funnverdiene maskeres som standard (f.eks. «Ka** No*****»), slik at rapporten ikke
selv blir et dokument med sensitiv informasjon. ``include_values=True`` tar dem med.
Stier vises relativt til det som ble skannet; full sti til mappen står ikke i rapporten.
"""
from __future__ import annotations

import csv
import html
import io
import json
import time
from pathlib import Path

from xlent_scanner_light import __version__, risk
from xlent_scanner_light.feedback import without_quotes
from xlent_scanner_light.scan import BatchResult, Finding

LEVEL_TEXT = {"sure": "sikker", "possible": "mulig"}
_COLORS = {"grønn": "#1f7a3a", "gul": "#a86b00", "rød": "#b42318", "svart": "#111"}


def mask(text: str) -> str:
    """Viser bare begynnelsen av hvert ord; resten erstattes med stjerner."""
    out = []
    for word in text.split(" "):
        n = len(word)
        keep = 0 if n <= 3 else 1 if n <= 6 else 2
        out.append(word[:keep] + "*" * (n - keep))
    return " ".join(out)


def _value(f: Finding, include_values: bool) -> str:
    return f.text if include_values else mask(f.text)


def _reason(f: Finding, include_values: bool) -> str:
    text = f.reason or ", ".join(f"{n} ({w:+g})" for n, w in f.signals)
    return text if include_values else without_quotes(text)


def build(batch: BatchResult, include_values: bool = False) -> dict:
    return {
        "tool": "XLENT scanner light",
        "version": __version__,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": batch.source,
        "values_included": include_values,
        "risk": batch.risk,
        "risk_summary": risk.SUMMARY[batch.risk],
        "risk_counts": batch.risk_counts(),
        "seconds": batch.seconds,
        "cancelled": batch.cancelled,
        "files": [
            {
                "file": f.rel,
                "format": f.format,
                "size": f.size,
                "status": f.status,
                "error": f.error,
                "warnings": f.warnings,
                "risk": f.risk,
                "action": risk.ACTION[f.risk],
                "counts": f.counts(),
                "findings": [
                    {
                        "category": x.label,
                        "value": _value(x, include_values),
                        "level": LEVEL_TEXT.get(x.level, x.level),
                        "severity": x.severity,
                        "location": x.location,
                        "reason": _reason(x, include_values),
                    }
                    for x in f.findings
                ],
            }
            for f in batch.files
        ],
        "skipped": [{"file": s.rel, "reason": s.reason} for s in batch.skipped],
    }


def to_json(batch: BatchResult, include_values: bool = False) -> str:
    return json.dumps(build(batch, include_values), ensure_ascii=False, indent=2)


def _cell(value) -> str:
    """Hindrer at regneark tolker en celle som formel (CSV-injeksjon)."""
    s = str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


CSV_HEADER = ["Fil", "Risiko", "Kategori", "Verdi", "Nivå", "Alvorlighet", "Hvor", "Begrunnelse"]


def to_csv(batch: BatchResult, include_values: bool = False) -> str:
    """Én rad per funn; filer uten funn får én rad. Semikolon og BOM, slik at Excel åpner den riktig."""
    data = build(batch, include_values)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(CSV_HEADER)
    for f in data["files"]:
        if not f["findings"]:
            note = f["error"] or ("Ikke kontrollert" if f["status"] == "not_checked" else "Ingen funn")
            w.writerow([_cell(v) for v in (f["file"], f["risk"], "", "", "", "", "", note)])
        for x in f["findings"]:
            w.writerow([_cell(v) for v in (f["file"], f["risk"], x["category"], x["value"], x["level"],
                                           x["severity"], x["location"], x["reason"])])
    for s in data["skipped"]:
        w.writerow([_cell(v) for v in (s["file"], "hoppet over", "", "", "", "", "", s["reason"])])
    return "\ufeff" + buf.getvalue()


def to_html(batch: BatchResult, include_values: bool = False) -> str:
    data = build(batch, include_values)
    e = html.escape

    def badge(level: str) -> str:
        return f'<span class="b" style="background:{_COLORS[level]}">{e(level)}</span>'

    rows = []
    for f in sorted(data["files"], key=lambda f: (-risk.order(f["risk"]), f["file"])):
        counts = ", ".join(f"{e(k)}: {v}" for k, v in f["counts"].items()) or "Ingen funn"
        if f["error"]:
            counts = e(f["error"])
        elif f["status"] == "not_checked":
            counts += " · ikke kontrollert (ingen tekst funnet)"
        detail = ""
        if f["findings"]:
            detail = "<details><summary>Vis funn</summary><table class='in'><tr><th>Kategori</th><th>Verdi</th><th>Nivå</th><th>Hvor</th><th>Begrunnelse</th></tr>" + "".join(
                f"<tr><td>{e(x['category'])}</td><td><code>{e(x['value'])}</code></td><td>{e(x['level'])}</td>"
                f"<td>{e(x['location'])}</td><td class='m'>{e(x['reason'])}</td></tr>"
                for x in f["findings"]
            ) + "</table></details>"
        rows.append(f"<tr><td>{e(f['file'])}</td><td>{badge(f['risk'])}</td><td>{counts}{detail}</td></tr>")
    skipped = ""
    if data["skipped"]:
        skipped = "<h2>Hoppet over</h2><table><tr><th>Fil</th><th>Årsak</th></tr>" + "".join(
            f"<tr><td>{e(s['file'])}</td><td>{e(s['reason'])}</td></tr>" for s in data["skipped"]
        ) + "</table>"
    counts = " · ".join(f"{badge(k)} {v}" for k, v in data["risk_counts"].items())
    values_note = ("Funnverdiene står i klartekst. Behandle rapporten som sensitiv." if include_values
                   else "Funnverdiene er maskert.")
    return f"""<!DOCTYPE html>
<html lang="no"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Skannerapport – {e(data['source'])}</title>
<style>
body {{ font:14px/1.5 system-ui,"Segoe UI",sans-serif; color:#1d2330; margin:24px; }}
h1 {{ font-size:20px; margin:0 0 4px; }} h2 {{ font-size:16px; margin-top:24px; }}
.m {{ color:#5d6675; font-size:12.5px; }}
table {{ border-collapse:collapse; width:100%; }} th, td {{ text-align:left; padding:5px 8px; border-bottom:1px solid #d9dde4; vertical-align:top; }}
th {{ font-size:12px; color:#5d6675; text-transform:uppercase; }}
table.in {{ margin-top:6px; font-size:13px; }}
.b {{ color:#fff; border-radius:999px; padding:1px 8px; font-size:12px; }}
</style></head><body>
<h1>Skannerapport: {e(data['source'])}</h1>
<p class="m">XLENT scanner light {e(data['version'])} · {e(data['created'])} · {len(data['files'])} filer på {data['seconds']} s · {e(values_note)}</p>
<p>Samlet: {badge(data['risk'])} {e(data['risk_summary'])}</p>
<p>{counts}</p>
{"<p><b>Skanningen ble avbrutt.</b> Rapporten gjelder bare filene som ble skannet.</p>" if data["cancelled"] else ""}
<table><tr><th>Fil</th><th>Risiko</th><th>Funn</th></tr>{"".join(rows)}</table>
{skipped}
<p class="m">Verktøyet finner ikke alt. Les gjennom dokumentene før deling.</p>
</body></html>
"""


FORMATS = {".json": to_json, ".csv": to_csv, ".html": to_html, ".htm": to_html}
MEDIA = {".json": "application/json", ".csv": "text/csv", ".html": "text/html", ".htm": "text/html"}


def render(batch: BatchResult, fmt: str, include_values: bool = False) -> str:
    fmt = fmt if fmt.startswith(".") else "." + fmt
    if fmt not in FORMATS:
        raise ValueError(f"Ukjent rapportformat {fmt}. Bruk .html, .csv eller .json.")
    return FORMATS[fmt](batch, include_values)


def write_report(batch: BatchResult, path: str | Path, include_values: bool = False) -> Path:
    p = Path(path)
    p.write_text(render(batch, p.suffix.lower(), include_values), encoding="utf-8", newline="")
    return p
