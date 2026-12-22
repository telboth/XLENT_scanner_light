"""Ferdige eksempler for «Egne mønstre», og prøving av mønstre mot en tekst før de lagres.

Et eksempel skal dekke noe programmet ikke finner selv. Verdiene er oppdiktede: britiske
telefonnumre er fra Ofcoms serier for film og TV, og ID-numrene er ugyldige (feil
kontrollsiffer, eller en serie som aldri tildeles).
"""
from __future__ import annotations

import html

from xlent_scanner_light.business import match_pattern
from xlent_scanner_light.extract import extract_text
from xlent_scanner_light.i18n import msg, tr
from xlent_scanner_light.patterns import CATEGORIES, detect_patterns
from xlent_scanner_light.settings import CustomPattern, parse_patterns_text

EXAMPLES = [
    {
        "name": "Britisk telefonnummer",
        "regex": r"\b0(?:7\d{3} ?\d{3} ?\d{3}|2\d ?\d{4} ?\d{4}|1\d{2} ?\d{3} ?\d{4}|1\d{3} ?\d{6})\b",
        "severity": "gul",
        "samples": ["020 7946 0123", "07700 900123", "0113 496 0123"],
        "help": "Nummer skrevet uten landkode: 0 først, så 10 siffer. Numre med +44 finner programmet selv.",
    },
    {
        "name": "Tysk skattenummer (Steuer-ID)",
        "regex": r"\b(?:Steuer-?ID(?:Nr)?|IdNr|(?:Steuer-?)?Identifikationsnummer)\b[.:]? ?\d{2} ?\d{3} ?\d{3} ?\d{3}\b",
        "severity": "svart",
        "samples": ["Steuer-ID: 12 345 678 901", "IdNr. 12345678901"],
        "help": "Det nærmeste Tyskland har et personnummer. 11 siffer uten særpreg, så ordet foran må være med. "
                "Ellers ville norske kontonumre også gitt treff.",
    },
    {
        "name": "Tysk trygdenummer",
        "regex": r"\b\d{2} ?[0-3]\d[01]\d{3} ?[A-Z] ?\d{3}\b",
        "severity": "svart",
        "samples": ["12 010190 M 013", "12010190M013"],
        "help": "To siffer, fødselsdato, én bokstav og tre siffer (Sozialversicherungsnummer).",
    },
    {
        "name": "Britisk trygdenummer (NI number)",
        "regex": r"\b[A-Z]{2} ?\d{2} ?\d{2} ?\d{2} ?[A-D]\b",
        "severity": "svart",
        "samples": ["QQ 12 34 56 A", "QQ123456A"],
        "help": "To bokstaver, seks siffer og en bokstav fra A til D.",
    },
    {
        "name": "Amerikansk personnummer (SSN)",
        "regex": r"\b\d{3}-\d{2}-\d{4}\b",
        "severity": "svart",
        "samples": ["987-65-4321"],
        "help": "Tre, to og fire siffer med bindestrek mellom.",
    },
    {
        "name": "Prosjektkode",
        "regex": r"\bPRJ-\d{4}\b",
        "severity": "rød",
        "samples": ["PRJ-2041"],
        "help": "Bytt ut PRJ med bokstavene dere bruker, og 4 med antall siffer.",
    },
    {
        "name": "Kundenummer",
        "regex": r"\b(?:kunde?(?:nr|nummer)|customer (?:no|number))\b[.:]? ?\d{4,8}\b",
        "severity": "gul",
        "samples": ["Kundenr. 104522", "kundenummer: 20417"],
        "help": "Ord som «kundenr» og «customer no», så 4 til 8 siffer. Bytt ut ordet for ansattnummer, avtalenummer og så videre.",
    },
]

MAX_TEST_CHARS = 20_000
MAX_SHOWN_HITS = 20


def examples_json() -> list[dict]:
    """Eksemplene på språket i grensesnittet."""
    out = []
    for e in EXAMPLES:
        name = tr(msg(e["name"]))
        out.append({**e, "name": name, "help": tr(msg(e["help"])), "line": f"{name} | {e['regex']} | {tr(msg(e['severity']))}"})
    return out


def try_patterns(patterns_text: str, text: str) -> dict:
    """Prøver mønstrene på en tekst uten å lagre noe. Viser også hva programmet finner selv,
    slik at brukeren ser når et eget mønster er unødvendig."""
    if len(text) > MAX_TEST_CHARS:
        raise ValueError(msg("Prøveteksten kan være høyst {n} tegn.", n=MAX_TEST_CHARS))
    patterns = [CustomPattern(**p) for p in parse_patterns_text(patterns_text)]
    if not patterns:
        raise ValueError(msg("Skriv inn eller sett inn et mønster først."))
    lines = text.splitlines()
    builtin: dict[int, list] = {}
    # Uttrekket hopper over tomme linjer, så plasseringen («Linje 3») gir riktig linje.
    doc = extract_text(text)
    for f in detect_patterns(doc):
        n = int(f.location.rsplit(" ", 1)[1]) - 1
        shift = len(lines[n]) - len(lines[n].lstrip())
        builtin.setdefault(n, []).append((f.start + shift, f.end + shift, msg(CATEGORIES[f.category])))
    marks: dict[int, list[tuple[int, int]]] = {}
    results = []
    for p in patterns:
        hits, known = [], set()
        spans, complete = match_pattern(p, lines, limit=1000)
        for n, start, end in spans:
            hits.append(lines[n][start:end])
            marks.setdefault(n, []).append((start, end))
            known |= {label for s, e, label in builtin.get(n, ()) if s < end and start < e}
        results.append({"name": p.name, "severity": p.severity, "count": len(hits), "too_slow": not complete,
                        "hits": list(dict.fromkeys(hits))[:MAX_SHOWN_HITS], "builtin": sorted(known)})
    return {"patterns": results, "html": "\n".join(_mark(ln, marks.get(n, [])) for n, ln in enumerate(lines))}


# Tekster som avslører mønstre med eksplosiv kjøretid, som «(a+)+$».
_PROBES = tuple(u * (3000 // len(u)) + "!" for u in ("a", "A", "1", " ", "a ", "A1", "1.", "-", "ab-"))


def check_speed(patterns: list[CustomPattern]) -> None:
    """Avviser svært trege mønstre når de lagres eller importeres. Ikke brukt ved lesing av
    innstillingene; der stoppes et tregt mønster av tidsgrensen i match_pattern()."""
    for p in patterns:
        if not match_pattern(p, _PROBES, limit=1_000_000)[1]:
            raise ValueError(msg("Mønsteret «{name}» er for tregt og er ikke lagret. Unngå gjentakelse inne i "
                                 "gjentakelse, som (a+)+.", name=p.name))


def _mark(line: str, spans: list[tuple[int, int]]) -> str:
    out, pos = [], 0
    for start, end in sorted(spans, key=lambda s: (s[0], -s[1])):
        if start < pos:
            continue
        out += [html.escape(line[pos:start]), '<mark class="other">', html.escape(line[start:end]), "</mark>"]
        pos = end
    return "".join(out) + html.escape(line[pos:])
