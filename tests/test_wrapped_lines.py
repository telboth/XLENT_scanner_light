"""Verdier som er brutt over to linjer (PDF, e-post og tekst med faste linjeskift).
Bare oppdiktede navn og numre."""
from __future__ import annotations

from xlent_scanner_light.extract import extract, extract_text, wrapped_lines
from xlent_scanner_light.redact import redact
from xlent_scanner_light.scan import find_all

PARAGRAPH = [
    "Dette er et kort notat om prosjektet vi leverte i fjor. Det ble skrevet av Kari",
    "Nordmann, som også ledet arbeidet. Hun kan nås på telefon +47",
    "912 34 567 og honoraret betales til kontonummer 1503 2201",
    "471 som vanlig. Notatet ble godkjent av ledergruppen i mars.",
]


def _found(lines):
    return [(f.category, f.text, f.block_index) for f in find_all(extract_text("\n".join(lines)))]


def test_value_split_over_lines_is_found_in_both_parts():
    found = _found(PARAGRAPH)
    assert ("person_name", "Kari", 0) in found and ("person_name", "Nordmann", 1) in found
    assert ("phone", "+47", 1) in found and ("phone", "912 34 567", 2) in found
    assert ("bank_account_no", "1503 2201", 2) in found and ("bank_account_no", "471", 3) in found


def test_hyphenation_is_removed_but_hyphenated_names_are_kept():
    lines = [
        "Honoraret for oppdraget i fjor betales som avtalt til konto-",
        "nummer 1503.2201.471 innen utgangen av måneden, sammen med resten.",
        "Kontaktperson for oppdraget er fortsatt den erfarne Susanne Rentch-",
        "Smith, som svarer på spørsmål om fakturaen og om avtalen generelt.",
    ]
    found = _found(lines)
    assert ("bank_account_no", "1503.2201.471", 1) in found
    assert ("person_name", "Susanne Rentch", 2) in found and ("person_name", "Smith", 3) in found


def test_short_lines_headings_and_fields_are_not_joined():
    lines = [
        "PERSONALNOTAT FOR AVDELINGEN I BERGEN OG OMEGN",
        "Navn: Kari Nordmann",
        "Avdeling: Økonomi og regnskap for hele konsernet",
        "Dette er en vanlig setning som slutter med punktum her.",
        "Tabell 1",
        "Bread 30 2 60",
    ]
    assert wrapped_lines(lines) == [False] * len(lines)
    assert wrapped_lines(["kort", "linje"]) == [False, False]


def test_unrelated_lines_do_not_become_a_name():
    lines = [
        "Rapporten beskriver hvordan leveransen ble planlagt og gjennomført i",
        "Bergen sammen med kunden, og hvordan vi fulgte opp etter lanseringen av",
        "Portalen i mai. Erfaringene brukes videre i neste fase av prosjektet her.",
    ]
    assert [f for f in _found(lines) if f[0] == "person_name"] == []


def test_pdf_redaction_removes_both_parts_and_checks_them(tmp_path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    src = tmp_path / "notat.pdf"
    c = canvas.Canvas(str(src), pagesize=A4, invariant=1)
    c.setFont("Helvetica", 10)
    for n, line in enumerate(PARAGRAPH):
        c.drawString(56, 800 - 14 * n, line)
    c.save()
    rep = redact(src, tmp_path / "kopi.pdf")
    assert rep.ok, rep.residue
    text = " ".join(b.text for b in extract(tmp_path / "kopi.pdf").blocks)
    for value in ("Kari", "Nordmann", "+47", "912 34 567", "1503 2201", "471 som"):
        assert value not in text, value
