"""Tilbakemelding om feiltreff, uten dokumentinnhold.

Når brukeren merker et funn som «Ikke sensitivt», lagres en beskrivelse av funnet lokalt:
kategori, nivå, begrunnelse og signaler, og *formen* på teksten («Aaaa Aaaaaaaa» for
«Kari Nordmann», «aaa/aaaa/a/9Aa…»), men ikke selve teksten eller noe fra dokumentet rundt.
Filen kan eksporteres og sendes til utviklerne. Den forlater aldri maskinen av seg selv.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from xlent_scanner_light import __version__
from xlent_scanner_light.i18n import Msg, msg
from xlent_scanner_light.settings import app_data_dir

FILE_NAME = "tilbakemelding.jsonl"
MAX_ENTRIES = 2000
MAX_SHAPE = 80


def feedback_path() -> Path:
    return app_data_dir() / FILE_NAME


def shape(text: str) -> str:
    """Tegnklasser i stedet for tegn: store bokstaver blir A, små a, sifre 9.
    Tegnsetting og mellomrom beholdes, fordi de forteller mye om hvorfor noe ble et treff."""
    out = re.sub(r"[^\W\d_]", lambda m: "A" if m.group(0).isupper() else "a", text)
    out = re.sub(r"\d", "9", out)
    out = " ".join(out.split())
    return out if len(out) <= MAX_SHAPE else out[:MAX_SHAPE] + "…"


def without_quotes(text: str) -> str:
    """Begrunnelser kan sitere dokumentet, f.eks. kolonneoverskriften i «kolonne «...»»."""
    if isinstance(text, Msg) and text.args:
        # Verdiene i anførselstegn byttes ut før teksten settes sammen, så det virker på alle språk.
        quoted = set(re.findall(r"\{(\w+)\}", " ".join(re.findall(r"«[^»]*»", text.template))))
        return msg(text.template, **{k: "…" if k in quoted else without_quotes(v) if isinstance(v, str) else v
                                     for k, v in text.args.items()})
    if isinstance(text, Msg):
        return text  # en fast tekst siterer ikke dokumentet
    return re.sub(r"«.*»", "«…»", text, flags=re.DOTALL)


def _location_kind(location: str) -> str:
    """Bare typen plassering («Side», «Avsnitt», «Ark», «Topptekst»), ikke nummer eller arknavn."""
    m = re.match(r"[^\W\d_]+", location or "")
    return m.group(0) if m else ""


def record(finding: dict) -> dict:
    """Lagrer én tilbakemelding. ``finding`` har feltene fra testsidens funnliste."""
    text = str(finding.get("text") or "")
    signals = finding.get("signals") or []
    category = str(finding.get("key") or finding.get("category") or "")
    entry = {
        "time": time.strftime("%Y-%m-%d %H:%M"),
        "version": __version__,
        # Navnet på et eget mønster kan være et kunde- eller prosjektnavn.
        "category": "custom" if category.startswith(("custom:", "Egendefinert")) else category[:60],
        "level": str(finding.get("level") or "")[:20],
        "score": finding.get("score") if isinstance(finding.get("score"), (int, float)) else None,
        "reason": without_quotes(str(finding.get("reason") or ""))[:200],
        "signals": [
            {"name": without_quotes(str(s.get("name", "")))[:80], "weight": s.get("weight")}
            for s in signals[:20] if isinstance(s, dict)
        ],
        "shape": shape(text),
        "length": len(text),
        "location_kind": _location_kind(str(finding.get("location") or "")),
        "format": str(finding.get("format") or "")[:10],
    }
    p = feedback_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    lines = (lines + [json.dumps(entry, ensure_ascii=False)])[-MAX_ENTRIES:]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return entry


def entries() -> list[dict]:
    p = feedback_path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def export() -> str:
    data = entries()
    return json.dumps({
        "tool": "XLENT scanner light",
        "version": __version__,
        "exported": time.strftime("%Y-%m-%d %H:%M"),
        "note": "Feiltreff merket «Ikke sensitivt». Inneholder ikke dokumenttekst, bare formen på treffet.",
        "count": len(data),
        "false_positives": data,
    }, ensure_ascii=False, indent=2)


def clear() -> None:
    feedback_path().unlink(missing_ok=True)
