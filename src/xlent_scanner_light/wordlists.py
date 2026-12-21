"""Lasting av navne-, steds- og ordlister.

Listene bygges av ``tools/build_wordlists.py`` og ligger i ``data/``. Alt lastes
lokalt; modulen gjør aldri nettverkskall.
"""
from __future__ import annotations

import gzip
import tomllib
import unicodedata
from dataclasses import dataclass
from functools import cache, cached_property
from importlib import resources

_ASCII_MAP = str.maketrans({
    "æ": "ae", "ø": "o", "å": "a", "ä": "a", "ö": "o", "ü": "u", "é": "e", "è": "e",
    "ê": "e", "á": "a", "à": "a", "ó": "o", "ò": "o", "í": "i", "ñ": "n", "ç": "c", "ß": "ss",
})


def normalize(text: str) -> str:
    """NFC og casefold: nøkkelen alle oppslag bruker."""
    return unicodedata.normalize("NFC", text).casefold()


def fold_ascii(text: str) -> str:
    """Grov ASCII-variant for å matche e-postadresser (Mæland -> maeland, Øystein -> oystein)."""
    return normalize(text).translate(_ASCII_MAP)


@dataclass(frozen=True, slots=True)
class NameInfo:
    bucket: int  # 1 (sjelden) til 5 (svært vanlig), antall per million i kildelandet
    sources: frozenset[str]  # landkoder, f.eks. {"no", "se"}


@dataclass(frozen=True)
class Wordlists:
    first_names: dict[str, NameInfo]
    surnames: dict[str, NameInfo]
    places: frozenset[str]

    @cached_property
    def ascii_first(self) -> dict[str, str]:
        """ASCII-variant -> navn, bygges først ved behov (e-postmatching)."""
        return {fold_ascii(k): k for k in self.first_names}

    @cached_property
    def ascii_surnames(self) -> dict[str, str]:
        return {fold_ascii(k): k for k in self.surnames}

    def first(self, token: str) -> NameInfo | None:
        return self.first_names.get(normalize(token))

    def surname(self, token: str) -> NameInfo | None:
        return self.surnames.get(normalize(token))

    def is_place(self, text: str) -> bool:
        return normalize(text) in self.places


@cache
def load_wordlists() -> Wordlists:
    first: dict[str, NameInfo] = {}
    last: dict[str, NameInfo] = {}
    places: set[str] = set()
    infos: dict[tuple[str, str], NameInfo] = {}  # deler like objekter, raskere lasting
    path = resources.files("xlent_scanner_light") / "data" / "wordlists.tsv.gz"
    with path.open("rb") as raw, gzip.open(raw, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#"):
                continue
            kind, key, _display, bucket, sources = line.rstrip("\n").split("\t")
            if kind == "P":
                places.add(key)
                continue
            info = infos.get((bucket, sources))
            if info is None:
                info = infos[(bucket, sources)] = NameInfo(int(bucket), frozenset(sources.split(",")))
            (first if kind == "F" else last)[key] = info
    _merge_danish(first)
    return Wordlists(first_names=first, surnames=last, places=frozenset(places))


# Topplistene fra Danmarks Statistik er vanlige navn: minst frekvensklasse 4.
_DK_BUCKET = 4


def _merge_danish(first: dict[str, NameInfo]) -> None:
    """Legger til danske fornavn (data/names_dk.tsv) med kildekode «dk»."""
    path = resources.files("xlent_scanner_light") / "data" / "names_dk.tsv"
    for line in path.read_text(encoding="utf-8").splitlines():
        name = line.strip()
        if not name or name.startswith("#"):
            continue
        key = normalize(name)
        old = first.get(key)
        if old is None:
            first[key] = NameInfo(_DK_BUCKET, frozenset({"dk"}))
        else:
            first[key] = NameInfo(max(old.bucket, _DK_BUCKET), old.sources | {"dk"})


@cache
def load_lexicon() -> dict:
    """Håndkuraterte lister: tvetydige navn, firmaendelser, gateendelser, måneder m.m."""
    path = resources.files("xlent_scanner_light") / "data" / "lexicon.toml"
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return {
        section: {key: frozenset(normalize(v) for v in values) for key, values in body.items()}
        for section, body in data.items()
    }
