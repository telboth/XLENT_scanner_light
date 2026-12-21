"""Forretningssensitive funn: markører, beløp, lønn, nettadresser, kunder og egne mønstre."""
import pytest

from xlent_scanner_light.business import detect_business
from xlent_scanner_light.extract import (
    HEADING,
    PAGE_HEADER,
    Block,
    Document,
    extract_text,
)
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import CustomPattern, Settings


def hits(text, settings=None):
    return [(h.category, h.text, h.level) for h in detect_business(extract_text(text), settings)]


def cats(text, settings=None):
    return {(c, t) for c, t, _ in hits(text, settings)}


@pytest.mark.parametrize("text,cat,value", [
    ("Timepris: 1 450", "rate", "1 450"),
    ("Timeprisen er 1 450 kroner per time.", "rate", "1 450"),
    ("Vi fakturerer NOK 1 850/t for seniorer.", "rate", "1 850"),
    ("Dagspris 12 000 kr", "rate", "12 000"),
    ("Konsulten koster 9500 kr per dag.", "rate", "9500"),
    ("Our hourly rate is EUR 145.", "rate", "145"),
    ("Timpris: 1 200 kr", "rate", "1 200"),
    ("Budsjett: 4,5 mill. kroner", "amount", "4,5 mill"),
    ("Prosjektsum: 2 400 000 kr", "amount", "2 400 000"),
    ("Budsjett 2025 kr for kaffe", "amount", "2025"),
    ("Total cost: 3 MNOK", "amount", "3 MNOK"),
    ("Kontraktsverdi på NOK 3 200 000", "amount", "3 200 000"),
    ("The contract value is USD 250,000.", "amount", "250,000"),
    ("Enhetspris: 349,50", "unit_price", "349,50"),
    ("Rabatt: 15 %", "margin", "15 %"),
    ("Marginen er 22%", "margin", "22%"),
    ("Årslønn: 845 000", "salary", "845 000"),
    ("Hennes lønn er 52 000 kr per måned.", "salary", "52 000"),
    ("Månadslön 41 500 kr", "salary", "41 500"),
    ("Salary: GBP 65,000", "salary", "65,000"),
])
def test_financial_positive(text, cat, value):
    assert (cat, value) in cats(text), hits(text)


@pytest.mark.parametrize("text", [
    "Prosjektet startet i 2024 og har 12 deltakere.",
    "Møtet varer 2 timer, fra 09.00 til 11.00.",
    "Vi ser 80 km/h som fartsgrense på strekningen.",
    "Se side 145 i rapporten.",
    "Budsjettet behandles i neste møte.",
    "Rabatten gjelder ut året.",
    "Lønnsoppgjøret er ferdig.",
    "Versjon 2.4.1 ble levert 24/7 uten nedetid.",
    "Margin of error was discussed.",
    "Svartid under 200 ms per forespørsel.",
    "Budsjett 2025 legges fram i mars.",
    "Lønn 2024: se vedlegg.",
])
def test_financial_negative(text):
    assert not {c for c in cats(text) if c[0] in {"rate", "amount", "unit_price", "margin", "salary"}}, hits(text)


def test_confidential_levels():
    doc = Document("x", "docx", [
        Block("KONFIDENSIELT", HEADING, "Overskrift 1"),
        Block("Strengt fortrolig", PAGE_HEADER, "Topptekst"),
        Block("Gradering: Intern", "paragraph", "Avsnitt 2"),
        Block("Avtalen er konfidensiell og omtales som confidential i vedlegget.", "paragraph", "Avsnitt 3"),
    ])
    got = {(h.text, h.level) for h in detect_business(doc)}
    assert ("KONFIDENSIELT", "sure") in got and ("Strengt fortrolig", "sure") in got
    assert ("Gradering: Intern", "sure") in got
    assert ("confidential", "possible") in got


def test_confidential_not_for_ordinary_words():
    assert not hits("Vi hadde et internt møte om intern kommunikasjon.")
    assert not hits("Hemmeligheten bak suksessen er gode rutiner.")


def test_urls_and_ip():
    got = {(c, t, lv) for c, t, lv in hits(
        "Se https://intranet.example.local/hr/lonn. Ekstern: www.example.org. "
        "Delt lenke: https://files.example.com/a?sig=abc123. Server 10.0.4.17 og 8.8.8.8, versjon 1.2.3.4."
    )}
    assert ("url", "https://intranet.example.local/hr/lonn", "sure") in got
    assert ("url", "www.example.org", "possible") in got
    assert ("url", "https://files.example.com/a?sig=abc123", "sure") in got
    assert ("ip_address", "10.0.4.17", "sure") in got and ("ip_address", "8.8.8.8", "possible") in got
    assert not any(t == "1.2.3.4" for _, t, _ in got)


def test_doi_and_email_are_not_urls():
    assert not hits("Kilde: https://doi.org/10.1000/xyz123 og ola@example.org")


def test_clients_and_custom_patterns():
    s = Settings(clients=["Nordlys Energi", "Fjellbyen kommune"],
                 patterns=[{"name": "Prosjektkode", "regex": r"PRJ-\d{4}", "severity": "rød"}])
    got = cats("Møte med nordlys  energi om PRJ-2041 og prj-9. Fjellbyen kommunes plan.", s)
    assert ("client", "nordlys  energi") in got and ("custom:Prosjektkode", "PRJ-2041") in got
    assert not any(t.startswith("Fjellbyen kommunes") for _, t in got)  # hele ord


def test_custom_pattern_validation():
    with pytest.raises(ValueError, match="ugyldig"):
        CustomPattern("x", "(")
    with pytest.raises(ValueError, match="tom tekst"):
        CustomPattern("x", r"\d*")
    with pytest.raises(ValueError, match="alvorlighet"):
        CustomPattern("x", "abc", severity="grønn")
    with pytest.raises(ValueError, match="samme navn"):
        Settings(patterns=[{"name": "A", "regex": "a"}, {"name": "a", "regex": "b"}])


def test_find_all_integration_and_severity():
    s = Settings(patterns=[{"name": "Saksnr", "regex": r"SAK-\d+", "severity": "svart"}], clients=["Nordlys Energi"])
    doc = extract_text("Konfidensielt\nTimepris: 1 450 for Nordlys Energi i SAK-77. Konto 1503.12.34567 og ola@example.org")
    found = {f.category: f for f in find_all(doc, s)}
    assert found["custom:Saksnr"].label == "Egendefinert: Saksnr" and found["custom:Saksnr"].severity == "svart"
    assert found["confidential"].severity == "rød" and found["rate"].severity == "gul"
    assert found["client"].text == "Nordlys Energi"
    assert "url" not in found  # e-post er ikke nettadresse


def test_groups_can_be_disabled():
    s = Settings(disabled=["financial", "url", "confidential", "ukjent"])
    assert s.disabled == ["financial", "url", "confidential"]
    doc = extract_text("Konfidensielt\nTimepris: 1 450, se www.example.org")
    assert not [f for f in find_all(doc, s) if f.category in {"rate", "url", "confidential"}]


def test_markers_are_not_redacted(tmp_path):
    from xlent_scanner_light.redact import redact

    src = tmp_path / "a.txt"
    src.write_text("Konfidensielt\nTimepris: 1 450 kroner per time.", encoding="utf-8")
    rep = redact(src, tmp_path / "b.txt")
    out = (tmp_path / "b.txt").read_text(encoding="utf-8")
    assert rep.ok and "Konfidensielt" in out and "1 450" not in out and "[BELØP]" in out
