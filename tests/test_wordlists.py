"""Milepæl 1: ordlistene finnes, er små, lastes raskt og gir forventede oppslag."""
import time
import tomllib
from importlib import resources

import pytest

from xlent_scanner_light import wordlists as wl

DATA = resources.files("xlent_scanner_light") / "data"


def test_wordlist_file_is_small():
    assert (DATA / "wordlists.tsv.gz").stat().st_size < 3 * 1024 * 1024


def test_wordlists_load_fast_and_are_cached():
    wl.load_wordlists.cache_clear()
    t0 = time.perf_counter()
    lists = wl.load_wordlists()
    elapsed = time.perf_counter() - t0
    assert elapsed < 1.5, f"lasting tok {elapsed:.2f} s"
    assert wl.load_wordlists() is lists
    assert len(lists.first_names) > 20_000
    assert len(lists.surnames) > 50_000
    assert len(lists.places) > 1_000


@pytest.mark.parametrize("name", ["Ingrid", "øystein", "SOFIA", "Björn", "Mette", "Emily"])
def test_common_first_names(name):
    info = wl.load_wordlists().first(name)
    assert info is not None and info.bucket >= 3


@pytest.mark.parametrize("name", ["Haugen", "Lindqvist", "Nielsen", "Åkesson", "Mæland"])
def test_common_surnames(name):
    assert wl.load_wordlists().surname(name) is not None


@pytest.mark.parametrize("place", ["Kristiansand", "Uppsala", "Bergen", "Halden"])
def test_places(place):
    assert wl.load_wordlists().is_place(place)


def test_ascii_folding_for_email_matching():
    lists = wl.load_wordlists()
    assert wl.fold_ascii("Mæland") == "maeland"
    assert lists.ascii_first["oystein"] == "øystein"
    assert lists.ascii_surnames["akesson"] == "åkesson"


def test_lexicon_sections():
    lex = wl.load_lexicon()
    for lang in ("nb", "sv", "da", "en"):
        assert lex["ambiguous_names"][lang]
    assert "per" in lex["ambiguous_names"]["nb"]
    assert "as" in lex["organization"]["suffixes"]
    assert "gate" in lex["address"]["street_suffixes"]
    assert "mars" in lex["time_words"]["months"]


def test_ported_v1_filters_parse_and_name_no_organizations():
    data = tomllib.loads((DATA / "name_filters_v1.toml").read_text(encoding="utf-8"))
    assert "org_names" not in data["person_names"]


def test_sources_document_credits_ssb_and_scb():
    text = (DATA / "SOURCES.md").read_text(encoding="utf-8")
    assert "CC BY 4.0" in text and "Statistisk sentralbyrå" in text
    assert "SCB" in text and "CC0" in text


def test_us_first_names_from_ssa():
    info = wl.load_wordlists().first("Emily")
    assert "us" in info.sources
    assert wl.load_wordlists().first("Oluwaseun") is not None
