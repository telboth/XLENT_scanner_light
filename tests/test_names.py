"""Milepæl 3: navnegjenkjenning med poengmodell."""
import json
import sys
from pathlib import Path

import pytest

from xlent_scanner_light.extract import (
    EMAIL_HEADER,
    Block,
    Document,
    extract,
    extract_text,
)
from xlent_scanner_light.names import detect_names

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from measure_names import measure  # noqa: E402


def names(text: str) -> list[str]:
    return [f.text for f in detect_names(extract_text(text))]


def test_tune_set_meets_target():
    total = measure(split="tune")
    # Mål: minst 90 % av påkrevde navn og ingen falske treff på negativlisten.
    assert total["required_found"] >= 0.9 * total["required"], total
    assert total["false_positives"] == 0, total


def test_holdout_regression_guard():
    # Holdout brukes ikke til justering. Grensen er en vakt mot store tilbakefall,
    # satt under målingen før justering (16 av 17, 0 falske), ikke et mål å optimere mot.
    # Dokument 31-32 (fornavn alene med slektsord) kom til 22.12: 17 av 21 før, 21 av 21 etter.
    # Dokument 42-44 (genitiv) kom senere samme dag: 23 av 33 før, 33 av 33 etter.
    total = measure(split="holdout")
    assert total["required"] == 33, total
    assert total["required_found"] >= 30, total
    assert total["false_positives"] <= 1, total


@pytest.mark.parametrize(
    "text",
    [
        "Vi fakturerer 1 450 kroner per time.",
        "Tema: Liv og helse på arbeidsplassen.",
        "Leverandøren Hansen AS har sendt kreditnota.",
        "Møtet holdes i Karl Johans gate 22.",
        "Vi ska bo i Uppsala under projektet.",
        "Møtet ble avsluttet i Microsoft Teams.",
        "Leveransen kommer i mars.",
        "The supplier Johnson Controls was referenced.",
    ],
)
def test_traps_are_not_names(text):
    assert names(text) == []


def test_capital_letter_alone_is_not_enough():
    assert names("Status. Budsjett. Prosjektplan. Risiko.") == []


def test_ambiguous_first_name_needs_context():
    assert names("Per orienterte om status.") == ["Per"]
    assert names("Per") == []


def test_full_name_and_context():
    found = detect_names(extract_text("Kontaktperson: Ingrid Solberg Haugen"))
    assert [f.text for f in found] == ["Ingrid Solberg Haugen"]
    assert found[0].level == "sure"
    assert "fornavn + etternavn" in found[0].explain()


def test_greeting_is_stripped():
    assert names("Hei Emily Carter, takk for sist.") == ["Emily Carter"]


def test_first_name_alone_counts_after_full_name():
    text = "Referent: Øystein Dahl\nØystein sender referatet."
    assert names(text) == ["Øystein Dahl", "Øystein"]


def test_signature_after_closing():
    assert "Øystein" in names("Takk for møtet.\nHilsen\nØystein\nØystein Dahl")


def test_email_display_name():
    doc = Document(path="x", format="eml", blocks=[
        Block("From: Mette Kjærgaard <mette.kjaergaard@example.org>", EMAIL_HEADER, "E-posthode From", header_field="From"),
    ])
    found = detect_names(doc)
    assert [f.text for f in found] == ["Mette Kjærgaard"]
    assert "visningsnavn i e-posthode" in found[0].explain()


def test_name_column_in_csv(tmp_path):
    path = tmp_path / "liste.csv"
    path.write_text("Fornavn;Poststed\nSiri;Stavanger\nBjørn;Halden\n", encoding="utf-8")
    assert sorted(f.text for f in detect_names(extract(path))) == ["Bjørn", "Siri"]


def test_two_names_on_one_line_are_split():
    assert names("Signert: Sofia Lindqvist Rasmus Holm Nielsen") == ["Sofia Lindqvist", "Rasmus Holm Nielsen"]


# ---------------------------------------------------------------- genitiv
@pytest.mark.parametrize("stem", ["39", "40", "41", "42", "43", "44"])
def test_genitive_documents_have_no_other_names(stem):
    """Fasit er fullstendig for disse dokumentene: hvert funn skal stå der, uten genitivs-s."""
    fasit = json.loads(next((ROOT / "testdata" / "fasit").glob(f"{stem}_*.json")).read_text(encoding="utf-8"))
    found = {f.text for f in detect_names(extract(ROOT / "testdata" / fasit["document"]))}
    assert found <= {i["text"] for i in fasit["findings"]}


@pytest.mark.parametrize(("text", "expected"), [
    ("Møtet med Ola Nordmanns team", ["Ola Nordmann"]),
    ("Kari Hansens Tesla", ["Kari Hansen"]),
    ("Emily Carter's plan", ["Emily Carter"]),
    ("Jonas Moss' plan", ["Jonas Moss"]),
    ("Lars Fossnes leder arbeidet", ["Lars Fossnes"]),
    ("Michael Evans leder arbeidet", ["Michael Evans"]),
    ("Kari Hansen kom. Karis bil. Hansens bil.", ["Kari Hansen", "Kari", "Hansen"]),
])
def test_genitive_is_not_part_of_the_name(text, expected):
    assert names(text) == expected


def test_genitive_span_excludes_the_s():
    text = "Vi venter på Ola Nordmanns svar"
    f = detect_names(extract_text(text))[0]
    assert text[f.start : f.end] == f.text == "Ola Nordmann"


@pytest.mark.parametrize("text", [
    "Møt opp i Henrik Ibsens gate.", "Vi møtes på Carl Berners plass.", "Mark Tasks as done.",
    "Summer Camps are open.", "Let's go. It's Monday's plan.", "Norges og Microsofts krav.",
])
def test_plurals_and_streets_are_not_names(text):
    assert names(text) == []
