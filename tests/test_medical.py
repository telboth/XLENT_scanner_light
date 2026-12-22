"""Helseopplysninger. Bare oppdiktede personer og opplysninger."""
from __future__ import annotations

import pytest

from xlent_scanner_light import risk
from xlent_scanner_light.extract import Block, Document
from xlent_scanner_light.redact import targets_from_findings
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings


def _doc(*lines: str, header: str | None = None) -> Document:
    return Document("x.txt", "txt",
                    [Block(t, "paragraph", f"linje {i + 1}", column_header=header) for i, t in enumerate(lines)])


def _med(*lines: str, settings: Settings | None = None, header: str | None = None):
    return [(f.text, f.level) for f in find_all(_doc(*lines, header=header), settings) if f.category == "medical"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Diagnose: Moderat depresjon", "Moderat depresjon"),
        ("Legemiddel: Sertralin 50 mg.", "Sertralin 50 mg"),
        ("Pasient-ID: 123456", "123456"),
        ("Patient ID: AB-1234. Next line", "AB-1234"),
        ("Läkemedel: Ipren", "Ipren"),
        ("ICD-10: F32.1", "F32.1"),
        ("Kari Hansen er sykmeldt fra mars og kommer tilbake i juni.", "sykmeldt"),
        ("Mette Sørensen er sygemeldt.", "sygemeldt"),
        ("Sarah Thompson is on maternity leave until May.", "maternity leave"),
    ],
)
def test_sikre_helseopplysninger(text, expected):
    assert (expected, "sure") in _med(text)


def test_flere_ord_i_samme_avsnitt():
    assert _med("Erik Johansson är sjukskriven på grund av utbrändhet.") == [
        ("sjukskriven", "sure"), ("utbrändhet", "sure")]


def test_personord_uten_navn_er_mulig():
    assert _med("Den ansatte har vært langtidssykmeldt.") == [("langtidssykmeldt", "possible")]


def test_tabellkolonne():
    assert _med("Astma", header="Diagnose") == [("Astma", "sure")]


@pytest.mark.parametrize(
    "text",
    [
        # Helse som fagtema, også med navn i samme avsnitt.
        "Vi bygget modeller for kreft diagnostikk sammen med Ola Hansen.",
        "Hannah Okafor led the cancer detection project.",
        "Ola Hansen jobber med astma forskning.",
        "Kari Hansen bygget en modell for diabetes screening.",
        # Ord som også betyr noe annet i arbeidsdokumenter.
        "Prosjektet laget en ny diagnose av ytelsesproblemer.",
        "Vi diskuterte diagnosen av feilen i systemet.",
        "Feilsøking: diagnose: minnelekkasje i tjenesten",
        "Kunden har en ny strategi for medisin og helse.",
        "Ytelsen var deprimerende lav.",
        "Kari Hansen er psykolog og leder workshopen.",
        "Ola Hansen valgte å abort jobben etter feilen.",
        # Helseord uten person.
        "Sykefraværet i bransjen økte i 2025.",
        "Diabetes er en vanlig sykdom.",
    ],
)
def test_ikke_helseopplysninger(text):
    assert _med(text) == []


def test_svart_og_sladdes():
    hits = [f for f in find_all(_doc("Diagnose: Moderat depresjon")) if f.category == "medical"]
    assert risk.SEVERITY["medical"] == "svart"
    assert risk.overall(f.severity for f in hits) == "svart"
    assert [t.category for t in targets_from_findings(hits, include_possible=False)] == ["medical"]


def test_kan_slaas_av():
    assert _med("Diagnose: Moderat depresjon", settings=Settings(disabled=["medical"])) == []


@pytest.mark.parametrize(
    "text",
    [
        "Den ansatte er sykmeldt med diagnosen diabetes type 2.",
        "Hun er sykmeldt med diagnosen diabetes type 2.",
        "Han fikk diagnosen epilepsi i fjor.",
    ],
)
def test_ukjent_person_gir_mulig_funn(text):
    found = _med(text)
    assert found and all(level == "possible" for _, level in found)


def test_navngitt_person_gir_sikkert_funn():
    found = _med("Kari Nordmann er sykmeldt med diagnosen diabetes type 2.")
    assert found and all(level == "sure" for _, level in found)


# Fra brukertest 22.12: engelsk dokument der forfatteren skriver om egen helse i første person.
@pytest.mark.parametrize(
    "text, expected",
    [
        ("I was prescribed antibiotics last winter.", {"prescribed", "antibiotics"}),
        ("I never had a serious illness, but my medication gave me strange dreams.", {"serious illness", "medication"}),
        ("When I have a headache I take ibuprofen.", {"ibuprofen"}),
        ("Jeg har astma og bruker medisiner hver dag.", {"astma", "medisiner"}),
    ],
)
def test_forste_person(text, expected):
    found = _med(text)
    assert {t for t, _ in found} == expected
    assert all(level == "possible" for _, level in found)


@pytest.mark.parametrize(
    "text",
    [
        "Vi jobber i Oslo med diabetes forskning.",  # norsk «i» er ikke «I»
        "Møtet i dag handlet om sykdom i bransjen.",
        "We built the patient flow dashboard and a medication tracking service.",
        "I built a medication\ntracking app for pharmacies.",
    ],
)
def test_forste_person_ikke_tema(text):
    assert _med(*text.split("\n")) == []
