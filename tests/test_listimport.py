"""Lister fra Excel, CSV, Word og tekst. Alle navn er oppdiktede."""
import csv
import datetime

import pytest
from docx import Document as Docx
from openpyxl import Workbook

from xlent_scanner_light.extract import UnsupportedFormat, extract
from xlent_scanner_light.listimport import read_list, risk_reason, short_name


def _xlsx(path, rows, title="Kunder"):
    wb = Workbook()
    wb.active.title = title
    for r in rows:
        wb.active.append(r)
    wb.save(path)
    return path


def test_xlsx_title_blank_rows_duplicates_and_best_column_first(tmp_path):
    p = _xlsx(tmp_path / "k.xlsx", [
        ["Kundeliste 2026"], [],
        ["Kundenr", "Kundenavn", "Poststed", "Opprettet"],
        [10412, "Fjordlys Konsult AS", "Bergen", datetime.date(2024, 1, 2)],
        [10413, "  Nordvik   Rådgivning AS ", "Bergen", None],
        [],
        [10414, "fjordlys konsult as", "Oslo", None],
    ])
    cols = read_list(p).columns
    assert cols[0].label == "Ark Kunder, Kundenavn"
    assert cols[0].values == ["Fjordlys Konsult AS", "Nordvik Rådgivning AS"] and cols[0].duplicates == 1
    assert next(c for c in cols if c.header == "Kundenr").values == ["10412", "10413", "10414"]
    assert all(c.header != "Opprettet" for c in cols)  # bare datoer


def test_xlsx_without_header_keeps_first_row(tmp_path):
    p = _xlsx(tmp_path / "k.xlsx", [["Fjordlys Konsult AS", "x1"], ["Customer Care Brevik AS", "x2"]])
    assert read_list(p).columns[0].values == ["Fjordlys Konsult AS", "Customer Care Brevik AS"]


def test_unknown_header_over_numbers_is_not_a_value(tmp_path):
    p = _xlsx(tmp_path / "k.xlsx", [["Motpart", "Volum"], ["Fjordlys AS", 10], ["Nordvik AS", 20]])
    c = read_list(p).columns[0]
    assert c.header == "Motpart" and c.values == ["Fjordlys AS", "Nordvik AS"]


def test_all_sheets_are_offered(tmp_path):
    wb = Workbook()
    wb.active.title = "Info"
    wb.active.append(["Laget av økonomi"])
    ws = wb.create_sheet("Kunder")
    for v in ("Kunde", "Fjordlys AS", "Nordvik AS"):
        ws.append([v])
    wb.save(tmp_path / "k.xlsx")
    assert [c.label for c in read_list(tmp_path / "k.xlsx").columns] == ["Ark Kunder, Kunde", "Ark Info, kolonne A"]


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8-sig", "utf-16"])
def test_csv_semicolon_encodings(tmp_path, encoding):
    p = tmp_path / "k.csv"
    p.write_bytes("Kundenr;Kundenavn\r\n1;Blåbær Søndre AS\r\n2;\"Ærfugl; Berg AS\"\r\n".encode(encoding))
    assert read_list(p).columns[0].values == ["Blåbær Søndre AS", "Ærfugl; Berg AS"]


def test_csv_single_column_with_commas_in_names(tmp_path):
    p = tmp_path / "k.csv"
    p.write_text("Kunde\nFjord, Berg & Co\nNordvik AS\nSolhaug AS\n", encoding="utf-8")
    c = read_list(p).columns
    assert len(c) == 1 and c[0].values == ["Fjord, Berg & Co", "Nordvik AS", "Solhaug AS"]


def test_csv_comma_tab_and_sep_hint(tmp_path):
    p = tmp_path / "k.csv"
    for text in ("id,name\n1,Fjordlys Ltd\n2,Nordvik Ltd\n", "id\tname\n1\tFjordlys Ltd\n2\tNordvik Ltd\n",
                 "sep=,\nid,name\n1,Fjordlys Ltd\n2,Nordvik Ltd\n"):
        p.write_text(text, encoding="utf-8")
        assert read_list(p).columns[0].values == ["Fjordlys Ltd", "Nordvik Ltd"]


def test_docx_bullets_prose_and_table(tmp_path):
    d = Docx()
    d.add_heading("Våre kunder", 1)
    d.add_paragraph("Dette er listen over kunder vi har jobbet med de siste årene.")
    d.add_paragraph("Kunder:")
    for v in ("Fjordlys Konsult AS", "Nordvik Rådgivning AS"):
        d.add_paragraph(v, style="List Bullet")
    t = d.add_table(rows=0, cols=2)
    for row in (("Kundenavn", "Org.nr."), ("Solhaug Drift AS", "x"), ("Brevik Maritim AS", "y")):
        for cell, v in zip(t.add_row().cells, row):
            cell.text = v
    d.save(tmp_path / "k.docx")
    out = read_list(tmp_path / "k.docx")
    by = {c.label: c.values for c in out.columns}
    assert by["Avsnitt og punktlister"] == ["Fjordlys Konsult AS", "Nordvik Rådgivning AS"]
    assert by["Tabell 1, Kundenavn"] == ["Solhaug Drift AS", "Brevik Maritim AS"]
    assert "1 avsnitt" in out.notes[0]


def test_txt_typed_bullets_and_numbers(tmp_path):
    p = tmp_path / "k.txt"
    p.write_text("- Fjordlys AS\n- 3. Etasje AS\n\n- Nordvik AS\n", encoding="utf-8")
    assert read_list(p).columns[0].values == ["Fjordlys AS", "3. Etasje AS", "Nordvik AS"]


def test_deny_list_prefers_term_column(tmp_path):
    p = tmp_path / "k.csv"
    with p.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, delimiter=";").writerows([["Eier", "Prosjektnavn"], ["Avdeling A", "Ørneblikk"], ["Avdeling B", "Tindebris"]])
    assert read_list(p, "deny").columns[0].values == ["Ørneblikk", "Tindebris"]


@pytest.mark.parametrize("name,content,match", [
    ("k.xls", b"x", "lagre den som .xlsx"), ("k.pdf", b"x", "Velg en Excel-fil"), ("k.xlsx", b"\xd0\xcf\x11\xe0", "passordbeskyttet"),
    ("k.docx", b"\xd0\xcf\x11\xe0", "passordbeskyttet"), ("k.csv", b"", "Fant ingen tekst"),
])
def test_unreadable_files_get_clear_message(tmp_path, name, content, match):
    p = tmp_path / name
    p.write_bytes(content)
    with pytest.raises(UnsupportedFormat, match=match):
        read_list(p)


@pytest.mark.parametrize("text", ["If", "Vår", "Bane", "Energi", "Oslo", "Kari", "12345", "Partner", "januar"])
def test_risky_words(text):
    assert risk_reason(text)


@pytest.mark.parametrize("text", ["Fjordlys", "Nordvik Energi", "Bane Nord Øst", "Ørneblikk"])
def test_specific_names_are_not_risky(text):
    assert risk_reason(text) is None


def test_short_name():
    assert short_name("Fjordlys Konsult AS") == "Fjordlys Konsult"
    assert short_name("Nordvik AB (publ)") == "Nordvik" and short_name("Solhaug, Inc.") == "Solhaug"
    assert short_name("Fjordlys") is None and short_name("Atlas") is None


def test_scan_reads_windows_1252_csv(tmp_path):
    """Norsk Excel lagrer CSV slik. Før ble æ, ø og å til ukjente tegn, og navnene ble ikke funnet."""
    p = tmp_path / "a.csv"
    p.write_bytes("Navn;Sted\r\nBjørn Sæther;Tromsø\r\n".encode("cp1252"))
    doc = extract(p)
    assert "Bjørn Sæther" in [b.text for b in doc.blocks]
