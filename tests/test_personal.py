"""Fødselsdato og etnisitet. Bare oppdiktede personer."""
from __future__ import annotations

import pytest

from xlent_scanner_light import risk
from xlent_scanner_light.extract import Block, Document
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings


def _find(text: str, category: str, header: str | None = None, settings: Settings | None = None):
    doc = Document("x.txt", "txt", [Block(text, "paragraph", "linje 1", column_header=header)])
    return [(f.text, f.level) for f in find_all(doc, settings) if f.category == category]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Ola Nordli, f. 12.07.1979, Trondheim", "12.07.1979"),
        ("Fødselsdato: 03.09.1984", "03.09.1984"),
        ("Hon är född 1992-04-18.", "1992-04-18"),
        ("Han er født den 5. august 1981 i Aalborg.", "5. august 1981"),
        ("Date of birth: 02/11/1988", "02/11/1988"),
        ("DOB: 1990-02-03", "1990-02-03"),
        ("He was born on May 21, 1972.", "May 21, 1972"),
    ],
)
def test_fodselsdato(text, expected):
    assert _find(text, "birth_date") == [(expected, "sure")]


def test_fodselsdato_kolonne():
    assert _find("03.09.1984", "birth_date", header="Fødselsdato") == [("03.09.1984", "sure")]
    assert _find("01.02.2020", "birth_date", header="Startdato") == []


@pytest.mark.parametrize(
    "text",
    [
        "Prosjektet startet 14.03.2024.",
        "Release date: 02/11/2025.",
        "The office opened on 21 May 2019.",
        "Tjenesten ble født ut av et behov 12.05.2020.",
        "Se f.eks. 12.07.2021 i loggen.",
        "Our subsidiary was founded on 3 February 2001.",
    ],
)
def test_ikke_fodselsdato(text):
    assert _find(text, "birth_date") == []


@pytest.mark.parametrize(
    "text, expected, level",
    [
        ("Ethnic origin: Kurdish", "Kurdish", "sure"),
        ("Etnisitet: samisk", "samisk", "sure"),
        ("Hun er av somalisk opprinnelse.", "somalisk opprinnelse", "possible"),
        ("I am an ethnic Norwegian.", "ethnic Norwegian", "possible"),
        ("Samuel Okafor is of Nigerian descent.", "Nigerian descent", "possible"),
        ("Hon har romsk bakgrund.", "romsk bakgrund", "possible"),
        ("Han er af tyrkisk herkomst.", "tyrkisk herkomst", "possible"),
    ],
)
def test_etnisitet(text, expected, level):
    assert _find(text, "ethnicity") == [(expected, level)]


@pytest.mark.parametrize(
    "text",
    [
        "Kunden er et norsk selskap.",
        "Andelen med innvandrerbakgrunn i Norge er 20 prosent.",
        "We serve Norwegian and Swedish clients.",
        "Our ethnic diversity statistics improved.",
        "French and German translations are available.",
        "Hun har teknisk bakgrunn fra NTNU.",
        "I have a Python background and an SAP background.",
        "Jag har ekonomisk bakgrund.",
        "Selskapet er av norsk opprinnelse.",
        "Our Nigerian subsidiary grew fast.",
    ],
)
def test_ikke_etnisitet(text):
    assert _find(text, "ethnicity") == []


def test_niva_og_av():
    assert risk.SEVERITY["ethnicity"] == "svart"
    assert risk.SEVERITY["birth_date"] == "gul"
    off = Settings(disabled=["birth_date", "ethnicity"])
    assert _find("Fødselsdato: 03.09.1984", "birth_date", settings=off) == []
    assert _find("Ethnic origin: Kurdish", "ethnicity", settings=off) == []
