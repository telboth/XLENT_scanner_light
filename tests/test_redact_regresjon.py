"""Regresjon fra brukertest 22.12: «Sladd og lagre kopi» stoppet med «4 funn finnes fortsatt».

Årsaker: tekst i Word-lenker ble ikke sladdet, «100» i «100kr» ble ikke erstattet, og
kontrollen fant «234» inne i et annet tall. Bare oppdiktede verdier.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

from xlent_scanner_light.extract import extract
from xlent_scanner_light.redact import Target, redact
from xlent_scanner_light.scan import find_all


def _docx_with_link(path: Path) -> None:
    from docx import Document
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    d = Document()
    p = d.add_paragraph("Se nettsidene ")
    r_id = p.part.relate_to("http://www.fjordlys.example/kontakt", RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "www.fjordlys.example"
    run.append(t)
    link.append(run)
    p._p.append(link)
    p.add_run(" eller skriv til kari.hansen@fjordlys.example.")
    d.add_paragraph("Timepris: 950kr, eller nkr 234,- for reise. Referanse 1234 5678.")
    d.save(str(path))


def test_lenketekst_og_lenkeadresse_sladdes(tmp_path):
    src, dst = tmp_path / "lenke.docx", tmp_path / "sladdet.docx"
    _docx_with_link(src)
    assert "www.fjordlys.example" in extract(src).text
    rep = redact(src, dst)
    assert rep.ok, rep.residue_where
    text = extract(dst).text
    assert "fjordlys" not in text and "950" not in text and "nkr 234" not in text
    with zipfile.ZipFile(dst) as z:
        raw = b"".join(z.read(n) for n in z.namelist() if n.endswith((".xml", ".rels")))
    assert b"fjordlys" not in raw  # heller ikke i lenkeadressen
    assert b"1234 5678" in raw  # tall som ikke er funn, står urørt
    assert [f for f in find_all(extract(dst)) if not f.text.startswith("[")] == []


def test_kontrollen_teller_ikke_treff_inne_i_andre_tall(tmp_path):
    src = tmp_path / "tall.txt"
    src.write_text("Beløp 234 kr. Referanse 12345678.\n", encoding="utf-8")
    rep = redact(src, tmp_path / "ut.txt", targets=[Target("234", "amount")])
    assert rep.ok, rep.residue_where
    assert (tmp_path / "ut.txt").read_text(encoding="utf-8").startswith("Beløp [BELØP] kr. Referanse 12345678.")


def test_rester_vises_med_plassering(tmp_path, monkeypatch):
    """Står et funn igjen, sier rapporten hvilket og hvor, så brukeren ikke står fast."""
    import shutil

    from xlent_scanner_light import redact as redact_mod

    monkeypatch.setitem(redact_mod._HANDLERS, "txt", lambda src, dst, targets, rep: shutil.copy(src, dst))
    src = tmp_path / "a.txt"
    src.write_text("Hei\nKontakt Kari Hansen i dag.\n", encoding="utf-8")
    rep = redact(src, tmp_path / "ut.txt", targets=[Target("Kari Hansen", "person_name")])
    assert not rep.ok
    assert rep.residue_where == ["«Kari Hansen» (Linje 2)"]
