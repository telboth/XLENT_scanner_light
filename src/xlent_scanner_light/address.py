"""Postadresser: gateadresse med husnummer, postnummer og sted, og postboks.

Regler (ingen modeller, ingen adresseregister):
- Gatenavn med gateendelse (Storgata, Karl Johans gate, Drottninggatan, Vesterbrogade,
  Baker Street) etterfulgt av husnummer. Alene gir det et *mulig* treff.
- Postnummer og sted rett etter (eller på neste linje) gjør treffet *sikkert*: «0159 Oslo»,
  «111 22 Stockholm», «1620 København V».
- Engelsk rekkefølge: «10 Downing Street».
- Postboks: «Postboks 123», «Box 45», «P.O. Box 7».
Står adressen sammen med et firmanavn og ingen person, er den trolig en firmaadresse og
meldes bare som mulig.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from xlent_scanner_light.extract import Document
from xlent_scanner_light.i18n import msg
from xlent_scanner_light.wordlists import load_wordlists

# Gateendelser. Sammensatte ord («Storgata») matches på slutten, frittstående («Karl Johans gate») som eget ord.
_SUFFIXES = [
    "gate", "gata", "gaten", "gatan", "vei", "veien", "veg", "vegen", "vej", "vejen", "väg", "vägen",
    "gade", "gaden", "allé", "alle", "allén", "plass", "plassen", "plads", "torg", "torget", "torv",
    "stræde", "stredet", "gränd", "brygge", "bryggen", "kai", "kaia", "stien", "stigen", "bakken",
    "backe", "backen", "vænget", "promenaden", "kaj", "kajen", "esplanaden",
]
_EN_SUFFIXES = ["Street", "St.", "Road", "Rd.", "Avenue", "Ave.", "Lane", "Drive", "Boulevard", "Square",
                "Place", "Terrace", "Crescent", "Close", "Way"]

_EN_AMBIGUOUS = {"Way", "Place", "Square", "Close", "Drive", "Terrace", "Crescent"}
_UP = "A-ZÆØÅÄÖÜÉ"
_LO = "a-zæøåäöüéß"
_SUF = "|".join(sorted(_SUFFIXES, key=len, reverse=True))
_WORD = rf"[{_UP}][{_LO}'’.-]*"
_STREET = (
    rf"(?:(?:{_WORD}|[{_LO}]+s?)\s){{0,3}}"  # «Karl Johans», «Kongens», «Sankt Olavs»
    rf"(?:[{_UP}][{_LO}'’-]*(?:{_SUF})|(?:{_SUF}))"  # sammensatt («Storgata») eller frittstående («gate»)
)
_HOUSE = r"\d{1,4}(?:\s?[A-Za-z](?![\w]))?(?:\s?[-–]\s?\d{1,4})?"
_FLOOR = r"(?:,?\s*\d{1,2}\.?\s*(?:sal|etg\.?|etasje|tv\.?|th\.?|mf\.?|tr\.?)(?![\w]))?"
_POST = rf"(?P<post>(?:(?:NO|N|SE|S|DK)-?\s?)?(?:\d{{3}}\s\d{{2}}|\d{{4,5}}))\s+(?P<place>[{_UP}][{_LO}-]+(?:\s(?:[{_UP}][{_LO}-]+|[{_UP}]{{1,2}}(?![\w])))?)"

_STREET_RE = re.compile(
    rf"(?<![\w-])(?P<street>{_STREET})\s(?P<no>{_HOUSE}){_FLOOR}(?![\d,.]\d)(?:,?\s+{_POST})?(?![\w])"
)
_EN_RE = re.compile(
    rf"(?<![\w-])(?P<no>\d{{1,5}}[A-Za-z]?)\s(?P<street>(?:{_WORD}\s){{1,3}}(?:{'|'.join(re.escape(s) for s in _EN_SUFFIXES)}))"
    rf"(?:,?\s+(?P<city>[{_UP}][{_LO}]+(?:\s[{_UP}][{_LO}]+)?))?(?:,?\s+(?P<zip>[A-Z]{{1,2}}\d[A-Z\d]?\s?\d[A-Z]{{2}}|\d{{5}}))?(?![\w])"
)
_POSTLINE_RE = re.compile(rf"^\s*{_POST}\s*$")
_POBOX_RE = re.compile(
    rf"(?i)(?<![\w])(?:postboks|postbox|pb\.|p\.\s?o\.\s?box|po\s?box|box)\s?\d{{1,6}}(?:\s(?-i:[{_UP}][{_LO}]+)(?=,))?(?:,?\s+(?-i:{_POST}))?(?![\w])"
)
# Ord som slutter på en gateendelse uten å være gatenavn.
_NOT_STREET = {"alle", "vei", "veien", "plass", "torget", "kai", "bakken", "stien", "brygge"}
_PREFIXES = {"øvre", "nedre", "gamle", "store", "lille", "søndre", "nordre", "vestre", "østre", "sankt", "st",
             "gamla", "stora", "lilla", "norra", "södra", "östra", "västra", "gammel", "ny", "nye"}
_NOT_FIRST = {"i", "på", "til", "fra", "og", "ved", "mot", "om", "per", "den", "det", "en", "et", "the", "at", "in"}


# Gate uten husnummer teller bare som bosted: «bor i Granåsvegen i Trondheim», «lives in
# Bjerkeveien in Drammen». Både bo-verbet foran og et kjent sted etter kreves, så
# «lokaler i Strandgata» og «lives in Westgate, our cluster» ikke blir funn.
_RESIDENCE_RE = re.compile(
    rf"(?i:\b(?:bor|bodde|bosatt|bur|budde|bott|boede|lives|lived|living|resides)\s+(?:i|på|in|on|at)\s+)"
    rf"(?P<street>[{_UP}][{_LO}-]*(?:{_SUF}))"
    rf"(?i:\s+(?:i|in|på|ved)\s+)(?P<place>[{_UP}][{_LO}-]+(?:\s[{_UP}][{_LO}-]+)?)"
)


_RESIDENCE_TAIL_RE = re.compile(r"(?i)\b(?:bor|bodde|bosatt|bur|budde|bott|boede|lives|lived|living|resides)\s+(?:i|på|in|on|at)\s*$")
_RESIDENCE_HEAD_RE = re.compile(rf"\s*(?P<street>[{_UP}][{_LO}-]*(?:{_SUF}))(?i:\s+(?:i|in|på|ved)\s+)"
                                rf"(?P<place>[{_UP}][{_LO}-]+(?:\s[{_UP}][{_LO}-]+)?)")


@dataclass
class AddressHit:
    text: str
    level: str
    reason: str
    block_index: int
    start: int
    end: int


def _is_place(text: str) -> bool:
    wl = load_wordlists()
    return wl.is_place(text) or wl.is_place(text.split(" ")[0])


def _trim_street(start: int, street: str) -> tuple[int, str] | None:
    """Skjærer bort ord foran gatenavnet som ikke hører til («Kari bor i Storgata» -> «Storgata»).

    Frittstående endelse («Karl Johans gate») krever ett til tre ord med stor forbokstav foran.
    Sammensatt gatenavn («Storgata») tar bare med kjente forledd («Øvre», «Gamle»).
    """
    words = street.split(" ")
    last = words[-1]
    keep = 0
    for w in reversed(words[:-1]):
        if not w[:1].isupper() or w.lower() in _NOT_FIRST:
            break
        if last[:1].islower() or w.lower().rstrip(".") in _PREFIXES:
            keep += 1
        else:
            break
    if last[:1].islower() and keep == 0:
        return None
    kept = words[len(words) - 1 - keep:]
    start += len(street) - len(" ".join(kept))
    return start, " ".join(kept)


def detect_addresses(doc: Document, person_blocks: set[int], company_blocks: set[int]) -> list[AddressHit]:
    out: list[AddressHit] = []
    for i, b in enumerate(doc.blocks):
        text = b.text
        taken: list[tuple[int, int]] = []

        def add(s: int, e: int, level: str, reason: str) -> None:
            if any(s < te and ts < e for ts, te in taken):
                return
            taken.append((s, e))
            near_person = bool({i, i - 1, i - 2} & person_blocks)
            near_company = bool({i, i - 1, i - 2} & company_blocks)
            if near_company and not near_person:
                level, reason = "possible", msg("{reason}; trolig firmaadresse", reason=reason)
            out.append(AddressHit(text[s:e].rstrip(" ,."), level, reason, i, s, s + len(text[s:e].rstrip(" ,."))))

        for m in _POBOX_RE.finditer(text):
            add(m.start(), m.end(), "sure", msg("postboks"))
        for m in _STREET_RE.finditer(text):
            trimmed = _trim_street(m.start("street"), m.group("street"))
            if trimmed is None:
                continue
            start, street = trimmed
            if street.lower() in _NOT_STREET or not street[:1].isupper():
                continue
            if m.group("post"):
                add(start, m.end(), "sure", msg("gateadresse med postnummer og sted"))
                continue
            # Postnummer og sted på neste linje (brevhode, signatur).
            nxt = doc.blocks[i + 1].text if i + 1 < len(doc.blocks) else ""
            if _POSTLINE_RE.match(nxt):
                add(start, m.end(), "sure", msg("gateadresse, postnummer og sted på neste linje"))
                pm = _POSTLINE_RE.match(nxt)
                out.append(AddressHit(nxt.strip(), "sure", msg("postnummer og sted etter gateadresse"), i + 1,
                                      pm.start("post"), pm.end("place")))
            else:
                add(start, m.end(), "possible", msg("gatenavn og husnummer"))
        for m in _RESIDENCE_RE.finditer(text):
            if _is_place(m.group("place")):
                add(m.start("street"), m.end("street"), "possible", msg("bosted: gatenavn uten husnummer"))
        # Linjeskift mellom «lives in» og gatenavnet (tekstfiler, PDF).
        if i > 0 and _RESIDENCE_TAIL_RE.search(doc.blocks[i - 1].text):
            m = _RESIDENCE_HEAD_RE.match(text)
            if m and _is_place(m.group("place")):
                add(m.start("street"), m.end("street"), "possible", msg("bosted: gatenavn uten husnummer"))
        for m in _EN_RE.finditer(text):
            sure = bool(m.group("zip"))
            # «Way», «Place», «Square» o.l. er også vanlige ord i navn («5 Data Way»): krever postnummer.
            if not sure and m.group("street").split()[-1] in _EN_AMBIGUOUS:
                continue
            add(m.start(), m.end(), "sure" if sure else "possible",
                msg("engelsk gateadresse med postnummer") if sure else msg("husnummer og gatenavn"))
    return out
