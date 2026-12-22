"""Regresjon fra brukertest 22.12 (engelsk Word-dokument). Bare oppdiktede verdier."""
from __future__ import annotations

from xlent_scanner_light.extract import Block, Document
from xlent_scanner_light.scan import find_all


def _find(text: str, category: str):
    doc = Document("x.txt", "txt", [Block(text, "paragraph", "linje 1")])
    return [(f.text, f.level) for f in find_all(doc) if f.category == category]


def test_pris_per_time_med_kr_inntil_tallet():
    assert ("250", "sure") in _find("Cost per hour: 250kr for the workshop.", "rate")


def test_belop_med_valuta_er_mulige():
    found = _find("The ticket was 345kr, or nkr 234,- with a discount.", "amount")
    assert found == [("345", "possible"), ("234", "possible")]


def test_materialkostnad_i_dollar():
    assert ("1500", "sure") in _find("Material cost: US$1500", "amount")


def test_amerikansk_telefonnummer():
    assert [t for t, _ in _find("Call us at (555) 210-4477 or +1 (555) 210-4478.", "phone")] == [
        "(555) 210-4477", "+1 (555) 210-4478"]


def test_kontonummer_med_feil_kontrollsiffer_etter_kontoord():
    assert _find("Kontonummer: 1111.22.33335", "bank_account_no") == [("1111.22.33335", "possible")]
    assert _find("Referanse 1111.22.33335", "bank_account_no") == []
