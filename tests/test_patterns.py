"""Mønsterdetektorer: validering, overlapp og vanlige feller."""
import sys
from pathlib import Path

import pytest

from xlent_scanner_light.extract import extract_text
from xlent_scanner_light.patterns import (
    detect_patterns,
    valid_fnr,
    valid_iban,
    valid_konto,
    valid_orgnr_no,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from measure_patterns import measure  # noqa: E402


def found(text: str) -> list[tuple[str, str, str]]:
    return [(f.category, f.text, f.level) for f in detect_patterns(extract_text(text))]


def test_testset_all_required_found_without_false_positives():
    total = measure()
    assert total["required_found"] == total["required"], total
    assert total["false_positives"] == 0, total


def test_checksums():
    assert valid_fnr("14038540069")
    assert not valid_fnr("15058840031")
    assert valid_konto("99980543214")
    assert valid_orgnr_no("912345688")
    assert valid_iban("NO1599980543214")
    assert not valid_iban("NO1599980543215")


def test_bad_fnr_is_only_possible():
    assert found("Nummeret 15058840031 var feiltastet.") == [
        ("fodselsnummer_no", "15058840031", "possible")
    ]


def test_card_wins_over_phone_and_account():
    assert found("Kort: 4111 1111 1111 1111") == [("credit_card", "4111 1111 1111 1111", "sure")]


def test_password_in_many_languages():
    for t in ("passord: Hemmelig2026", "lösenord=Hemligt2026", "adgangskode: Kodeord99", "password: hunter2xx"):
        assert [c for c, _, _ in found(t)] == ["secret"], t


def test_unicode_email():
    assert found("Skriv til lærke.bach@firma.example.") == [("email", "lærke.bach@firma.example", "sure")]


@pytest.mark.parametrize(
    "text",
    [
        "Budsjettet er 1 450 000 kroner og 45 000 000 totalt.",
        "Møtet er 12.03.2026 kl. 14.00. Periode 2021–2023 og 2019-2021.",
        "ISBN 978-82-02-12345-6.",
        "Faktura nr 41234567. Ordrenummer: 91234567.",
        "Versjon 1.9.20, build 20251230. IP 192.168.10.24. Postnummer 0159 Oslo.",
        "Tabell: 10 20 30 40 50 60. Kapittel 4.2.1.",
        "GUID 3f2504e0-4f89-11d3-9a0c-0305e82c3301 og commit 395d1d3a8b7c6e5f4a3b2c1d0e9f8a7b6c5d4e3f.",
        "Fil: Prosjektplan_Versjon2_Endelig.docx",
        "Prisen er 12 345 678,90 kr. Kontoen har saldo 99 999,00.",
        "Tidsserie: 20240101, 20240102, 20240103.",
        "Passordet må ha minst 12 tegn.",
    ],
)
def test_traps_give_no_findings(text):
    assert found(text) == []


def test_numbers_followed_by_punctuation():
    text = "Lønn til konto 9998.27.12358, fnr. 14038540069. Org.nr. 912345688;"
    cats = [c for c, _, _ in found(text)]
    assert cats == ["bank_account_no", "fodselsnummer_no", "org_nr_no"]
