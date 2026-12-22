"""Forretningssensitiv informasjon: konfidensialitetsmarkører, priser og beløp,
lønn, nettadresser, IP-adresser, lokal kundeliste og egendefinerte mønstre.

Detektorene krever et tydelig nøkkelord eller en enhet («/time», «Timepris:»), slik at
vanlige tall i løpende tekst ikke blir funn. Kundelisten og de egendefinerte mønstrene
kommer fra brukerens lokale innstillinger og ligger aldri i koden.
"""
from __future__ import annotations

import ipaddress
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlparse

from xlent_scanner_light.extract import HEADING, PAGE_FOOTER, PAGE_HEADER, Document
from xlent_scanner_light.i18n import msg
from xlent_scanner_light.patterns import SHARE_PATH

CATEGORIES = {
    "confidential": "Konfidensialitetsmarkør",
    "company": "Virksomhet",
    "client": "Kunde",
    "rate": "Time- eller dagspris",
    "amount": "Prosjektsum eller budsjett",
    "unit_price": "Enhetspris",
    "margin": "Margin eller rabatt",
    "salary": "Lønn",
    "url": "Nettadresse",
    "ip_address": "IP-adresse",
}
# Funn som beskriver dokumentet, ikke innhold som kan fjernes: sladdes ikke.
NOT_REDACTED = {"confidential"}
# Funn som bare sladdes når brukeren har valgt det i innstillingene.
REDACT_ON_REQUEST = {"company"}
# Funn som bare vises: brukeren kan krysse av for å sladde dem, men de er ikke avkrysset fra start.
SHOW_ONLY = {"education", "server_name", "file_path"}

# Grense per egendefinert mønster, som vern mot mønstre som treffer nesten alt.
MAX_CUSTOM_MATCHES = 200
# Sekunder et eget mønster kan bruke på ett dokument.
CUSTOM_TIMEOUT = 3.0


@dataclass
class Hit:
    category: str
    text: str
    level: str  # "sure" eller "possible"
    reason: str
    block_index: int
    start: int
    end: int
    location: str = ""
    severity: str | None = None  # bare for egendefinerte mønstre
    label: str | None = None


def _rx(words: list[str]) -> str:
    return "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in sorted(words, key=len, reverse=True))


# ------------------------------------------------------------------ konfidensialitet
_MARKERS = [
    # norsk og dansk
    "konfidensielt", "konfidentielt", "strengt konfidensielt", "fortrolig", "strengt fortrolig",
    "kun til intern bruk", "kun for intern bruk", "kun til internt brug", "ikke for distribusjon",
    "unntatt offentlighet", "unntatt fra offentlighet", "begrenset tilgang",
    "underlagt taushetsplikt", "taushetsbelagt", "taushetsbelagte opplysninger",
    # svensk
    "konfidentiellt", "strikt konfidentiellt", "sekretessbelagd", "sekretessbelagt",
    "under sekretess", "endast för internt bruk", "ej för distribution",
    # engelsk
    "confidential", "strictly confidential", "internal use only", "for internal use only",
    "not for distribution", "top secret", "trade secret", "privileged and confidential",
    "commercial in confidence", "restricted distribution",
]
_MARKER_RE = re.compile(r"(?<!\w)(?:" + _rx(_MARKERS) + r")(?!\w)", re.IGNORECASE)
# Ord som bare er markører når de står alene på en linje eller som etikett («Gradering: Intern»).
_LABEL_ONLY = re.compile(
    r"^\s*(?:(?:gradering|klassifisering|classification|sikkerhetsklasse|klassning)\s*:\s*)?"
    r"(?:intern|internal|internt|begrenset|restricted|hemmelig|hemlig|secret|sensitive|sensitiv)\s*$",
    re.IGNORECASE,
)
_CLASSIFICATION_LABEL = re.compile(r"^\s*(?:gradering|klassifisering|classification|sikkerhetsklasse|klassning)\s*:", re.IGNORECASE)


def _confidential(doc: Document) -> list[Hit]:
    out = []
    for i, b in enumerate(doc.blocks):
        prominent = b.kind in (HEADING, PAGE_HEADER, PAGE_FOOTER)
        for m in _MARKER_RE.finditer(b.text):
            alone = len(b.text.strip()) <= len(m.group(0)) + 25 or bool(_CLASSIFICATION_LABEL.match(b.text))
            if prominent or alone:
                out.append(Hit("confidential", m.group(0), "sure",
                               msg("markering i overskrift, topptekst eller egen linje"), i, m.start(), m.end()))
            else:
                out.append(Hit("confidential", m.group(0), "possible", msg("markering i brødtekst"), i, m.start(), m.end()))
        if not _MARKER_RE.search(b.text):
            m = _LABEL_ONLY.match(b.text)
            if m:
                s = len(b.text) - len(b.text.lstrip())
                out.append(Hit("confidential", b.text.strip(), "sure", msg("graderingsetikett"), i, s, s + len(b.text.strip())))
    return out


# ------------------------------------------------------------------ priser og beløp
_CCY = r"(?:NOK|SEK|DKK|EUR|USD|GBP|CHF|kroner|kronor|NKr\.?|nkr\.?|kr\.?|euro|US\$|€|\$|£)"
_NUM = r"(?P<v>\d{1,3}(?:[ \u00a0.,]\d{3})+(?:[.,]\d{1,2})?|\d{2,7}(?:[.,]\d{1,2})?)"
_SCALE = r"(?:\s*(?:mill(?:ioner|ion)?\.?|mrd\.?|milliarder|MNOK|MSEK|MDKK|MEUR|tusen|k)(?!\w))"
# Beløp med skala («4,5 mill.») tillater ett siffer; uten skala kreves minst to.
_NUM_SCALED = (
    r"(?P<v>(?:\d{1,3}(?:[ \u00a0.,]\d{3})+|\d{1,7})(?:[.,]\d{1,2})?" + _SCALE
    + r"|\d{1,3}(?:[ \u00a0.,]\d{3})+(?:[.,]\d{1,2})?|\d{2,7}(?:[.,]\d{1,2})?)"
)
_YEAR = re.compile(r"^(?:19|20)\d\d$")
_TIME = r"(?:time|timen|timer|t|h|hr|hour|tim|timme|timmen)"
_DAY = r"(?:dag|dagen|dager|dygn|day|d)"

_RATE_UNIT_RE = re.compile(
    rf"(?<![\w.,/])(?:{_CCY}\s*)?{_NUM}\s*(?:{_CCY}|,-)?\s*(?:/|per\s+|pr\.?\s*)(?P<unit>{_TIME}|{_DAY})\b",
    re.IGNORECASE,
)
_RATE_KW_RE = re.compile(
    r"(?<!\w)(?P<kw>timepris|timesats|timerate|konsulentpris|timkostnad|timpris|timtaxa|konsulttaxa|timepris(?:en)?"
    r"|dagspris|dagsats|dagpris|dagsrate|hourly\s+rate|day\s+rate|daily\s+rate|billing\s+rate"
    r"|(?:pris|kostnad|kost|price|cost|rate)\s+(?:per|pr\.?)\s+(?:time|timme|hour|dag|day)|hourly\s+(?:cost|price|fee))"
    rf"\s*(?:er|är|is|på|of)?\s*:?\s*(?:{_CCY}\s*)?{_NUM}",
    re.IGNORECASE,
)
_SUM_KW_RE = re.compile(
    r"(?<!\w)(?:budsjett(?:et)?|budget(?:en)?|prosjektsum(?:men)?|tilbudssum(?:men)?|kontraktsverdi(?:en)?"
    r"|prosjektkostnad(?:er|en)?|totalkostnad(?:en)?|total\s+kostnad|samlet\s+(?:pris|sum|kostnad)|anbudssum"
    r"|fakturabeløp|offertsumma|kontraktsvärde|projektbudget|projektkostnad|kontraktsum|tilbudspris"
    r"|contract\s+value|project\s+(?:budget|cost|value)|total\s+(?:cost|value|price|fee|amount)|invoice\s+(?:total|amount)"
    r"|materialkostnad(?:er|en)?|material\s+costs?|kostnad(?:en|er)?|costs?|pris(?:en)?|price)"
    rf"\s*(?:er|är|is|på|of|:)?\s*:?\s*(?:{_CCY}\s*)?{_NUM_SCALED}",
    re.IGNORECASE,
)
# Beløp med valuta uten nøkkelord («345 kr», «nkr 234,-», «US$1000»): mulig funn.
_CCY_AMOUNT_RE = re.compile(
    rf"(?<![\w.,]){_CCY}\s?{_NUM}(?:,-)?(?![\w%])|(?<![\w.,]){_NUM.replace('?P<v>', '?P<v2>')}\s?(?:{_CCY})(?:,-)?(?![\w])",
)
_UNIT_PRICE_RE = re.compile(
    rf"(?<!\w)(?:enhetspris|stykkpris|styckpris|enhedspris|unit\s+price|price\s+per\s+unit)\s*:?\s*(?:{_CCY}\s*)?{_NUM}",
    re.IGNORECASE,
)
_MARGIN_RE = re.compile(
    r"(?<!\w)(?:margin(?:en)?|bruttomargin|dekningsbidrag|fortjeneste|påslag(?:et)?|rabatt(?:en)?|avslag(?:et)?"
    r"|täckningsbidrag|discount|markup|gross\s+margin|profit\s+margin)"
    r"\s*(?:er|är|is|på|of|:)?\s*:?\s*(?P<v>\d{1,2}(?:[.,]\d{1,2})?\s*%)",
    re.IGNORECASE,
)
_SALARY_RE = re.compile(
    r"(?<!\w)(?:årslønn(?:en)?|månedslønn(?:en)?|grunnlønn(?:en)?|lønn(?:en)?|årslön(?:en)?|månadslön(?:en)?|lön(?:en)?"
    r"|årsløn(?:nen)?|månedsløn(?:nen)?|løn(?:nen)?|salary|annual\s+pay|base\s+pay)"
    rf"(?:\s+(?:per|pr\.?)\s+(?:år|måned|månad|year|month))?\s*(?:er|är|is|på|of|:)?\s*:?\s*(?:{_CCY}\s*)?"
    r"(?P<v>\d{1,3}(?:[ \u00a0.,]\d{3})+|\d{4,7})",
    re.IGNORECASE,
)
_BIBLIO = re.compile(r"\b(?:doi|isbn|issn)\b|doi\.org|\bpp?\.\s*$", re.IGNORECASE)


def _amount_hits(doc: Document) -> list[Hit]:
    out: list[Hit] = []
    rules = [
        (_RATE_KW_RE, "rate", msg("pris med nøkkelord")),
        (_RATE_UNIT_RE, "rate", msg("beløp per time eller dag")),
        (_SUM_KW_RE, "amount", msg("beløp etter nøkkelord")),
        (_UNIT_PRICE_RE, "unit_price", msg("enhetspris")),
        (_MARGIN_RE, "margin", msg("prosentsats etter nøkkelord")),
        (_SALARY_RE, "salary", msg("beløp etter lønnsord")),
        (_CCY_AMOUNT_RE, "amount", msg("beløp med valuta")),
    ]
    for i, b in enumerate(doc.blocks):
        taken: list[tuple[int, int]] = []
        for rx, cat, reason in rules:
            for m in rx.finditer(b.text):
                s, e = next(sp for sp in (m.span(g) for g in ("v", "v2") if g in rx.groupindex) if sp[0] >= 0)
                value = b.text[s:e].rstrip(" .,")
                e = s + len(value)
                if _BIBLIO.search(b.text[max(0, m.start() - 40):m.start()]):
                    continue
                if _YEAR.match(value) and not re.match(rf"\s*{_CCY}", b.text[e:]):
                    continue  # «budsjett 2025» er et år, ikke et beløp
                if any(s < te and ts < e for ts, te in taken):
                    continue
                taken.append((s, e))
                out.append(Hit(cat, value, "possible" if rx is _CCY_AMOUNT_RE else "sure", reason, i, s, e))
    return out


# ------------------------------------------------------------------ virksomheter
# Selskapsform i fast skrivemåte, slik at «as» og «da» i vanlig tekst ikke blir treff.
_LEGAL_FORMS = [
    "ASA", "AS", "ANS", "DA", "KS", "SA", "AB", "HB", "KB", "A/S", "ApS", "I/S", "P/S", "IVS", "Oy", "Oyj",
    "Ltd", "Ltd.", "Limited", "plc", "PLC", "LLP", "LLC", "Inc", "Inc.", "Corp", "Corp.", "Corporation",
    "GmbH", "AG", "KG", "BV", "B.V.", "NV", "N.V.", "SAS", "SARL", "Srl", "S.r.l.", "SpA", "S.p.A.",
]
_LF = "|".join(re.escape(f) for f in sorted(_LEGAL_FORMS, key=len, reverse=True))
_CO_TOKEN = rf"(?!(?:{_LF})(?![\w/]))[A-ZÆØÅÄÖÜÉ0-9][\wÆØÅæøåÄÖÜäöüÉé&.'’-]{{0,60}}"
_CO_LINK = r"(?:og|and|och|&|of|for|i|av|af|von|de|der|the)"
_COMPANY_RE = re.compile(
    rf"(?<![\w&])((?:{_CO_TOKEN})(?:[ \u00a0](?:{_CO_LINK}[ \u00a0])?{_CO_TOKEN}){{0,5}})"
    rf",?[ \u00a0](?P<form>{_LF})(?:[ \u00a0]\(publ\))?(?![\w/])"
)
# Ord som kan stå foran et firmanavn med stor forbokstav uten å være en del av det.
_CO_LEAD = {
    "hos", "med", "fra", "til", "for", "og", "i", "på", "via", "kunden", "leverandøren", "selskapet", "firmaet",
    "at", "from", "to", "with", "by", "the", "and", "customer", "client", "supplier", "vendor", "company",
    "hos", "från", "till", "kunden", "leverantören", "bolaget", "fra", "kunde", "leverandør", "virksomheden",
    "avtale", "kontrakt", "contract", "agreement", "mellom", "between", "mellan", "dear", "kære", "kjære", "hej", "hei",
    "kontakt", "kontakta", "kontakte", "contact", "ring", "send", "se", "om", "about", "re", "sv", "vs", "ifølge",
    "partner", "partneren", "oppdragsgiver", "bestiller", "beställare", "kunde:", "leverandør:",
}


def _company_hits(doc: Document, function_words: frozenset[str]) -> list[Hit]:
    out = []
    for i, b in enumerate(doc.blocks):
        for m in _COMPANY_RE.finditer(b.text):
            name_start = m.start(1)
            cut = max(m.group(1).rfind(". "), m.group(1).rfind(": "))  # ny setning eller ledetekst
            if cut >= 0:
                name_start += cut + 2
            words = b.text[name_start:m.end(1)].split()
            while len(words) > 1 and words[0].replace(".", "").isdigit():
                name_start = b.text.index(words[1], name_start + len(words[0]))
                words = words[1:]
            # Fjern ord foran navnet som bare er setningsstart («Hos Nordlys AS» -> «Nordlys AS»).
            while len(words) > 1 and (words[0].lower() in _CO_LEAD or words[0].lower() in function_words):
                name_start = b.text.index(words[1], name_start + len(words[0]))
                words = words[1:]
            if words[0].lower() in _CO_LEAD or words[0].lower() in function_words:
                continue
            if all(w.isdigit() for w in words):
                continue
            text = b.text[name_start:m.end()]
            out.append(Hit("company", text, "sure", msg("navn med selskapsform ({form})", form=m.group("form")), i, name_start, m.end()))
    return out


# ------------------------------------------------------------------ nettadresser og IP
_URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"'(){}\[\]]{3,}")
_TRAIL = re.compile(r"[.,;:!?)\]]+$")
_INTERNAL_HOST = re.compile(
    r"(?:^|\.)(?:local|lan|internal|intern|corp|intranet|home\.arpa)$|sharepoint\.com$|^intranet\.|^localhost$",
    re.IGNORECASE,
)
_SECRET_QUERY = re.compile(r"[?&](?:token|key|sig|signature|code|password|passwd|secret|sv)=", re.IGNORECASE)
_SHARE_HOST = re.compile(
    r"(?:^|\.)(?:drive\.google\.com|docs\.google\.com|1drv\.ms|onedrive\.live\.com|dropbox\.com|box\.com|"
    r"wetransfer\.com|we\.tl)$",
    re.IGNORECASE,
)
# Del av en delingslenke uten domene, f.eks. når en PDF har brutt lenken over to linjer.
_SHARE_FRAGMENT_RE = re.compile(
    r"(?<![\w/.])(?:[\w-]{1,63}\.){0,8}[a-z]{2,24}/(?:file|document|spreadsheets|presentation|forms|drawings)/d/[\w-]{10,}[^\s<>\"')\]]*",
    re.IGNORECASE,
)
_SHARE_REASON = msg("delingslenke (kan gi tilgang til alle som har lenken)")
_IPV4_RE = re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.]|\.\d)")
_DOC_NETS = tuple(ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"))
_VERSION_BEFORE = re.compile(r"(?:versjon|version|release|build|v)\s*[:=]?\s*$", re.IGNORECASE)


def _url_hits(doc: Document) -> list[Hit]:
    out: list[Hit] = []
    for i, b in enumerate(doc.blocks):
        url_spans: list[tuple[int, int]] = []
        for m in _URL_RE.finditer(b.text):
            url = _TRAIL.sub("", m.group(0))
            if "@" in url.split("/")[2 if "://" in url else 0]:
                continue  # e-post eller brukerinfo håndteres andre steder
            host = (urlparse(url if "://" in url else "https://" + url).hostname or "").lower()
            if host == "doi.org" or host.endswith(".doi.org"):
                continue
            internal = bool(_INTERNAL_HOST.search(host)) or _is_ip(host)
            secret = bool(_SECRET_QUERY.search(url))
            share = bool(_SHARE_HOST.search(host)) or bool(SHARE_PATH.search(url))
            if secret:
                reason = msg("lenke med tilgangsnøkkel i adressen")
            elif share:
                reason = _SHARE_REASON
            elif internal:
                reason = msg("intern adresse")
            else:
                reason = msg("nettadresse")
            level = "sure" if internal or secret or share else "possible"
            out.append(Hit("url", url, level, reason, i, m.start(), m.start() + len(url)))
            url_spans.append((m.start(), m.start() + len(url)))
        for m in _SHARE_FRAGMENT_RE.finditer(b.text):
            if any(s <= m.start() < e for s, e in url_spans):
                continue
            frag = _TRAIL.sub("", m.group(0))
            out.append(Hit("url", frag, "sure", _SHARE_REASON, i, m.start(), m.start() + len(frag)))
            url_spans.append((m.start(), m.start() + len(frag)))
        for m in _IPV4_RE.finditer(b.text):
            if any(s <= m.start() < e for s, e in url_spans):
                continue
            if _VERSION_BEFORE.search(b.text[max(0, m.start() - 20):m.start()]):
                continue
            ip = ipaddress.ip_address(m.group(0))
            if ip.is_unspecified or ip.is_loopback or str(ip) == "255.255.255.255":
                continue
            # Nettmasker (255.255.255.0) og adresser som er satt av til dokumentasjon og eksempler.
            if str(ip).startswith("255.") or any(ip in n for n in _DOC_NETS):
                continue
            level = "sure" if ip.is_private else "possible"
            reason = msg("privat (intern) IP-adresse") if ip.is_private else msg("IP-adresse")
            out.append(Hit("ip_address", m.group(0), level, reason, i, m.start(), m.end()))
    return out


def _function_words() -> frozenset[str]:
    from xlent_scanner_light.wordlists import load_lexicon

    global _FW
    if _FW is None:
        _FW = frozenset().union(*load_lexicon().get("function_words", {}).values())
    return _FW


_FW: frozenset[str] | None = None


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


# ------------------------------------------------------------------ kunder og egendefinerte mønstre
def _list_hits(doc: Document, rx: re.Pattern | None, category: str, reason: str) -> list[Hit]:
    if rx is None:
        return []
    return [
        Hit(category, m.group(0), "sure", reason, i, m.start(), m.end())
        for i, b in enumerate(doc.blocks)
        for m in rx.finditer(b.text)
    ]


def match_pattern(pattern, texts: Iterable[str], limit: int) -> tuple[list[tuple[int, int, int]], bool]:
    """Treff som (tekstnummer, start, slutt), og om hele teksten ble gjennomgått. Et mønster kan
    være skrevet slik at det i praksis aldri blir ferdig; da stoppes det etter CUSTOM_TIMEOUT."""
    out: list[tuple[int, int, int]] = []
    deadline = time.monotonic() + CUSTOM_TIMEOUT
    try:
        for i, text in enumerate(texts):
            left = deadline - time.monotonic()
            if left <= 0:
                return out, False
            for m in pattern.compiled.finditer(text, timeout=left, concurrent=True):
                if not m.group(0).strip():
                    continue
                if len(out) >= limit:
                    return out, False
                out.append((i, m.start(), m.end()))
    except TimeoutError:
        return out, False
    return out, True


def _custom_hits(doc: Document, patterns) -> list[Hit]:
    out: list[Hit] = []
    for p in patterns:
        spans, complete = match_pattern(p, (b.text for b in doc.blocks), MAX_CUSTOM_MATCHES)
        for i, start, end in spans:
            out.append(Hit(f"custom:{p.name}", doc.blocks[i].text[start:end], "sure", msg("egendefinert mønster"), i, start, end,
                           severity=p.severity, label=msg("Egendefinert: {name}", name=p.name)))
        if not complete:
            why = (msg("ga flere enn {n} treff", n=MAX_CUSTOM_MATCHES) if len(spans) >= MAX_CUSTOM_MATCHES
                   else msg("brukte for lang tid og ble stoppet"))
            warning = msg("Mønsteret «{name}» {why}. Resten av dokumentet er ikke sjekket med det.", name=p.name, why=why)
            if warning not in doc.warnings:
                doc.warnings.append(warning)
    return out


def detect_business(doc: Document, settings=None, groups: set[str] | None = None) -> list[Hit]:
    """Alle forretningsfunn. ``groups`` begrenser til «confidential», «financial»,
    «url», «clients» og «custom» (standard: alle)."""
    on = groups if groups is not None else {"confidential", "company", "financial", "url", "clients", "custom"}
    hits: list[Hit] = []
    if "company" in on:
        hits += _company_hits(doc, _function_words())
    if "confidential" in on:
        hits += _confidential(doc)
    if "financial" in on:
        hits += _amount_hits(doc)
    if "url" in on:
        hits += _url_hits(doc)
    if settings is not None:
        if "clients" in on:
            hits += _list_hits(doc, settings.client_regex(), "client", msg("står i kundelisten"))
        if "custom" in on:
            hits += _custom_hits(doc, settings.compiled_patterns())
    for h in hits:
        h.location = doc.blocks[h.block_index].location
    return hits
