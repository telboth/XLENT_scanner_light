"""Mønsterdetektorer: e-post, telefon, nordiske ID-numre, kontonummer, IBAN,
organisasjonsnummer, betalingskort og hemmeligheter.

Portert og forenklet fra XLENT Scanner v1.9.20. Alle tallbaserte funn valideres
(kontrollsiffer, dato, kjent prefiks) der formatet har en kontroll. Tall som har
riktig format men feil kontrollsiffer gis nivå "possible" og egen begrunnelse,
slik at brukeren ser hvorfor.

Hvert funn har en kategori, et nivå ("sure" eller "possible") og en kort
begrunnelse. Overlappende funn løses etter prioritet (mest spesifikk vinner).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date

from xlent_scanner_light.extract import LINE, Document
from xlent_scanner_light.i18n import msg

# Kategorier, i prioritet ved overlapp (først vinner).
CATEGORIES = {
    "secret": "Hemmelighet",
    "credit_card": "Betalingskort",
    "iban": "IBAN",
    "fodselsnummer_no": "Fødselsnummer (NO)",
    "personnummer_se": "Personnummer (SE)",
    "cpr_dk": "CPR-nummer (DK)",
    "bank_account_no": "Kontonummer (NO)",
    "org_nr_no": "Org.nr. (NO)",
    "org_nr_se": "Org.nr. (SE)",
    "cvr_dk": "CVR-nr. (DK)",
    "email": "E-post",
    "phone": "Telefon",
}
_PRIORITY = {c: i for i, c in enumerate(CATEGORIES)}


@dataclass
class PatternFinding:
    category: str
    text: str
    level: str  # "sure" eller "possible"
    reason: str
    block_index: int
    start: int
    end: int
    location: str = ""


# ------------------------------------------------------------------ e-post
# Lokaldelen tillater bokstaver utenfor ASCII (lærke.bach@...), som moderne e-post gjør.
EMAIL_RE = re.compile(
    r"(?<![\w.+-])([\w.%+-]{1,64})@([\w-]{1,63}(?:\.[\w-]{1,63})*\.[^\W\d_]{2,})(?![\w-])"
)


def email_local_parts(text: str) -> list[list[str]]:
    """Lokaldelen av hver e-postadresse, delt på . _ - (ola.nordmann -> [ola, nordmann])."""
    parts = []
    for m in EMAIL_RE.finditer(text):
        tokens = [t for t in re.split(r"[._\-+0-9]+", m.group(1).lower()) if t]
        if tokens:
            parts.append(tokens)
    return parts


# ------------------------------------------------------------------ hjelpere
def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _mod11(digits: list[int], weights: list[int]) -> int:
    rest = sum(d * w for d, w in zip(digits, weights)) % 11
    if rest == 0:
        return 0
    ctrl = 11 - rest
    return -1 if ctrl == 10 else ctrl


def _luhn(digits: str) -> bool:
    total = 0
    parity = len(digits) % 2
    for i, ch in enumerate(digits):
        v = int(ch) * 2 if i % 2 == parity else int(ch)
        total += v - 9 if v > 9 else v
    return total % 10 == 0


def _valid_date(year: int, month: int, day: int) -> bool:
    try:
        date(year, month, day)
        return True
    except ValueError:
        return False


# ------------------------------------------------------------------ Norge
_FNR_RE = re.compile(r"(?<![\d.,])(\d{6}) ?(\d{5})(?!\d|[.,]\d)")
_K1 = [3, 7, 6, 1, 8, 9, 4, 5, 2]
_K2 = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]


def _fnr_date_ok(s: str) -> tuple[bool, bool]:
    """(gyldig dato, er D-nummer)."""
    day, month = int(s[:2]), int(s[2:4])
    dnr = 40 < day <= 71
    if dnr:
        day -= 40
    return 1 <= day <= 31 and 1 <= month <= 12, dnr


def valid_fnr(s: str) -> bool:
    if len(s) != 11 or not s.isdigit() or not _fnr_date_ok(s)[0]:
        return False
    d = [int(c) for c in s]
    k1 = _mod11(d[:9], _K1)
    k2 = _mod11(d[:10], _K2)
    return k1 == d[9] and k2 == d[10]


_KONTO_RE = re.compile(
    r"(?<![\d.,])(?:(\d{4})[. ](\d{2})[. ](\d{5})|(\d{11}))(?!\d|[.,]\d)"
)
# Annen gruppering som noen banker og skjemaer bruker: 1234.5678.903 eller 1234 5678 903.
_KONTO_443_RE = re.compile(r"(?<![\d.,])\d{4}([. ])\d{4}\1\d{3}(?!\d|[.,]\d)")
_KONTO_W = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]


def valid_konto(s: str) -> bool:
    if len(s) != 11 or not s.isdigit():
        return False
    d = [int(c) for c in s]
    k = _mod11(d[:10], _KONTO_W)
    return k != -1 and k == d[10]


_ORGNR_RE = re.compile(r"(?<![\d.,])([89]\d{2}) ?(\d{3}) ?(\d{3})(?!\d|[.,]\d)")
_ORGNR_W = [3, 2, 7, 6, 5, 4, 3, 2]


def valid_orgnr_no(s: str) -> bool:
    if len(s) != 9 or not s.isdigit():
        return False
    d = [int(c) for c in s]
    k = _mod11(d[:8], _ORGNR_W)
    return k != -1 and k == d[8]


# ------------------------------------------------------------------ Sverige og Danmark
# 6+4 med bindestrek eller pluss (ÅÅMMDD-NNNK), eller 12 siffer (ÅÅÅÅMMDDNNNK).
# Dansk CVR: 8 sifre, mod 11 med vekter 2,7,6,5,4,3,2,1. Danske telefonnumre har også 8 sifre,
# så CVR krever en ledetekst (CVR, CVR-nr., SE-nr.) eller DK-prefiks som i momsnummer.
_CVR_RE = re.compile(
    r"(?i)(?:\b(?:cvr|se)(?:[ -]?(?:nr|nummer|no)\.?)?\s*[:.]?\s*(?:DK[ -]?)?|\bDK[ -]?)"
    r"(?P<n>\d{2} ?\d{2} ?\d{2} ?\d{2})(?![\d])"
)
_CVR_W = [2, 7, 6, 5, 4, 3, 2, 1]


def valid_cvr(s: str) -> bool:
    d = _digits(s)
    return len(d) == 8 and d[0] != "0" and sum(int(c) * w for c, w in zip(d, _CVR_W)) % 11 == 0


_SE_DK_RE = re.compile(r"(?<![\d.,-])(?:(\d{2})?(\d{6})([-+])(\d{4})|((?:19|20)\d{10}))(?!\d|[.,]\d)")
_CPR_W = [4, 3, 2, 7, 6, 5, 4, 3, 2, 1]


def _se_kind(ten: str) -> str | None:
    """'personnummer', 'samordningsnummer', 'orgnr' eller None."""
    mm, dd = int(ten[2:4]), int(ten[4:6])
    if not _luhn(ten):
        return None
    if int(ten[2]) >= 2:
        return "orgnr"
    if 1 <= mm <= 12 and 1 <= dd <= 31:
        return "personnummer"
    if 1 <= mm <= 12 and 61 <= dd <= 91:
        return "samordningsnummer"
    return None


def _cpr_date_ok(ten: str) -> bool:
    day, month = int(ten[:2]), int(ten[2:4])
    return 1 <= day <= 31 and 1 <= month <= 12


# ------------------------------------------------------------------ IBAN og kort
_IBAN_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?)(?![A-Z0-9])")


def valid_iban(raw: str) -> bool:
    s = raw.replace(" ", "").upper()
    if not 15 <= len(s) <= 34:
        return False
    rearranged = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in rearranged)
    return int(num) % 97 == 1


_CARD_RE = re.compile(
    r"(?<![\d-])(\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}|\d{4}[ -]?\d{6}[ -]?\d{5})(?![\d-])"
)


def _card_brand(d: str) -> str | None:
    if len(d) == 16:
        if d[0] == "4":
            return "Visa"
        if d[:2] in {"51", "52", "53", "54", "55"} or "2221" <= d[:4] <= "2720":
            return "Mastercard"
        if d[:4] == "6011" or d[:2] == "65":
            return "Discover"
    if len(d) == 15 and d[:2] in {"34", "37"}:
        return "American Express"
    return None


# ------------------------------------------------------------------ telefon
_PHONE_RE = re.compile(
    r"(?<![\w+])(?:"
    # Internasjonalt: +47 / 0047 / +46 osv. fulgt av 6-12 siffer i grupper.
    r"(?:\+|00)(?:47|46|45|358|354|44|49|33|34|31|32|41|43|48|1)[ -]?(?:\(0\)[ -]?)?\d{1,4}(?:[ -]?\d{2,4}){1,4}"
    # Norge uten landkode: mobil og fast.
    r"|[49]\d{2} ?\d{2} ?\d{3}|[49]\d ?\d{2} ?\d{2} ?\d{2}|[49]\d{7}"
    r"|[2357]\d ?\d{2} ?\d{2} ?\d{2}|[2357]\d{7}"
    # Sverige uten landkode: 07X-XXX XX XX, 08-XXX XX XX, 0XX-XX XX XX.
    r"|07\d[- ]?\d{3} ?\d{2} ?\d{2}|08[- ]?\d{3} ?\d{2} ?\d{2}|0[1-9]\d[- ]\d{2} ?\d{2} ?\d{2}"
    r")(?![\w-])"
)
# Nordamerikansk format: (234) 567-8901, eventuelt med +1 foran.
_PHONE_NANP_RE = re.compile(r"(?<![\w+])(?:\+?0?1[ -]?)?\([2-9]\d{2}\)[ -]?\d{3}[ -]\d{4}(?![\w-])")
_KONTO_CONTEXT = re.compile(r"(?i)(?:konto|account|bank|kontonr|kontonummer|IBAN)\w*\b(?:[^.\n]|\.(?=\d)){0,140}$")
_PHONE_CONTEXT = re.compile(
    r"(?i)\b(?:tlf|tel|telefon|phone|mobil|mobile|mob|fax|ring|call|sms|direkte|direct)\b\.?:?\s*$"
)
# Tall som er noe annet enn en konto: artikkel-, vare-, serie- og ordrenummer.
_NUMBER_CONTEXT = re.compile(
    r"(?i)\b(?:art(?:ikkel|ikel)?|vare|varu|item|part|serie|serial|lot|ordre|order|faktura|invoice|sak|case|ref|"
    r"kunde|customer|avtale|produkt|product)\w*\s*(?:nr|no|nummer|number)?\.?\s*[:#-]?\s*$"
)
_INVOICE_CONTEXT = re.compile(
    r"(?i)(?:faktura|invoice|ordre|order|sak|case|ref|kundenr|kunde-nr|avtalenr)\w*\s*(?:nr|no|nummer|number)?\.?\s*[:#-]?\s*$"
)


def _looks_like_date(digits: str) -> bool:
    if len(digits) != 8:
        return False
    d, m, y = int(digits[:2]), int(digits[2:4]), int(digits[4:])
    if 1900 <= y <= 2099 and _valid_date(y, m, d):
        return True
    y, m, d = int(digits[:4]), int(digits[4:6]), int(digits[6:])
    return 1900 <= y <= 2099 and _valid_date(y, m, d)


# ------------------------------------------------------------------ hemmeligheter
_SECRET_PATTERNS = [
    ("AWS-nøkkel", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("OpenAI-nøkkel", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{40,}\b")),
    ("Anthropic-nøkkel", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{40,}\b")),
    ("GitHub-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{36,}\b")),
    ("Azure Storage-nøkkel", re.compile(r"AccountKey=[A-Za-z0-9+/=]{40,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")),
    ("Privat nøkkel (PEM)", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    ("Bearer-token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-.=]{20,}")),
    (
        "Passord eller nøkkel i klartekst",
        re.compile(
            r"(?i)\b(?:passord|password|passwd|pwd|lösenord|losenord|adgangskode|kodeord|"
            r"api[_ -]?key|api[_ -]?nøkkel|secret|client[_ -]?secret|token)\s*[:=]\s*['\"]?[^\s'\",;]{6,}"
        ),
    ),
]
_ENTROPY_RE = re.compile(r"(?<![\w+/=-])([A-Za-z0-9_+/=-]{24,100})(?![\w+/=-])")


def _entropy(s: str) -> float:
    n = len(s)
    counts: dict[str, int] = {}
    for c in s:
        counts[c] = counts.get(c, 0) + 1
    return -sum(k / n * math.log2(k / n) for k in counts.values())


_SEGMENT = re.compile(r"[A-ZÆØÅ]?[a-zæøå]+|[A-ZÆØÅ]+(?![a-zæøå])")
_VOWEL = re.compile(r"[aeiouyæøåAEIOUYÆØÅ]")
_CONSONANT_RUN = re.compile(r"[b-df-hj-np-tv-xzB-DF-HJ-NP-TV-XZ]{5,}")


def _wordlike(seg: str) -> bool:
    return len(seg) >= 3 and bool(_VOWEL.search(seg)) and not _CONSONANT_RUN.search(seg)


def _readable(s: str) -> bool:
    """Sann når strengen for det meste består av lesbare ord, f.eks. en filsti eller en
    URL-del som «content_CVPR_2019/html/Krull_Noise2Void». Tilfeldige nøkler deles opp i
    korte biter uten vokaler; målt på 60 000 tilfeldige nøkler slår dette til på under 0,5 %."""
    segs = _SEGMENT.findall(s)
    letters = sum(len(x) for x in segs)
    if not letters:
        return False
    words = [x for x in segs if _wordlike(x)]
    return sum(len(x) for x in words) / letters >= 0.7 and sum(len(x) >= 4 for x in words) >= 3


def _random_token(s: str) -> bool:
    """Lang streng med høy entropi og blanding av tegnklasser (ikke ord, filnavn eller URL-sti)."""
    classes = sum(bool(re.search(p, s)) for p in (r"[a-z]", r"[A-Z]", r"\d"))
    # Minst fire siffer skiller nøkler fra filnavn som «Prosjektplan_Versjon2_Endelig».
    return classes >= 3 and sum(c.isdigit() for c in s) >= 4 and _entropy(s) >= 4.0 and not _readable(s)


# Delings- og dokumentlenker: ID-en i stien er tilfeldig, men er en adresse, ikke en nøkkel.
# Lenken rapporteres som nettadresse (delingslenke) i stedet.
SHARE_PATH = re.compile(
    r"(?:^|/)(?:file|document|spreadsheets|presentation|forms|drawings)/d/|/drive/(?:u/\d+/)?folders/|"
    r"(?:^|/)(?:s|scl/fi|scl/fo|sh)/[A-Za-z0-9_-]{8,}|/:[a-z]:/[a-z]/|/open\?id=",
    re.IGNORECASE,
)
_URL_START = re.compile(r"^(?:[a-z][a-z0-9+.-]*://|www\.|[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}/|(?:com|net|org|no|se|dk|io|ms|me|be)/)",
                        re.IGNORECASE)
# Nettadresser der nøkkelen står i stien med vilje (webhooks): stien er en hemmelighet.
_SECRET_URL = re.compile(
    r"hooks\.slack\.com|/api/webhooks/|webhook\.office\.com|outlook\.office\.com/webhook|api\.telegram\.org/bot",
    re.IGNORECASE,
)


def _url_path_id(text: str, start: int, end: int) -> bool:
    """Sann når den tilfeldige strengen er en del av stien i en nettadresse eller delingslenke
    (også når domenet er kuttet bort av et linjeskift i en PDF). Verdier i spørreparametere
    (?sig=, &token=) og webhook-adresser regnes fortsatt som mulige nøkler."""
    ws = max(text.rfind(c, 0, start) for c in " \t\n\"'(<[") + 1
    we = min((i for i in (text.find(c, end) for c in " \t\n\"')>]") if i >= 0), default=len(text))
    word = text[ws:we]
    if not (_URL_START.match(word) or SHARE_PATH.search(word)):
        return False
    if _SECRET_URL.search(word):
        return False
    before = text[ws:start]
    token = text[start:end]
    in_query = "?" in before or "=" in token or "&" in before
    return not in_query


# ------------------------------------------------------------------ hovedfunksjon
def _scan_block(text: str, before: str = "") -> list[tuple[str, int, int, str, str]]:
    """Returnerer (kategori, start, slutt, nivå, begrunnelse) for én tekstblokk. ``before`` er
    linjen foran når teksten er brutt over flere linjer (PDF), og brukes bare som ledetekst."""
    out: list[tuple[str, int, int, str, str]] = []

    for label, rx in _SECRET_PATTERNS:
        for m in rx.finditer(text):
            out.append(("secret", m.start(), m.end(), "sure", msg(label)))
    for m in _ENTROPY_RE.finditer(text):
        if _random_token(m.group(1)) and not _url_path_id(text, m.start(1), m.end(1)):
            out.append(("secret", m.start(1), m.end(1), "possible", msg("lang tilfeldig streng (mulig nøkkel)")))

    for m in _CARD_RE.finditer(text):
        d = _digits(m.group(1))
        brand = _card_brand(d)
        if brand and _luhn(d):
            out.append(("credit_card", m.start(1), m.end(1), "sure", msg("{brand}, gyldig Luhn", brand=brand)))

    for m in _IBAN_RE.finditer(text):
        if valid_iban(m.group(1)):
            out.append(("iban", m.start(1), m.end(1), "sure", msg("gyldig IBAN-kontroll (mod 97)")))

    for m in _FNR_RE.finditer(text):
        s = m.group(1) + m.group(2)
        date_ok, dnr = _fnr_date_ok(s)
        if valid_fnr(s):
            out.append(("fodselsnummer_no", m.start(), m.end(), "sure",
                        msg("D-nummer, gyldige kontrollsifre") if dnr else msg("gyldig dato og kontrollsifre")))
        elif date_ok and not valid_konto(s):
            out.append(("fodselsnummer_no", m.start(), m.end(), "possible",
                        msg("format som fødselsnummer, men feil kontrollsiffer")))

    for m in _CVR_RE.finditer(text):
        n = m.group("n")
        if valid_cvr(n):
            out.append(("cvr_dk", m.start("n"), m.end("n"), "sure", msg("dansk CVR-nr., gyldig mod 11")))
        elif m.group(0)[:2].lower() == "cv":
            out.append(("cvr_dk", m.start("n"), m.end("n"), "possible", msg("CVR-ledetekst, men feil kontrollsiffer")))

    for m in _SE_DK_RE.finditer(text):
        if m.group(5):
            ten = m.group(5)[2:]
        else:
            century, six, _sep, four = m.group(1), m.group(2), m.group(3), m.group(4)
            if century and century not in {"19", "20"}:
                continue
            ten = six + four
        kind = _se_kind(ten)
        if kind in {"personnummer", "samordningsnummer"}:
            out.append(("personnummer_se", m.start(), m.end(), "sure", msg("personnummer, gyldig Luhn") if kind == "personnummer" else msg("samordningsnummer, gyldig Luhn")))
        elif kind == "orgnr":
            out.append(("org_nr_se", m.start(), m.end(), "sure", msg("svensk org.nr., gyldig Luhn")))
        elif m.group(3) == "-" and not m.group(1) and _cpr_date_ok(ten):
            mod11 = sum(int(c) * w for c, w in zip(ten, _CPR_W)) % 11 == 0
            # CPR utstedt etter 2007 følger ikke alltid mod 11, så datoformatet alene gir "mulig".
            out.append(("cpr_dk", m.start(), m.end(), "sure" if mod11 else "possible",
                        msg("CPR, gyldig mod 11") if mod11 else msg("datoformat ddmmåå-nnnn (CPR uten mod 11)")))

    for m in _KONTO_RE.finditer(text):
        d = _digits(m.group(0))
        if valid_konto(d) and not valid_fnr(d):
            out.append(("bank_account_no", m.start(), m.end(), "sure", msg("gyldig kontrollsiffer (mod 11)")))
        elif _KONTO_CONTEXT.search((before + " " + text[:m.start()])[-160:]) and not _looks_like_date(d[:8]):
            out.append(("bank_account_no", m.start(), m.end(), "possible",
                        msg("kontonummerformat etter «konto/account», men feil kontrollsiffer")))

    for m in _KONTO_443_RE.finditer(text):
        d = _digits(m.group(0))
        if valid_fnr(d) or _NUMBER_CONTEXT.search(text[max(0, m.start() - 30):m.start()]):
            continue
        context = _KONTO_CONTEXT.search((before + " " + text[:m.start()])[-160:])
        if not context and (re.search(r"\d[ ,;]+$", text[:m.start()]) or re.match(r"[ ,;]+\d", text[m.end():])
                            or 1900 <= int(d[:4]) <= 2099):
            continue  # del av en tabellrad eller tallrekke, eller starter med et årstall
        if valid_konto(d):
            out.append(("bank_account_no", m.start(), m.end(), "sure" if context else "possible",
                        msg("gyldig kontrollsiffer (mod 11), gruppert 4-4-3") if context
                        else msg("gyldig kontrollsiffer (mod 11), men uvanlig gruppering og ingen «konto» foran")))
        elif context and not _looks_like_date(d[:8]):
            out.append(("bank_account_no", m.start(), m.end(), "possible",
                        msg("kontonummerformat etter «konto/account», men feil kontrollsiffer")))

    for m in _ORGNR_RE.finditer(text):
        if valid_orgnr_no(_digits(m.group(0))):
            out.append(("org_nr_no", m.start(), m.end(), "sure", msg("gyldig kontrollsiffer (mod 11)")))

    for m in EMAIL_RE.finditer(text):
        out.append(("email", m.start(), m.end(), "sure", msg("e-postadresse")))

    for m in _PHONE_RE.finditer(text):
        raw = m.group(0)
        d = _digits(raw)
        before = text[max(0, m.start() - 40) : m.start()]
        intl = raw.startswith(("+", "00"))
        if not intl and _looks_like_date(d):
            continue
        if _INVOICE_CONTEXT.search(before):
            continue
        if re.fullmatch(r"(?:19|20)\d{2}-(?:19|20)\d{2}", raw):
            continue
        has_context = bool(_PHONE_CONTEXT.search(before))
        if not intl and not has_context and (
            re.search(r"\d[ ,;]+$", before) or re.match(r"[ ,;]+\d", text[m.end() :])
        ):
            continue  # del av en lengre tallrekke (tabell, akse), ikke et telefonnummer
        if intl:
            reason = msg("internasjonalt nummer med landkode")
        elif has_context:
            reason = msg("telefonformat med «tlf/mobil» foran")
        else:
            reason = msg("nordisk telefonformat")
        out.append(("phone", m.start(), m.end(), "sure", reason))
    for m in _PHONE_NANP_RE.finditer(text):
        out.append(("phone", m.start(), m.end(), "sure", msg("nordamerikansk telefonformat")))
    return out


def detect_patterns(doc: Document) -> list[PatternFinding]:
    findings: list[PatternFinding] = []
    for i, block in enumerate(doc.blocks):
        prev = doc.blocks[i - 1] if i else None
        before = prev.text if prev is not None and prev.kind == LINE and block.kind == LINE else ""
        raw = _scan_block(block.text, before)
        # Mest spesifikke kategori vinner ved overlapp; ved lik kategori vinner lengste.
        raw.sort(key=lambda r: (_PRIORITY[r[0]], r[3] != "sure", -(r[2] - r[1])))
        taken: list[tuple[int, int]] = []
        for cat, s, e, level, reason in raw:
            if any(s < te and ts < e for ts, te in taken):
                continue
            taken.append((s, e))
            findings.append(PatternFinding(cat, block.text[s:e], level, reason, i, s, e, block.location))
    findings.sort(key=lambda f: (f.block_index, f.start))
    return findings
