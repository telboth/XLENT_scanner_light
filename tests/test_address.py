"""Postadresser: gate med husnummer, postnummer og sted, postboks. Bare oppdiktede adresser."""
from __future__ import annotations

import pytest

from xlent_scanner_light import risk
from xlent_scanner_light.extract import Block, Document
from xlent_scanner_light.redact import targets_from_findings
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings


def _doc(*lines: str) -> Document:
    return Document("x.txt", "txt", [Block(t, "paragraph", f"linje {i + 1}") for i, t in enumerate(lines)])


def _addr(*lines: str, settings: Settings | None = None):
    return [(f.text, f.level) for f in find_all(_doc(*lines), settings) if f.category == "address"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Kari Nordmann bor i Storgata 12B, 0155 Oslo.", "Storgata 12B, 0155 Oslo"),
        ("Sted: Karl Johans gate 22, 0159 Oslo.", "Karl Johans gate 22, 0159 Oslo"),
        ("Leveringsadresse: Drottninggatan 33, 111 51 Stockholm", "Drottninggatan 33, 111 51 Stockholm"),
        ("Mette Sørensen, Vesterbrogade 14, 2. tv, 1620 København V", "Vesterbrogade 14, 2. tv, 1620 København V"),
        ("Send fakturaen til Postboks 123 Sentrum, 0102 Oslo", "Postboks 123 Sentrum, 0102 Oslo"),
        ("Svar til Box 45, 101 20 Stockholm", "Box 45, 101 20 Stockholm"),
        ("John Smith lives at 12 Mill Lane, Leeds LS1 4AB.", "12 Mill Lane, Leeds LS1 4AB"),
    ],
)
def test_sikre_adresser(text, expected):
    assert _addr(text) == [(expected, "sure")]


def test_gate_og_husnummer_alene_er_mulig():
    assert _addr("Pakken hentes på Strandveien 50") == [("Strandveien 50", "possible")]


def test_postnummer_paa_neste_linje():
    assert _addr("Ola Nordmann", "Strandveien 50", "1366 Lysaker") == [
        ("Strandveien 50", "sure"), ("1366 Lysaker", "sure")]


def test_firmaadresse_er_bare_mulig():
    hits = find_all(_doc("Fjordlys Konsult AS, Industriveien 8, 4033 Stavanger"))
    addr = [f for f in hits if f.category == "address"]
    assert [(f.text, f.level) for f in addr] == [("Industriveien 8, 4033 Stavanger", "possible")]
    assert "firmaadresse" in addr[0].reason


@pytest.mark.parametrize(
    "text",
    [
        "Vi møttes i Storgata.",
        "Kapittel 3 i Gate 4 er viktig",
        "Vi bruker Kafka Streams 3 og API Gateway 2.",
        "1234 Oslo",
        "Rapporten har 2023 sider i Oslo.",
        "Versjon 2 av Data Platform 2025",
        "Sjekk Allé 3 i dokumentet",
        "Vi tar toget fra Oslo S kl 0810 Bergen",
    ],
)
def test_ikke_adresser(text):
    assert _addr(text) == []


def test_adresse_gul_og_sladdes():
    hits = find_all(_doc("Kari Nordmann, Storgata 12B, 0155 Oslo"))
    addr = [f for f in hits if f.category == "address"]
    assert risk.SEVERITY["address"] == "gul"
    assert any(t.category == "address" for t in targets_from_findings(addr, include_possible=False))


def test_kan_slaas_av():
    assert _addr("Kari Nordmann, Storgata 12B, 0155 Oslo", settings=Settings(disabled=["address"])) == []
