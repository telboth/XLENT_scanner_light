"""Finne og erstatte sladdemål i tekst. Felles for alle filformatene.

Den samme regelen brukes når teksten erstattes og når kopien kontrolleres etterpå.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache

from xlent_scanner_light.i18n import msg, tr

LABELS = {
    "person_name": "NAVN",
    "email": "E-POST",
    "phone": "TELEFON",
    "fodselsnummer_no": "FØDSELSNUMMER",
    "personnummer_se": "PERSONNUMMER",
    "cpr_dk": "CPR",
    "bank_account_no": "KONTONUMMER",
    "org_nr_no": "ORG.NR.",
    "org_nr_se": "ORG.NR.",
    "iban": "IBAN",
    "credit_card": "KORTNUMMER",
    "secret": "HEMMELIGHET",
    "blacklist": "SLADDET",
    "client": "KUNDE",
    "company": "VIRKSOMHET",
    "address": "ADRESSE",
    "medical": "HELSEOPPLYSNING",
    "birth_date": "FØDSELSDATO",
    "ethnicity": "ETNISITET",
    "religion": "RELIGION",
    "political_opinion": "POLITISK OPPFATNING",
    "trade_union": "FAGFORENING",
    "sexual_orientation": "SEKSUELL ORIENTERING",
    "cvr_dk": "ORG.NR.",
    "rate": "BELØP",
    "amount": "BELØP",
    "unit_price": "BELØP",
    "salary": "BELØP",
    "margin": "SATS",
    "url": "NETTADRESSE",
    "ip_address": "IP-ADRESSE",
    "education": "UTDANNING",
    "criminal": "STRAFFESAK",
    "personnel": "PERSONALSAK",
    "username": "BRUKERNAVN",
    "server_name": "SERVER",
    "file_path": "FILSTI",
}


@dataclass(frozen=True)
class Target:
    text: str
    category: str

    @property
    def label(self) -> str:
        """Merket som settes inn i kopien, på det valgte språket."""
        return tr(msg(LABELS.get(self.category, "SLADDET")))

    @property
    def replacement(self) -> str:
        return f"[{self.label}]"

    @property
    def distinctive(self) -> bool:
        """Så særpreget at et treff hvor som helst i filen er en rest, også i tekniske felt.
        «Normal» eller «100» kan være et stilnavn eller en bredde; «Kari Hansen» er det ikke."""
        t = self.text.strip()
        if any(c.isalpha() for c in t):
            return "@" in t or bool(re.search(r"\w\s+\w", t))
        return sum(c.isdigit() for c in t) >= 11


@lru_cache(maxsize=4096)
def target_rx(text: str, category: str = "") -> re.Pattern:
    """Hele forekomster av et mål. Grensen avhenger av tegnet i kanten: et beløp som «100»
    skal treffes i «100kr», men ikke inne i «1000»; et navn ikke inne i et lengre ord,
    men gjerne i genitiv («Ola Nordmanns» -> «[NAVN]s»).

    Flere ord, e-post og tekst med tall treffes uansett store og små bokstaver. Ett enkelt ord
    treffes slik det står eller med bare store bokstaver, ellers ville navnet Will tatt ordet «will»."""
    left = r"(?<!\d)" if text[:1].isdigit() else r"(?<!\w)" if text[:1].isalnum() else ""
    if text[-1:].isdigit():
        right = r"(?!\d)"
    elif text[-1:].isalnum():
        right = r"(?=s?(?!\w))" if category == "person_name" else r"(?!\w)"
    else:
        right = ""
    single = text.isalpha()
    body = "|".join(re.escape(t) for t in dict.fromkeys((text, text.upper()))) if single else re.escape(text)
    return re.compile(f"{left}(?:{body}){right}", 0 if single else re.IGNORECASE)


_SEP = r"[\s._+\-]"


@lru_cache(maxsize=4096)
def loose_rx(text: str, category: str = "") -> re.Pattern:
    """Som ``target_rx``, men for filnavn, stier, arkfaner og tekniske navn, der «Kari Hansen»
    gjerne skrives «kari.hansen» eller «Kari_Hansen»."""
    words = [w for w in re.split(_SEP + "+", text) if w]
    if len(words) < 2 or not any(c.isalpha() for c in text):
        if not text.isalpha():
            return target_rx(text, category)
        body = "|".join(re.escape(t) for t in dict.fromkeys((text, text.upper(), text.lower() if len(text) > 4 else text)))
        return re.compile(rf"(?<![^\W_])(?:{body})(?=s?(?![^\W_]))")
    return re.compile(rf"(?<![^\W_]){(_SEP + '*').join(map(re.escape, words))}(?=s?(?![^\W_]))", re.IGNORECASE)


def replace_all(text: str, targets: list[Target], loose: bool = False) -> tuple[str, int]:
    """Erstatter hele forekomster (ikke inne i lengre ord eller tall) av hvert mål."""
    n = 0
    for t in targets:
        text, k = (loose_rx if loose else target_rx)(t.text, t.category).subn(lambda _m, r=t.replacement: r, text)
        n += k
    return text, n


def hits(text: str, targets: list[Target], loose: bool = False) -> list[Target]:
    low = text.casefold()
    return [t for t in targets if (loose or t.text.casefold() in low)
            and (loose_rx if loose else target_rx)(t.text, t.category).search(text)]


@dataclass
class Segment:
    """En tekstbit i et avsnitt. ``write`` er None for tegn som bare er plassholdere (linjeskift)."""

    text: str
    write: Callable[[str], None] | None = None
    changed: bool = field(default=False)


def replace_segments(segments: list[Segment], targets: list[Target]) -> int:
    """Erstatter i tekst som er delt i flere biter, uten å miste formateringen: erstatningen
    havner i biten der funnet begynner, og resten av funnet fjernes fra bitene etter."""
    n = 0
    full = "".join(s.text for s in segments)
    low = full.casefold()
    for t in targets:
        if t.text.casefold() not in low:
            continue
        matches = list(target_rx(t.text, t.category).finditer(full))
        for m in reversed(matches):
            start, end = m.span()
            pos, first = 0, True
            for s in segments:
                here, pos = pos, pos + len(s.text)
                a, b = max(start - here, 0), min(end - here, len(s.text))
                if a >= b or s.write is None:
                    continue
                s.text = s.text[:a] + (t.replacement if first else "") + s.text[b:]
                s.changed, first = True, False
        if matches:
            n += len(matches)
            full = "".join(s.text for s in segments)
            low = full.casefold()
    for s in segments:
        if s.changed and s.write:
            s.write(s.text)
    return n


def safe_name(name: str, targets: list[Target]) -> str:
    """Filnavn, mappenavn eller arkfane uten funn: «Kari_Hansen_CV» blir «NAVN_CV»."""
    for t in targets:
        name = loose_rx(t.text, t.category).sub(re.sub(r"[^\w-]", "", t.label), name)
    return name
