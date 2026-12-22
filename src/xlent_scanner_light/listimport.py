"""Hent lister (kunder, svarteliste, hviteliste) fra Excel, CSV, Word eller ren tekst.

Modulen leser bare filen og foreslår hva som kan legges til. Brukeren ser forslaget og
bekrefter før noe lagres. Filen lagres ikke, og innholdet logges aldri.

Ekte lister har titler over tabellen, flere kolonner, tomme rader, like oppføringer og
kundenumre. Derfor returneres én kandidat per kolonne, med den mest sannsynlige først.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from xlent_scanner_light.business import _LEGAL_FORMS
from xlent_scanner_light.extract import (
    UnsupportedFormat,
    check_office,
    check_spans,
    decode_text,
)
from xlent_scanner_light.i18n import join, msg
from xlent_scanner_light.settings import MAX_ENTRIES, clean_entries
from xlent_scanner_light.wordlists import load_lexicon, load_wordlists, normalize

LIST_SUFFIXES = {".xlsx", ".csv", ".docx", ".txt"}
MAX_LIST_BYTES = 20 * 2**20
MAX_ROWS = 20_000  # per ark eller tabell
MAX_COLUMNS = 60
HEADER_SEARCH_ROWS = 15
_OLD_FORMATS = {".xls": ".xlsx", ".doc": ".docx"}

# Kolonneoverskrifter som tyder på navn, og som tyder på noe annet.
_NAME_WORDS = {
    "navn", "namn", "name", "names", "kunde", "kunder", "kundenavn", "kundeliste", "kund", "kunden", "kundnamn", "kundlista",
    "customer", "customers", "client", "clients", "company", "companies", "firma", "firmanavn", "firmaer", "selskap",
    "selskaper", "selskapsnavn", "bedrift", "bedrifter", "bedriftsnavn", "virksomhet", "virksomheter", "virksomhed",
    "företag", "företagsnamn", "bolag", "bolagsnamn", "organisasjon", "organisasjoner", "organisation", "organization",
    "account", "konto", "leverandør", "leverandører", "leverantör", "supplier", "suppliers", "vendor", "juridisk",
}
_TERM_WORDS = {
    "ord", "uttrykk", "uttryck", "udtryk", "begrep", "begreper", "term", "terms", "word", "words", "tekst", "text",
    "prosjekt", "prosjekter", "prosjektnavn", "projekt", "projektnamn", "projektnavn", "project", "projects",
    "kodenavn", "kodnamn", "liste", "list", "svarteliste", "hviteliste", "blacklist", "whitelist",
}
_OTHER_WORDS = {
    "nr", "no", "nummer", "number", "id", "kode", "kod", "code", "kundenr", "kundenummer", "kundnr", "kundnummer",
    "orgnr", "org", "organisasjonsnummer", "organisationsnummer", "cvr", "epost", "e-post", "email", "e-mail", "mail",
    "telefon", "tlf", "phone", "mobil", "adresse", "adress", "address", "postnr", "postnummer", "poststed", "sted", "by",
    "stad", "city", "land", "country", "dato", "datum", "date", "år", "year", "status", "type", "kategori", "category",
    "omsetning", "omsättning", "revenue", "beløp", "belopp", "amount", "pris", "price", "kontakt", "kontaktperson",
    "contact", "person", "ansvarlig", "ansvarig", "owner", "rolle", "role", "merknad", "kommentar", "comment", "notes",
    "bransje", "bransch", "industry", "region", "avdeling", "department", "segment", "url", "nettside", "website",
}
_LINK_WORDS = {"på", "av", "for", "of", "og", "and", "och", "the", "full", "offisielt", "official"}
_HEADER_WORDS = _NAME_WORDS | _TERM_WORDS | _OTHER_WORDS

# Vanlige ord som også er firmanavn eller typiske listeord. Alene i en liste gir de funn i nesten
# alle dokumenter. Suppleres med funksjonsord, måneder, steder og fornavn fra ordlistene.
_COMMON = {normalize(w) for w in """
    arbeid avtale bane bank bygg data digital drift energi finans forsikring fokus fremtid frende gruppe handel helse
    hjem hus idé ide industri kapital klima konsult kontakt kraft kvalitet lager ledelse leverandør løsning marked media
    miljø møte nett norge norsk nordic nordisk partner plan plattform posten produkt prosjekt rapport salg sikkerhet
    skole sport stat strategi støtte system team teknologi tjeneste transport trygg utvikling vann vei vekst verdi vår vy
    arbete avtal bygga försäkring framtid handla hälsa hem kvalitet ledning lösning marknad möte rapport skola säkerhet
    försäljning tjänst utveckling vatten väg värde sverige svensk danmark dansk aftale fremtiden sundhed løsninger
    sikkerhed skole udvikling vand vej virksomhed ydelse
    agreement apple business capital care choice cloud company consulting customer design energy finance focus future
    global group growth health home house industry insurance market meta next network office one orange partner people
    power product project public quality report sales security service services shell solution solutions square strategy
    support target team tech technology trust union value vision visa water
    ukjent annet diverse test ingen total sum unknown other various none n/a
""".split()}

_BULLET = re.compile(r"^\s*(?:[•·▪◦‣*–—-]\s+|\d{1,3}[.)]\s+)")
_LEGAL_TAIL = re.compile(
    r",?\s+(?:" + "|".join(re.escape(f) for f in sorted(_LEGAL_FORMS, key=len, reverse=True)) + r")(?:\s*\(publ\))?$",
    re.IGNORECASE)
_NOT_A_NAME = re.compile(r"[\d\s.,:/+%()-]*|\S+@\S+|(?:https?://|www\.)\S+", re.IGNORECASE)


@dataclass
class Column:
    label: str
    header: str = ""
    values: list[str] = field(default_factory=list)
    duplicates: int = 0
    truncated: bool = False


@dataclass
class ListFile:
    columns: list[Column] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ vurdering av enkeltord
@cache
def _lexicon_words() -> frozenset[str]:
    lex = load_lexicon()
    return frozenset().union(*lex["function_words"].values(), *lex["time_words"].values(), _COMMON)


def risk_reason(text: str) -> str | None:
    """Hvorfor oppføringen trolig gir mange falske treff, eller None. Flere ord sammen er
    som regel spesifikke nok; det er korte og vanlige enkeltord som er problemet."""
    key = normalize(" ".join(text.split()))
    if not any(c.isalpha() for c in key):
        return msg("bare tall eller tegn")
    if len(key) <= 3:
        return msg("svært kort")
    if " " in key:
        return None
    if key in _lexicon_words():
        return msg("vanlig ord")
    words = load_wordlists()
    if words.is_place(key):
        return msg("stedsnavn")
    info = words.first(key)
    if info is not None and info.bucket >= 3:
        return msg("vanlig fornavn")
    return None


def short_name(text: str) -> str | None:
    """Firmanavnet uten selskapsform («Fjordlys Konsult AS» -> «Fjordlys Konsult»)."""
    short = _LEGAL_TAIL.sub("", text).strip()
    return short if short and short != text else None


# ------------------------------------------------------------------ lesing
def read_list(path: str | Path, kind: str = "clients") -> ListFile:
    """Leser filen og returnerer kandidatkolonner, den mest sannsynlige først.
    ``kind`` er listen det importeres til: «clients», «deny» eller «allow»."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in _OLD_FORMATS:
        raise UnsupportedFormat(msg("Gamle {suffix}-filer støttes ikke. Åpne filen og lagre den som {new}.",
                                    suffix=suffix, new=_OLD_FORMATS[suffix]))
    readers = {".xlsx": _xlsx, ".csv": _csv, ".docx": _docx, ".txt": _txt}
    if suffix not in readers:
        raise UnsupportedFormat(msg("Velg en Excel-fil (.xlsx), CSV-fil, Word-fil (.docx) eller tekstfil (.txt)."))
    out = ListFile()
    try:
        readers[suffix](p, out)
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        if isinstance(exc, UnsupportedFormat):
            raise
        raise UnsupportedFormat(msg("Filen kunne ikke leses. Er den passordbeskyttet eller skadet? "
                                    "Åpne den, lagre en kopi uten passord og prøv igjen.")) from exc
    out.columns = [c for c in out.columns if c.values]
    if not out.columns:
        raise UnsupportedFormat(msg("Fant ingen tekst å hente i filen."))
    out.columns.sort(key=lambda c: -_score(c, kind))  # stabil: ellers samme rekkefølge som i filen
    if len(out.columns) > MAX_COLUMNS:
        out.notes.append(msg("Filen har {n} kolonner. Bare {max} vises.", n=len(out.columns), max=MAX_COLUMNS))
        out.columns = out.columns[:MAX_COLUMNS]
    return out


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:-[^\W_]+)*", normalize(text))


def _is_header(text: str) -> bool:
    """Sann når cellen bare består av typiske overskriftsord («Kundenavn», «Org.nr.», «Kunder 2026:»)."""
    tokens = _tokens(text)
    return (0 < len(tokens) <= 5 and any(t in _HEADER_WORDS for t in tokens)
            and all(t in _HEADER_WORDS or t in _LINK_WORDS or t.isdigit() for t in tokens))


def _score(col: Column, kind: str) -> float:
    tokens = set(_tokens(col.header))
    wanted = _NAME_WORDS if kind == "clients" else _TERM_WORDS | _NAME_WORDS
    score = 0.0
    if tokens & wanted:
        score += 2
    if tokens & _OTHER_WORDS:
        score -= 2
    names = sum(1 for v in col.values if not _NOT_A_NAME.fullmatch(v))
    score += 3 * names / len(col.values)
    # En kolonne der de samme få verdiene går igjen («Aktiv», «Oslo») er en kategori, ikke en navneliste.
    return score + len(col.values) / (len(col.values) + col.duplicates)


def _column(label: str, header: str, raw: Iterable[str]) -> Column:
    texts = [" ".join(t.split()) for t in raw]
    texts = [t for t in texts if t]
    values = clean_entries(texts, limit=MAX_ENTRIES + 1)
    truncated = len(values) > MAX_ENTRIES
    return Column(label, header, values[:MAX_ENTRIES], 0 if truncated else len(texts) - len(values), truncated)


def _letter(index: int) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(index + 1)


def _header_row(rows: list[list[str]]) -> int | None:
    """Indeksen til overskriftsraden, eller None. Titler over tabellen («Kundeliste 2026») hoppes over
    fordi raden med flest overskriftsceller vinner."""
    best, best_n = None, 0
    for i, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
        n = sum(1 for c in row if c and _is_header(c))
        if n > best_n and 2 * n >= sum(1 for c in row if c):
            best, best_n = i, n
    if best is not None or len(rows) < 3:
        return best
    # Ukjente overskrifter: første rad er bare tekst, mens en kolonne under er tall.
    first = rows[0]
    if sum(1 for c in first if c) >= 2 and not any(c and _NOT_A_NAME.fullmatch(c) for c in first):
        for i in range(len(first)):
            below = [r[i] for r in rows[1:] if i < len(r) and r[i]]
            if first[i] and below and all(_NOT_A_NAME.fullmatch(c) for c in below):
                return 0
    return None


def _table(rows: list[list[str]], where: str, out: ListFile) -> None:
    rows = [r for r in rows if any(r)]
    if not rows:
        return
    head = _header_row(rows)
    header = rows[head] if head is not None else []
    body = rows[head + 1:] if head is not None else rows
    for i in range(max(map(len, rows))):
        name = " ".join(header[i].split()) if i < len(header) else ""
        label = join(x for x in (where, name or msg("kolonne {letter}", letter=_letter(i))) if x)
        out.columns.append(_column(label, name, (r[i] for r in body if i < len(r))))


def _cell(value) -> str:
    """Tekst og tall fra en Excel-celle. Datoer og sann/usann er aldri navn."""
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return ""
    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)


def _xlsx(path: Path, out: ListFile) -> None:
    from openpyxl import load_workbook

    check_office(path, ".xlsx")
    wb = load_workbook(str(path), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            # Noen systemer skriver feil størrelse på arket; da ville bare første celle blitt lest.
            ws.reset_dimensions()
            rows = []
            for n, row in enumerate(ws.iter_rows(values_only=True)):
                if n >= MAX_ROWS:
                    out.notes.append(msg("Arket «{sheet}» er langt. Bare de første {max} radene er lest.", sheet=ws.title, max=MAX_ROWS))
                    break
                rows.append([_cell(v) for v in row])
            _table(rows, msg("Ark {sheet}", sheet=ws.title), out)
    finally:
        wb.close()


def _delimiter(lines: list[str]) -> str | None:
    """Skilletegnet som deler linjene mest likt, eller None for én kolonne. Et komma som bare
    står i noen av navnene («Fjord, Berg & Co») er ikke et skilletegn."""
    if not lines:
        return None
    for d in ";\t,":
        counts = Counter(sum(1 for _ in row) for row in csv.reader(lines, delimiter=d))
        n, times = counts.most_common(1)[0]
        if n > 1 and times >= 0.8 * len(lines):
            return d
    return None


def _csv(path: Path, out: ListFile) -> None:
    text, _enc = decode_text(path.read_bytes())
    delimiter = None
    if m := re.match(r"sep=(.)\r?\n", text):  # Excel-hint på første linje
        delimiter, text = m.group(1), text[m.end():]
    if delimiter is None:
        delimiter = _delimiter([ln for ln in text.splitlines() if ln.strip()][:200])
    if delimiter is None:
        rows = [[ln.strip().strip('"')] for ln in text.splitlines()]
    else:
        rows = [[" ".join(c.split()) for c in row] for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    if len(rows) > MAX_ROWS:
        out.notes.append(msg("Filen er lang. Bare de første {max} radene er lest.", max=MAX_ROWS))
    _table(rows[:MAX_ROWS], "", out)


def _prose(text: str) -> bool:
    return len(text) > 80 or len(text.split()) > 8 or (text.endswith(".") and len(text.split()) > 4)


def _lines(lines: list[str], where: str, out: ListFile) -> None:
    """Én oppføring per linje. Punkttegn fjernes, og vanlige setninger tas ikke med."""
    lines = [ln for ln in lines if ln.strip()]
    if lines and sum(1 for ln in lines if _BULLET.match(ln)) >= len(lines) / 2:
        lines = [_BULLET.sub("", ln) for ln in lines]
    kept = [ln for ln in lines if not _prose(ln.strip())]
    if len(kept) < len(lines):
        out.notes.append(msg("{n} avsnitt så ut som vanlig tekst og er ikke tatt med.", n=len(lines) - len(kept)))
    header = ""
    if kept and _is_header(kept[0]):
        header, kept = kept[0].strip(" :"), kept[1:]
    out.columns.append(_column(where, header, kept))


def _docx(path: Path, out: ListFile) -> None:
    from docx import Document as Docx
    from docx.opc.exceptions import PackageNotFoundError

    try:
        check_office(path, ".docx")
        d = Docx(str(path))
        check_spans(d)
    except PackageNotFoundError as exc:
        raise ValueError from exc  # vises som «Filen kunne ikke leses.»
    lines = []
    for para in d.paragraphs:
        style = (para.style.name or "").lower() if para.style is not None else ""
        if not style.startswith(("heading", "overskrift", "title", "tittel")):
            lines += para.text.split("\n")
    _lines(lines, msg("Avsnitt og punktlister"), out)
    for t, table in enumerate(d.tables, start=1):
        rows = [[" ".join(cell.text.split()) for cell in row.cells] for row in table.rows[:MAX_ROWS]]
        _table(rows, msg("Tabell {n}", n=t), out)


def _txt(path: Path, out: ListFile) -> None:
    text, _enc = decode_text(path.read_bytes())
    _lines(text.splitlines(), msg("Linjer"), out)
