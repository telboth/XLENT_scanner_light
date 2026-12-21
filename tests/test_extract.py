"""Milepæl 2: strukturert tekstuttrekk."""
import json
from pathlib import Path

import pytest

from xlent_scanner_light import extract as ex

ROOT = Path(__file__).resolve().parents[1]
TESTDATA = ROOT / "testdata"
FASIT = sorted((TESTDATA / "fasit").glob("*.json"))


def _load(fp):
    fasit = json.loads(fp.read_text(encoding="utf-8"))
    return fasit, ex.extract(TESTDATA / fasit["document"])


@pytest.mark.parametrize("fp", FASIT, ids=lambda p: p.stem)
def test_every_fasit_text_is_extracted(fp):
    fasit, doc = _load(fp)
    assert doc.status == "ok"
    text = doc.text
    for item in fasit["findings"]:
        assert text.count(item["text"]) >= item["count"], item["text"]
    for item in fasit["must_not_flag"]:
        assert item["text"] in text, item["text"]


def _blocks(name):
    return ex.extract(TESTDATA / "dokumenter" / name).blocks


def _find(blocks, needle):
    return [b for b in blocks if needle in b.text]


def test_docx_header_footer_table_and_signature_lines():
    blocks = _blocks("01_moetereferat_nb.docx")
    assert any(b.kind == ex.PAGE_HEADER for b in _find(blocks, "Øystein Dahl"))
    assert any(b.kind == ex.PAGE_FOOTER for b in _find(blocks, "org.nr."))
    cell = _find(blocks, "Mohammed Rahimi")[0]
    assert cell.kind == ex.TABLE_CELL and cell.column_header == "Navn"
    # Signaturen er delt i egne linjer
    assert any(b.text == "Øystein Dahl" and b.kind == ex.PARAGRAPH for b in blocks)
    assert any(b.kind == ex.HEADING for b in blocks)


def test_xlsx_cells_know_their_column_header():
    blocks = _blocks("02_kundeliste.xlsx")
    by_text = {b.text: b for b in blocks}
    assert by_text["Mæland"].column_header == "Etternavn"
    assert by_text["Siri"].column_header == "Fornavn"
    assert by_text["Haugen, Ingrid"].column_header == "Kontaktperson"
    assert by_text["Mæland"].location == "Ark Kunder!C2"


def test_pptx_slides_and_notes():
    blocks = _blocks("04_prosjektpresentasjon_da_nb.pptx")
    assert any(b.kind == ex.NOTES for b in _find(blocks, "Mette Kjærgaard"))
    assert any(b.kind == ex.PARAGRAPH for b in _find(blocks, "Oluwaseun Adeyemi"))
    assert any(b.kind == ex.HEADING for b in _find(blocks, "Teamet"))


def test_pdf_lines_per_page():
    blocks = _blocks("03_avtale_sv_en.pdf")
    assert any(b.location.startswith("Side 2") for b in _find(blocks, "Emily Carter"))


def test_eml_headers_are_separate_blocks():
    blocks = _blocks("05_epost_traad_en_nb.eml")
    frm = [b for b in blocks if b.kind == ex.EMAIL_HEADER and b.header_field == "From"]
    assert frm and "Emily Carter" in frm[0].text
    assert any(b.kind == ex.LINE for b in _find(blocks, "passord"))


def test_pdf_without_text_is_not_checked(tmp_path):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument.new()
    pdf.new_page(595, 842)
    path = tmp_path / "skannet.pdf"
    pdf.save(path)
    doc = ex.extract(path)
    assert doc.status == "not_checked"
    assert doc.warnings


def test_csv_and_pasted_text(tmp_path):
    path = tmp_path / "liste.csv"
    path.write_text("Navn;E-post\nKari Nordmann;kari@example.org\n", encoding="utf-8")
    blocks = ex.extract(path).blocks
    assert any(b.text == "Kari Nordmann" and b.column_header == "Navn" for b in blocks)
    pasted = ex.extract_text("Hei\nMed vennlig hilsen\nKari")
    assert [b.text for b in pasted.blocks] == ["Hei", "Med vennlig hilsen", "Kari"]


def test_unsupported_format(tmp_path):
    path = tmp_path / "bilde.png"
    path.write_bytes(b"\x89PNG")
    with pytest.raises(ex.UnsupportedFormat):
        ex.extract(path)
