"""Ferdige eksempler, prøving av mønstre, og mønstre som er for tunge."""
import time

import pytest

from xlent_scanner_light import business
from xlent_scanner_light.extract import extract_text
from xlent_scanner_light.pattern_examples import EXAMPLES, examples_json, try_patterns
from xlent_scanner_light.patterns import detect_patterns
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings, parse_patterns_text

SLOW = r"(a|aa)+x"


@pytest.mark.parametrize("ex", examples_json(), ids=lambda e: e["name"])
def test_example_survives_text_format_and_matches_samples(ex):
    parsed = parse_patterns_text(ex["line"])[0]
    assert parsed["regex"] == ex["regex"] and parsed["severity"] == ex["severity"]
    s = Settings(patterns=[parsed])
    for sample in ex["samples"]:
        assert [m.group(0) for m in s.patterns[0].compiled.finditer(f"Se {sample}, takk.")] == [sample]
        found = [f for f in find_all(extract_text(f"Se {sample}, takk."), s) if f.category.startswith("custom:")]
        assert [f.text for f in found] == [sample]


@pytest.mark.parametrize("ex", EXAMPLES, ids=lambda e: e["name"])
def test_example_is_not_already_covered(ex):
    for sample in ex["samples"]:
        assert not [f for f in detect_patterns(extract_text(sample)) if f.level == "sure"]


@pytest.mark.parametrize("text", ["912 34 567", "+47 22 12 34 56", "1234.56.78903", "2024-2025", "12 345 678 901 kr", "01.02.2026",
                                  "Faktura 100200300", "tlf. 07712 345", "ISO 27001", "AB 12 34"])
def test_examples_do_not_hit_ordinary_numbers(text):
    s = Settings(patterns=[{k: e[k] for k in ("name", "regex", "severity")} for e in EXAMPLES])
    assert [p.name for p in s.patterns if p.compiled.search(text)] == []


def test_try_patterns_marks_hits_and_builtin():
    r = try_patterns("Sak | SAK-\\d+ | rød\nMobil | 9\\d\\d \\d\\d \\d{3}", "\n  <b> SAK-12 og sak-3\nRing 912 34 567")
    sak, mobil = r["patterns"]
    assert sak["count"] == 2 and sak["hits"] == ["SAK-12", "sak-3"] and sak["builtin"] == []
    assert mobil["builtin"] == ["Telefon"]
    assert "&lt;b&gt;" in r["html"] and '<mark class="other">SAK-12</mark>' in r["html"]


def test_try_patterns_errors():
    with pytest.raises(ValueError, match="Linje 1"):
        try_patterns("A | (", "x")
    with pytest.raises(ValueError, match="Sett inn|sett inn"):
        try_patterns("", "x")


def test_slow_pattern_is_stopped_and_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(business, "CUSTOM_TIMEOUT", 0.3)
    s = Settings(patterns=[{"name": "Treg", "regex": SLOW}, {"name": "Sak", "regex": r"SAK-\d+"}])
    doc = extract_text("a" * 80 + "\nSAK-12")
    started = time.monotonic()
    found = find_all(doc, s)
    assert time.monotonic() - started < 5
    assert "SAK-12" in [f.text for f in found]
    assert any("«Treg» brukte for lang tid" in w for w in doc.warnings)
    assert try_patterns(f"Treg | {SLOW}", "a" * 80)["patterns"][0]["too_slow"]

    from xlent_scanner_light.redact import redact
    from xlent_scanner_light.scan import scan_file

    p = tmp_path / "a.txt"
    p.write_text("a" * 80 + "\nSAK-12", encoding="utf-8")
    assert any("Treg" in w for w in scan_file(p, settings=s).warnings)
    assert any("Treg" in w for w in redact(p, tmp_path / "b.txt", settings=s).warnings)


def test_too_many_hits_are_reported():
    doc = extract_text("\n".join(f"SAK-{i}" for i in range(business.MAX_CUSTOM_MATCHES + 5)))
    find_all(doc, Settings(patterns=[{"name": "Sak", "regex": r"SAK-\d+"}]))
    assert any("flere enn" in w for w in doc.warnings)
