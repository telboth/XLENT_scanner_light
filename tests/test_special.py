"""Særlige personopplysninger: religion, politikk, fagforening, seksuell orientering.
Bare oppdiktede personer."""
from __future__ import annotations

import pytest

from xlent_scanner_light import risk
from xlent_scanner_light.extract import Block, Document
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings

CATS = ("religion", "political_opinion", "trade_union", "sexual_orientation", "ethnicity")


def _find(text: str, header: str | None = None, settings: Settings | None = None):
    doc = Document("x.txt", "txt", [Block(text, "paragraph", "linje 1", column_header=header)])
    return [(f.category, f.text, f.level) for f in find_all(doc, settings) if f.category in CATS]


@pytest.mark.parametrize(
    "text, category, value, level",
    [
        ("Religion: Hindu", "religion", "Hindu", "sure"),
        ("Fackförbund: Unionen", "trade_union", "Unionen", "sure"),
        ("Sexual orientation: Bisexual", "sexual_orientation", "Bisexual", "sure"),
        ("Partitilhørighet: Rødt", "political_opinion", "Rødt", "sure"),
        ("Kari Hansen er muslim og ønsker fri.", "religion", "muslim", "possible"),
        ("Hun konverterte til katolisismen i fjor.", "religion", "katolisismen", "possible"),
        ("He is a practising Jew.", "religion", "Jew", "possible"),
        ("Han stemte på Senterpartiet.", "political_opinion", "Senterpartiet", "possible"),
        ("She is a member of the Green Party.", "political_opinion", "the Green Party", "possible"),
        ("Hun er medlem av Fagforbundet.", "trade_union", "Fagforbundet", "possible"),
        ("Jeg er fagorganisert.", "trade_union", "fagorganisert", "possible"),
        ("Hon är lesbisk.", "sexual_orientation", "lesbisk", "possible"),
        ("He came out as gay in 2015.", "sexual_orientation", "gay", "possible"),
    ],
)
def test_finds(text, category, value, level):
    assert _find(text) == [(category, value, level)]


@pytest.mark.parametrize(
    "text",
    [
        "Kristen Berg overtar teamet fra mars.",
        "She is Christian Hansen's manager.",
        "Vi tror leveransen er klar før julebordet.",
        "Kontoret ligger ved kirken i sentrum. Kunden er en katolsk skole.",
        "Han jobber for en kristen organisasjon.",
        "Vi er en kristen organisasjon.",
        "Arbeiderpartiet og Høyre er uenige om skatten.",
        "Til høyre for inngangen står en kirke.",
        "Fagforeningen har bedt om et møte.",
        "Fagforbundet varsler streik fra mandag.",
        "Oslo Pride samlet 40 000 mennesker.",
        "Hun er en skeiv kunstner fra Bergen.",
        "Our LGBT network meets monthly.",
        "Han er medlem av styret og stemte for forslaget.",
        "We believe the deadline is realistic.",
        "Parti: 1200 kg laks",
    ],
)
def test_clean(text):
    assert _find(text) == []


def test_column_header():
    assert _find("Katolsk", header="Trossamfunn") == [("religion", "Katolsk", "sure")]
    assert _find("Nei", header="Fagforening") == []


def test_severity_and_one_switch():
    for cat in CATS:
        assert risk.SEVERITY[cat] == "svart"
    off = Settings(disabled=["special"])
    assert _find("Religion: Hindu", settings=off) == []
    assert _find("Ethnic origin: Kurdish", settings=off) == []


def test_old_ethnicity_choice_is_kept():
    """Innstillinger fra før 0.5 der etnisitet var slått av, slår av hele gruppen."""
    s = Settings(disabled=["ethnicity"])
    assert s.disabled == ["special"]
    assert "religion" not in s.enabled_groups() and "ethnicity" not in s.enabled_groups()
