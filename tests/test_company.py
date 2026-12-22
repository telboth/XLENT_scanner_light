"""Virksomheter: firmanavn med selskapsform og dansk CVR."""
import pytest

from xlent_scanner_light.business import detect_business
from xlent_scanner_light.extract import extract_text
from xlent_scanner_light.patterns import detect_patterns, valid_cvr
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings


def companies(text):
    return [h.text for h in detect_business(extract_text(text), groups={"company"})]


@pytest.mark.parametrize("text,expected", [
    ("Avtalen er inngått mellom Nordlys Energi AS og Fjellkraft ASA.", ["Nordlys Energi AS", "Fjellkraft ASA"]),
    ("Hos Acme Consulting AB i Malmö.", ["Acme Consulting AB"]),
    ("Kontakt Bygg & Anlegg ApS for tilbud.", ["Bygg & Anlegg ApS"]),
    ("Vi bruker Microsoft Corporation og Google LLC.", ["Microsoft Corporation", "Google LLC"]),
    ("Sparebank 1 Nordvest ASA", ["Sparebank 1 Nordvest ASA"]),
    ("Leverandør: Nordisk Data AS (org.nr. 912 345 688)", ["Nordisk Data AS"]),
    ("Betal til konto 9998.27.12358. Leverandøren Hansen AS har sendt kreditnota.", ["Hansen AS"]),
    ("Fjällvind Konsult AB (publ) äger projektet.", ["Fjällvind Konsult AB (publ)"]),
    ("Harbour Analytics Ltd. is the processor.", ["Harbour Analytics Ltd."]),
])
def test_company_names(text, expected):
    assert companies(text) == expected


@pytest.mark.parametrize("text", [
    "Dette fungerer as expected.",
    "Jeg tok med KS i referatet.",  # selskapsform uten navn foran
    "Vi bruker Python og Delta Lake.",
    "Det skjedde da vi kom.",
])
def test_not_companies(text):
    assert companies(text) == []


def test_cvr():
    assert valid_cvr("10000009") and not valid_cvr("10000008")
    found = {(p.category, p.text, p.level) for p in detect_patterns(extract_text(
        "Bygg ApS, CVR-nr. 10 00 00 09. Moms: DK10000009. CVR: 12345678. Ring 12 34 56 78."))}
    assert ("cvr_dk", "10 00 00 09", "sure") in found and ("cvr_dk", "10000009", "sure") in found
    assert ("cvr_dk", "12345678", "possible") in found
    assert not any(t == "12 34 56 78" and c == "cvr_dk" for c, t, _ in found)  # telefon uten ledetekst


def test_company_is_green_and_not_redacted_by_default(tmp_path):
    from xlent_scanner_light.redact import redact

    doc = extract_text("Leverandør: Nordisk Data AS")
    f = next(f for f in find_all(doc) if f.category == "company")
    assert f.severity == "grønn" and f.label == "Virksomhet"
    src = tmp_path / "a.txt"
    src.write_text("Leverandør: Nordisk Data AS. Kontaktperson: Kari Nordmann, tlf. 912 34 567.", encoding="utf-8")
    redact(src, tmp_path / "b.txt", settings=Settings())
    assert "Nordisk Data AS" in (tmp_path / "b.txt").read_text(encoding="utf-8")
    redact(src, tmp_path / "c.txt", settings=Settings(redact_companies=True))
    out = (tmp_path / "c.txt").read_text(encoding="utf-8")
    assert "Nordisk Data AS" not in out and "[VIRKSOMHET]" in out


def test_company_group_can_be_disabled():
    s = Settings(disabled=["company"])
    assert not [f for f in find_all(extract_text("Leverandør: Nordisk Data AS"), s) if f.category == "company"]
    assert Settings.from_dict({"redact_companies": True}).redact_companies
