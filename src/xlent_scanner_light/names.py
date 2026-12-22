"""Navnegjenkjenning med poengmodell.

Stor forbokstav gir ingen poeng alene; den avgjør bare hvilke ordsekvenser som
vurderes (kandidater). Om en kandidat er et navn avgjøres av summen av signaler:
navnelister, kontekstord, dokumentstruktur (tabellkolonner, signaturer,
e-posthoder), e-postadresser i dokumentet og negative lister (firma, steder,
gater, måneder, produkter, vanlige ord). Hvert funn har med signalene, slik at
det kan forklares.

Vektene er startverdier fra planen og justeres mot testsettet.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from functools import cache
from importlib import resources

from xlent_scanner_light.extract import (
    EMAIL_HEADER,
    HEADING,
    TABLE_CELL,
    Block,
    Document,
)
from xlent_scanner_light.i18n import msg
from xlent_scanner_light.patterns import email_local_parts
from xlent_scanner_light.wordlists import (
    fold_ascii,
    load_lexicon,
    load_wordlists,
    normalize,
)

SURE = 4.0
POSSIBLE = 2.5
# Uten listetreff kan en kandidat bare nå POSSIBLE via sterk struktur.
NO_LIST_CAP = 2.0

# ------------------------------------------------------------------ mønstre
_UP = "A-ZÀ-ÖØ-ÞĀ-Ž"
_LO = "a-zß-öø-ÿā-ž"
# Ett navneledd: Stor forbokstav + små (Ingrid), O'Connor, McDonald, eller STORE BOKSTAVER.
_PART = (
    rf"(?:[{_UP}]['’][{_UP}][{_LO}]+"  # O'Connor
    rf"|[{_UP}][{_LO}]+(?:['’][{_UP}][{_LO}]+)?"  # Ingrid, D'Angelo
    rf"|[{_UP}][{_LO}]*[{_UP}][{_LO}]+"  # McDonald
    rf"|[{_UP}]{{2,}})"  # STORE BOKSTAVER
)
_TOKEN = rf"{_PART}(?:-{_PART})*"
_PARTICLE = r"(?:van|von|der|den|de|da|di|du|la|le|af|av|bin|ibn|al|el)"
_INITIAL = rf"[{_UP}]\."
# Kandidat: 1-6 ledd skilt med ett mellomrom, med partikler og initialer inni.
# Lange sekvenser deles senere hvis de inneholder to navn etter hverandre.
CANDIDATE_RE = re.compile(
    rf"(?<![\w@.'’-])(?:{_INITIAL} )*{_TOKEN}(?: (?:{_PARTICLE} |{_INITIAL} )*{_TOKEN}){{0,5}}(?![\w@-]|['’](?!s?(?!\w)))"  # «Carter's» og «Moss'» er navn i genitiv
)
# Ord som ikke kan innlede et navn; de skrelles av starten på en kandidat.
_LEAD_STOP = frozenset(
    "hi hei heisann hej hallo hello dear kjære kære the a an re sv fw fwd vs til to cc "
    "from fra sent subject emne takk tack thanks thank mvh hilsen best regards og and och "
    "med with for ved by av af hos "
    # Bestemmerord og pronomen: «DEN VIKTIGE KONSEKVENSEN», «The Board», «Denne Rapporten».
    "den det dei dette denne disse detta denna dessa this that these those our your their "
    "vår vårt våre min mitt mine din ditt dine hans hennes deres vores jeres ny nye new "
    "alle all alla samtlige every each".split()
)
REVERSED_RE = re.compile(rf"^({_TOKEN}), ({_TOKEN}(?: {_TOKEN})?)$")

_SURNAME_ENDINGS = (
    "sen", "son", "ssen", "sson", "dal", "dahl", "stad", "rud", "vik", "land", "heim",
    "haug", "berg", "bakken", "lund", "holm", "strand", "gaard", "gård", "qvist", "kvist",
    "ström", "gren", "lin", "nes", "eide", "seth", "ness", "moen", "seter", "sæter",
    # Danske etternavnsendelser (Danmarks Statistik har ingen åpen etternavnsliste).
    "strup", "bjerg", "kjær", "skov", "toft", "holt", "mose", "bæk", "høj", "dorf",
    "mann",
)

_TRIGGER_BEFORE = re.compile(
    r"(?:\b(?:hr|fru|frk|dr|mr|mrs|ms|prof|herr)\.?|\bv/|"
    r"\b(?:presentert|presenteret|presented|skrevet|skriven|written|utarbeidet|prepared|"
    r"signert|signed|företrädd|represented|ledet|ledd|led)\s+(?:av|af|by)|"
    r"\b(?:hilsen|regards|hälsningar|hilsner))\s*$",
    re.IGNORECASE,
)
# Slektsord rett foran et fornavn: «my wife Hilde», «tre barn: Ingrid, Jonas og Emil»,
# «Søsteren min heter Liv», «sonen Viktor». Ordet må stå rett foran navnet (eventuelt etter
# min/my/heter og andre navn i samme oppramsing), så «sister team Phoenix» teller ikke.
_KIN = (
    r"wife|husband|son|sons|daughter|daughters|kids|children|brother|brothers|sister|sisters|mother|father|"
    r"mom|mum|dad|grandson|granddaughter|grandmother|grandfather|"
    r"kona|kone|konen|mannen|ektemann|sønn|sønnen|sønner|datter|datteren|døtre|barn|barna|bror|broren|"
    r"brødre|søster|søsteren|søstre|mor|moren|mora|far|faren|samboer|samboeren|svigermor|svigerfar|"
    r"barnebarn|dotter|dottern|döttrar|sonen|söner|barnen|brodern|syster|systern|mamma|pappa|maken|"
    r"sambo|sambon|søn|sønnen|børn|børnene|mand|manden|hustru|konen|kæreste"
)
_KIN_BEFORE = re.compile(
    rf"(?<![\w-])(?:{_KIN})(?:\s+(?:min|mi|mitt|mine|my|our|vår|mín|called|named|heter|hette|heder|hedder|"
    rf"hedte|som|er|is))*\s*[:,]?\s*"
    r"(?:[A-ZÆØÅÄÖ][\wæøåäö-]+(?:\s*,\s*|\s+(?:og|and|och|&)\s+))*$",
    re.IGNORECASE,
)
_ROLE_COLON = re.compile(r"\b[\wæøåäöü/ -]{2,40}:\s*$", re.IGNORECASE)
# Etiketter foran kolon som typisk innleder et personnavn (Prosjektleder:, Kontakt:, Fra:).
_ROLE_LABEL = re.compile(
    r"(?:leder|ledare|ansvarlig|ansvarig|ansvar|arkitekt|utvikler|udvikler|utvecklare|tester|"
    r"konsulent|konsult|rådgiver|rådgivare|advisor|adviser|consultant|referent|kontakt\w*|deltak\w*|deltag\w*|chef|"
    r"manager|officer|owner|eier|ejer|lead|engineer|ingeniør|analytiker|analyst|beställare|"
    r"bestiller|oppdragsgiver|forfatter|författare|author|godkjent av|godkendt af|godkänd av|"
    r"approved by|signert|facilitator|fasilitator|sekretær|sekreterare|ordstyrer|navn|name|namn|"
    r"fra|from|från|til|to|till|cc|kopi|attn|v/|saksbehandler|handläggare|sagsbehandler|"
    r"medarbeider|medarbetare|ansatt|anställd|ansat|person|teknisk ledare|veileder|handledare|"
    r"vejleder|supervisor|mentor|sponsor|eier)\s*:\s*$",
    re.IGNORECASE,
)
_TRIGGER_AFTER = re.compile(
    r"^(?:\s*\((?:ceo|cto|cfo|coo|cio|ciso|daglig leder|vd|adm\. dir\.)\)|"
    r"\s+(?:orienterte|bekreftet|bekræftede|bekräftade|ba|bad|sa|sagde|sade|sier|siger|säger|"
    r"skrev|said|says|wrote|confirmed|asked|holder|kan nås|kan kontaktes|"
    r"ringte|called|mailed|orienterade|presenterte|presented|leder|leads))\b",
    re.IGNORECASE,
)
_CLOSING = re.compile(
    r"^(?:med vennlig hilsen|vennlig hilsen|mvh|hilsen|med venlig hilsen|venlig hilsen|"
    r"med vänliga hälsningar|vänliga hälsningar|hälsningar|mvh\.|best regards|kind regards|"
    r"regards|best|cheers|sincerely|yours sincerely|thanks|takk|tack)[,.!]?$",
    re.IGNORECASE,
)
_PLACE_PREP = re.compile(r"\b(?:i|fra|til|in|from|to|på|at|ved|från|till)\s*$", re.IGNORECASE)
_NAME_HEADERS = re.compile(
    r"\b(?:navn|name|namn|fornavn|förnamn|etternavn|efternavn|efternamn|first name|last name|"
    r"surname|kontaktperson|kontakt|contact|ansatt|ansvarlig|deltaker|deltager|person|"
    r"saksbehandler|referent|leder)\b",
    re.IGNORECASE,
)
_NON_NAME_HEADERS = re.compile(
    r"\b(?:poststed|sted|by|ort|city|town|adresse|address|firma|selskap|company|kunde(?!navn)|"
    r"leverandør|produkt|product|land|country|kommune|status|kategori|type)\b",
    re.IGNORECASE,
)


@dataclass
class NameFinding:
    text: str
    score: float
    level: str  # "sure" eller "possible"
    location: str
    block_index: int
    start: int
    end: int
    signals: list[tuple[str, float]] = field(default_factory=list)
    category: str = "person_name"

    def explain(self) -> str:
        return ", ".join(f"{name} ({weight:+g})" for name, weight in self.signals)


@dataclass
class _Cand:
    text: str
    tokens: list[str]
    block_index: int
    start: int
    end: int
    genitive_end: int = 0  # slutten med genitiv-s («Nordmanns»); ``end`` er slutten på selve navnet
    reversed: bool = False
    listed: bool = False  # minst ett ledd står i en navneliste
    signals: list[tuple[str, float]] = field(default_factory=list)

    def has_positive_context(self) -> bool:
        return any(w > 0 and ("kontekst" in n or "kolon" in n) for n, w in self.signals)

    @property
    def score(self) -> float:
        return sum(w for _, w in self.signals)

    def add(self, name: str, weight: float) -> None:
        self.signals.append((msg(name), weight))


@cache
def _filters() -> dict[str, frozenset[str]]:
    path = resources.files("xlent_scanner_light") / "data" / "name_filters_v1.toml"
    data = tomllib.loads(path.read_text(encoding="utf-8"))["person_names"]
    return {k: frozenset(normalize(v) for v in vals) for k, vals in data.items()}


@cache
def _ambiguous() -> frozenset[str]:
    out: set[str] = set()
    for words in load_lexicon()["ambiguous_names"].values():
        out |= words
    return frozenset(out)


def _name_parts(token: str) -> list[str]:
    return [p for p in re.split(r"[-]", token) if p]


def _in_first(token: str) -> bool:
    wl = load_wordlists()
    return wl.first(token) is not None or all(wl.first(p) is not None for p in _name_parts(token))


def _in_last(token: str) -> bool:
    wl = load_wordlists()
    return wl.surname(token) is not None or any(wl.surname(p) is not None for p in _name_parts(token))


def _surname_shape(token: str) -> bool:
    t = normalize(token)
    return t.startswith(("o'", "o’", "mc", "mac")) or t.endswith(_SURNAME_ENDINGS)


def _is_caps(token: str) -> bool:
    return token.isupper() and len(token) > 1


def _tokens(text: str) -> list[str]:
    return [t for t in text.split(" ") if t and not re.fullmatch(_PARTICLE, t) and not re.fullmatch(_INITIAL, t)]


def find_candidates(blocks: list[Block]) -> list[_Cand]:
    out: list[_Cand] = []
    for i, block in enumerate(blocks):
        text = block.text
        m = REVERSED_RE.match(text)
        if m and block.kind == TABLE_CELL:
            surname, given = m.group(1), m.group(2)
            out.append(_Cand(text, given.split(" ") + [surname], i, 0, len(text), reversed=True))
            continue
        for m in CANDIDATE_RE.finditer(text):
            start, cand = m.start(), m.group(0)
            # Skrell av hilsener og funksjonsord foran (Hei Emily -> Emily).
            while True:
                head, _, rest = cand.partition(" ")
                if head.casefold() in _LEAD_STOP:
                    if not rest:
                        cand = ""
                        break
                    start += len(head) + 1
                    cand = rest
                else:
                    break
            cand, start = _strip_leading_title(cand, start)
            tokens = _tokens(cand)
            if not tokens:
                continue
            if any(_is_caps(t) for t in tokens) and not all(_is_caps(t) for t in tokens):
                continue  # blandet STORE og Små: forkortelser + ord, ikke navn
            for part_start, part_tokens, part_text in _split_names(cand, tokens):
                s0 = start + part_start
                out.append(_Cand(part_text, part_tokens, i, s0, s0 + len(part_text)))
    return out


def _strip_leading_title(cand: str, start: int) -> tuple[str, int]:
    """Skrell av ett eller to ukjente ord foran et tydelig fornavn: «Fagansvarlig Tariq Mahmood»,
    «Utarbeidet av Lars Henrik Strøm», «Prime Minister Ella Nordvik». Ordene står ikke i noen
    navneliste, og neste ledd (etter eventuelle partikler) er et vanlig fornavn."""
    wl = load_wordlists()
    while True:
        words = cand.split(" ")
        cut = 0
        for k in (1, 2):
            head = [w for w in words[:k] if not re.fullmatch(_PARTICLE, w)]
            # Et sjeldent fornavn kan også være et vanlig ord («Prime»): regnes som ukjent.
            if len(words) < k + 2 or not head or any(
                _is_caps(w) or (_in_first(w) and (wl.first(w) is None or wl.first(w).bucket > 2)) or _in_last(w)
                for w in head
            ):
                break
            j = k
            while j < len(words) and re.fullmatch(_PARTICLE, words[j]):
                j += 1
            if j >= len(words) - 1:
                break
            info = wl.first(words[j])
            if info is not None and info.bucket >= 3:
                cut = len(" ".join(words[:j])) + 1
                break
        if not cut:
            return cand, start
        cand, start = cand[cut:], start + cut


def _split_names(text: str, tokens: list[str]):
    """Del «Sofia Lindqvist Rasmus Holm Nielsen» i to navn der et tydelig etternavn
    følges av et tydelig fornavn. Ellers returneres kandidaten uendret."""
    wl = load_wordlists()

    def fb(t):
        info = wl.first(t)
        return info.bucket if info else 0

    def lb(t):
        info = wl.surname(t)
        return info.bucket if info else 0

    if len(tokens) >= 4 and tokens == text.split(" "):
        for k in range(2, len(tokens) - 1):
            prev, cur = tokens[k - 1], tokens[k]
            if lb(prev) >= 3 and lb(prev) > fb(prev) and fb(cur) >= 3 and fb(cur) > lb(cur) and fb(tokens[0]) >= 2:
                left = " ".join(tokens[:k])
                right = " ".join(tokens[k:])
                return [(0, tokens[:k], left), (len(left) + 1, tokens[k:], right)]
    return [(0, tokens, text)]


def _surname_genitive(first: str, token: str) -> str | None:
    """«Nordmanns» -> «Nordmann» når ordet er et etternavn med genitiv-s, ellers None.
    Etternavn som selv ender på -s (Moss, Evans, Fossnes) røres ikke. Engelske flertallsord
    kan også ligne («Summer Camps»), så fornavnet må være vanlig, og etternavnet enten vanlig
    eller ha en tydelig nordisk endelse."""
    if len(token) < 4 or token[-1] not in "sS" or token[-2] in "sS":
        return None
    wl = load_wordlists()
    base = token[:-1]
    whole, stem, given = wl.surname(token), wl.surname(base), wl.first(first)
    if given is None or given.bucket < 3:
        return None
    if whole is not None:  # «Bergs» finnes som etternavn, men Berg er langt vanligere
        return base if stem is not None and stem.bucket >= whole.bucket + 2 else None
    if _in_first(token) or normalize(token).endswith(("nes", "ness")):
        return None
    filt = _filters()
    if any(normalize(t) in filt[k] for t in (token, base) for k in ("stopwords", "generic_title_case_words")):
        return None
    if stem is None:
        return base if any(normalize(base).endswith(e) for e in _GENITIVE_ENDINGS) else None
    return base if stem.bucket >= 3 else None


# Etternavnsendelser som er tydelige nok til å stole på uten treff i listen.
_GENITIVE_ENDINGS = ("sen", "sson", "dahl", "stad", "gaard", "gård", "ström", "qvist", "kvist", "bjerg", "kjær", "strup",
                     "mann")


def _strip_genitives(cands: list[_Cand]) -> None:
    """Fjerner genitiv-s, slik at «Ola Nordmanns team» gir funnet «Ola Nordmann». Står det
    flere ord med stor forbokstav etter («Marte Lunds Tesla»), hører de ikke til navnet.
    Et navn alene («Karis») regnes som genitiv bare når «Kari» er del av et fullt navn."""
    known: set[str] = set()
    for c in cands:
        if c.reversed or len(c.tokens) < 2:
            continue
        pos = 0
        for i, token in enumerate(c.tokens):
            pos = c.text.index(token, pos)
            base = _surname_genitive(c.tokens[0], token) if i else None
            if base is not None:
                c.genitive_end = c.start + pos + len(token)
                c.text = c.text[: pos + len(base)]
                c.tokens = [*c.tokens[:i], base]
                c.end = c.start + len(c.text)
                break
            pos += len(token)
        if _in_first(c.tokens[0]) and (_in_last(c.tokens[-1]) or _surname_shape(c.tokens[-1])):
            known.update(normalize(t) for t in c.tokens)
    wl = load_wordlists()
    for c in cands:
        if len(c.tokens) != 1 or c.text != c.tokens[0] or c.text[-1] not in "sS":
            continue
        word, base = normalize(c.text), c.text[:-1]
        if word in known or normalize(base) not in known:
            continue
        longer, short = wl.first(word), wl.first(base)
        if longer is not None and longer.bucket > (short.bucket if short else 0):
            continue  # «Jonas» er et eget fornavn, ikke genitiv av «Jona»
        c.genitive_end, c.end = c.end, c.end - 1
        c.text, c.tokens = base, [base]


def _score_lists(c: _Cand) -> None:
    toks = c.tokens
    first = [_in_first(t) for t in toks]
    last = [_in_last(t) or _surname_shape(t) for t in toks]
    listed = [_in_first(t) or _in_last(t) for t in toks]
    c.listed = any(listed)
    if all(_is_caps(t) for t in toks) and (len(toks) < 2 or not first[0]):
        c.add("STORE BOKSTAVER uten fornavn", -3)
    if len(toks) == 1:
        if first[0]:
            c.add("fornavn i liste", 2)
        elif last[0] and listed[0]:
            c.add("etternavn i liste", 1.5)
        return
    if first[0] and last[-1]:
        c.add("fornavn + etternavn", 4)
    elif all(listed):
        wl = load_wordlists()
        if any((i := wl.first(t)) is not None and i.bucket >= 3 for t in toks):
            c.add("alle ledd i navnelister", 3.5)
        else:
            # Bare sjeldne eller etternavnsledd (Caspian Sea, Black Forest): svakt bevis.
            c.add("alle ledd i navnelister, ingen vanlige fornavn", 2)
    elif first[0]:
        c.add("fornavn + ukjent ledd", 2)
    else:
        c.add("delvis i navnelister", 0.5 * sum(listed))
    unknown = sum(1 for f, la, li in zip(first, last, listed) if not (f or la or li))
    if unknown:
        c.add("ukjent ledd", -1.5 * unknown)
        info0 = load_wordlists().first(toks[0])
        if all(_is_caps(t) for t in toks) and (info0 is None or info0.bucket <= 2):
            # Overskrifter i STORE BOKSTAVER: et navn med versaler starter med et vanlig fornavn.
            c.add("STORE BOKSTAVER med vanlige ord", -3)
    if first[0] and len(toks) >= 2:
        info = load_wordlists().first(toks[0])
        if info is not None and info.bucket <= 2:
            # Sjeldne fornavn er ofte vanlige ord (Delta Lake, Random Forest, Southern ...).
            c.add("sjeldent fornavn", -2)
            sur = load_wordlists().surname(toks[-1])
            if sur is None or sur.bucket <= 3:
                c.add("svakt etternavn", -1)


def _score_context(c: _Cand, blocks: list[Block], lex: dict, filt: dict) -> None:
    block = blocks[c.block_index]
    before = block.text[max(0, c.start - 200) : c.start]  # nok for alle reglene; hele teksten gir kvadratisk tid
    after = block.text[max(c.end, c.genitive_end) :]
    norm = normalize(c.text)
    toks_n = [normalize(t) for t in c.tokens]
    wl = load_wordlists()

    if _TRIGGER_BEFORE.search(before):
        c.add("kontekstord foran", 3)
    elif (m := _ROLE_COLON.search(before)) and not before.rstrip().endswith("::"):
        if _ROLE_LABEL.search(m.group(0)):
            c.add("rolle eller felt med kolon foran", 2)
        else:
            c.add("annen etikett med kolon foran", 1)
    if _TRIGGER_AFTER.search(after):
        c.add("rolle eller verb etter", 2)
    if len(c.tokens) == 1 and _KIN_BEFORE.search(before[-120:]):
        c.add("slektsord foran", 1.5)

    nxt = re.match(r"\s*([\w/.&]+)", after)
    nxt_word = normalize(nxt.group(1)) if nxt else ""
    street_word = nxt_word if nxt_word in lex["address"]["street_suffixes"] else nxt_word.rstrip(".")
    org = lex["organization"]
    # Korte endelser med små bokstaver er vanlige ord (sa, as, ab), ikke AS/SA/AB.
    raw_next = nxt.group(1) if nxt else ""
    short_lower = len(raw_next) <= 3 and raw_next.islower()
    if (nxt_word in org["suffixes"] and not short_lower) or toks_n[-1] in org["suffixes"]:
        c.add("firmaendelse", -6)
    if any(t in org["head_words"] for t in toks_n) or nxt_word in org["head_words"]:
        c.add("firmaord", -3)
    if street_word in lex["address"]["street_suffixes"] or any(
        t.endswith(tuple(lex["address"]["street_suffixes"])) and len(t) > 6 for t in toks_n
    ):
        c.add("gatenavn", -5)
    if wl.is_place(c.text) or (len(c.tokens) == 1 and wl.is_place(c.tokens[0])):
        c.add("stedsnavn", -3)
        if _PLACE_PREP.search(before):
            c.add("i/fra + sted", -1)
    geo = lex["geography"]
    if len(c.tokens) >= 2 and (toks_n[-1] in geo["feature_suffixes"] or toks_n[0] in geo["feature_prefixes"]):
        first_info = wl.first(c.tokens[0])
        # «Caspian Sea» og «Lake Superior» er steder. «Brian Lake» er en person: Lake er også
        # et etternavn, og Brian er et vanlig fornavn. Sea, Ocean og River er ikke etternavn.
        last_is_surname = wl.surname(c.tokens[-1]) is not None
        if (
            toks_n[0] in geo["feature_prefixes"]
            or not last_is_surname
            or first_info is None
            or first_info.bucket < 3
        ):
            c.add("geografisk betegnelse", -4)
    if any(t.endswith(tuple(geo["feature_endings"])) and len(t) > 6 for t in toks_n):
        c.add("geografisk betegnelse", -4)
    if len(c.tokens) >= 2 and toks_n[0] in geo["directions"]:
        c.add("retningsord + sted", -4)
    elif norm in geo["places"] or any(t in geo["places"] for t in toks_n):
        c.add("sted (land/region/by)", -3)
    tw = lex["time_words"]
    if norm in tw["months"] or norm in tw["weekdays"] or any(t in tw["weekdays"] for t in toks_n):
        c.add("måned eller ukedag", -5)
    if norm in lex["products"]["names"] or any(t in lex["products"]["names"] for t in toks_n):
        c.add("produktnavn", -5)
    if any(t in filt["stopwords"] or t in filt["generic_title_case_words"] for t in toks_n):
        c.add("vanlig fagord", -3)
    if len(c.tokens) == 1:
        if any(norm in words for words in lex["function_words"].values()):
            c.add("funksjonsord (spørreord, pronomen ...)", -10)
        info = wl.first(c.tokens[0])
        if info is not None and info.bucket <= 2 and not _TRIGGER_BEFORE.search(before):
            # Sjeldne fornavn alene er ofte forkortelser eller titler (Geo, Dev, Fin).
            c.add("sjeldent fornavn alene", -1.5)
        if re.search(r"(?:^|[.!?:]\s+)$", before) and not c.has_positive_context():
            c.add("første ord i setning", -1)
        if block.kind == HEADING:
            c.add("overskrift", -2)


def _score_structure(c: _Cand, blocks: list[Block], i_prev_closing: set[int]) -> None:
    block = blocks[c.block_index]
    if block.kind == TABLE_CELL and block.column_header:
        if _NAME_HEADERS.search(block.column_header):
            c.add(msg("kolonne «{header}»", header=block.column_header), 4)
        elif _NON_NAME_HEADERS.search(block.column_header):
            c.add(msg("kolonne «{header}»", header=block.column_header), -4)
    if c.reversed:
        c.add("«Etternavn, Fornavn»", 1)
    if block.kind == EMAIL_HEADER and block.text[c.end :].lstrip().startswith("<"):
        c.add("visningsnavn i e-posthode", 5)
    if c.block_index in i_prev_closing and c.start <= 1:
        c.add("signatur etter hilsen", 3)


def _closing_followers(blocks: list[Block]) -> set[int]:
    out: set[int] = set()
    for i, b in enumerate(blocks):
        if _CLOSING.match(b.text.strip()):
            out.update({i + 1})
    return out


def _score_emails(c: _Cand, local_parts: list[list[str]]) -> None:
    toks = [fold_ascii(t).replace("'", "").replace("’", "") for t in c.tokens]
    for parts in local_parts:
        parts = [fold_ascii(p) for p in parts]
        hits = sum(1 for p in parts if p in toks or any(t.startswith(p) and len(p) == 1 for t in toks))
        if hits >= 2 or (hits == 1 and len(parts) == 1 and len(c.tokens) == 1):
            c.add("matcher e-postadresse", 2)
            return


def _propagate(cands: list[_Cand]) -> None:
    """Fornavn/etternavn alene regnes som navn når fullt navn er sikkert funnet i dokumentet."""
    known: set[str] = set()
    for c in cands:
        if len(c.tokens) >= 2 and c.score >= SURE:
            known.update(normalize(t) for t in c.tokens)
    for c in cands:
        if len(c.tokens) == 1 and normalize(c.tokens[0]) in known:
            c.add("fullt navn funnet i dokumentet", 3)


_ENUM_SEP = re.compile(r"^\s*(?:,|;|/|og|and|och|eller|or|samt)\s*$", re.IGNORECASE)


def _score_enumerations(cands: list[_Cand], blocks: list[Block]) -> None:
    """Navn ramses gjerne opp sammen med andre navn. Står kandidaten i en oppramsing
    med ord som ikke finnes i noen navneliste (Random Forest, Gradient Boosting og
    Logistic Regression), er den trolig et fagbegrep."""
    by_block: dict[int, list[_Cand]] = {}
    for c in cands:
        by_block.setdefault(c.block_index, []).append(c)
    for i, group in by_block.items():
        group.sort(key=lambda c: c.start)
        text = blocks[i].text
        for k, c in enumerate(group):
            neighbours = []
            if k > 0 and _ENUM_SEP.match(text[max(group[k - 1].end, group[k - 1].genitive_end) : c.start]):
                neighbours.append(group[k - 1])
            if k + 1 < len(group) and _ENUM_SEP.match(text[max(c.end, c.genitive_end) : group[k + 1].start]):
                neighbours.append(group[k + 1])
            if any(not n.listed for n in neighbours):
                c.add("oppramset sammen med ikke-navn", -2)


def detect_names(doc: Document) -> list[NameFinding]:
    blocks = doc.blocks
    lex = load_lexicon()
    filt = _filters()
    local_parts = email_local_parts(doc.text)
    closing = _closing_followers(blocks)
    cands = find_candidates(blocks)
    _strip_genitives(cands)
    for c in cands:
        _score_lists(c)
        _score_structure(c, blocks, closing)
        _score_context(c, blocks, lex, filt)
        _score_emails(c, local_parts)
    _score_enumerations(cands, blocks)
    _propagate(cands)
    for c in cands:
        # Navn som også er vanlige ord (Per, Liv, Bo) krever et signal utover navnelisten.
        if len(c.tokens) == 1 and normalize(c.tokens[0]) in _ambiguous():
            weak = ("i liste", "kolon", "fullt navn funnet")
            strong = [n for n, w in c.signals if w > 0 and not any(x in n for x in weak)]
            if not strong:
                c.add("navn som også er vanlig ord", -3)

    findings: list[NameFinding] = []
    for c in cands:
        score = c.score
        structural = any(w > 0 and ("kolonne" in n or "e-posthode" in n) for n, w in c.signals)
        if not c.listed and not structural:
            score = min(score, NO_LIST_CAP)
        if score < POSSIBLE:
            continue
        findings.append(
            NameFinding(
                text=c.text,
                score=round(score, 2),
                level="sure" if score >= SURE else "possible",
                location=blocks[c.block_index].location,
                block_index=c.block_index,
                start=c.start,
                end=c.end,
                signals=c.signals,
            )
        )
    return findings
