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


def test_tittel_med_to_ord_foran_navn():
    assert ("Ella Nordvik", "sure") in _find("We met Prime Minister Ella Nordvik - she is public.", "person_name")


def test_fornavn_alene_etter_slektsord_er_mulige():
    assert _find("I have two children Eivind and Olav.", "person_name") == [
        ("Eivind", "possible"), ("Olav", "possible")]
    assert _find("Søsteren min heter Liv.", "person_name") == [("Liv", "possible")]


def test_slektsord_om_ting_gir_ikke_navn():
    assert _find("The child process Worker restarts, and our sister team Phoenix owns the API.", "person_name") == []


def test_gate_uten_husnummer_som_bosted():
    assert _find("My aunt lives in Furuveien in Oslo.", "address") == [("Furuveien", "possible")]
    assert _find("The service lives in Westgate, our main cluster.", "address") == []
    assert _find("Vi flyttet kontoret til Strandgata i Oslo.", "address") == []


def test_kontonummer_kontekst_over_flere_tall():
    text = "Account numbers: 1111.22.33335 and finally 98765432109."
    assert [t for t, _ in _find(text, "bank_account_no")] == ["1111.22.33335", "98765432109"]


def test_firmanavn_uten_selskapsform_via_svarteliste_og_kundeliste():
    from xlent_scanner_light.settings import Settings

    doc = Document("x.txt", "txt", [Block("I work for a survey company called Seabright.", "paragraph", "linje 1")])
    assert not [f for f in find_all(doc) if "Seabright" in f.text]
    for s in (Settings(deny=["seabright"]), Settings(clients=["Seabright"])):
        assert [f.text for f in find_all(doc, s) if f.category in ("blacklist", "client")] == ["Seabright"]
