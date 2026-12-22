"""Vern om den lokale serveren, og om programmet når filer eller mønstre er uvanlige."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
import zipfile

import pytest

from xlent_scanner_light import app, feedback, testpage
from xlent_scanner_light.extract import extract, extract_text
from xlent_scanner_light.pattern_examples import check_speed
from xlent_scanner_light.redact import redact
from xlent_scanner_light.report import to_csv, to_html, to_json
from xlent_scanner_light.scan import (
    BatchResult,
    FileResult,
    find_all,
    scan_file,
    scan_path,
)
from xlent_scanner_light.settings import CustomPattern, Settings


# ------------------------------------------------------------------ lokal server
@pytest.fixture()
def server():
    srv = testpage.serve(0, open_browser=False)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.mark.parametrize("query", ["", "?key=", "?key=feil", "?key=%C3%B8"])
def test_page_is_only_served_with_the_key(server, query):
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(testpage.page_url(server).split("?")[0] + query)
    body = err.value.read().decode()
    assert err.value.code == 403 and server.RequestHandlerClass.token not in body


def test_page_cannot_be_framed_and_only_runs_its_own_script(server):
    with urllib.request.urlopen(testpage.page_url(server)) as r:
        page, csp = r.read().decode(), r.headers["Content-Security-Policy"]
        assert r.headers["X-Frame-Options"] == "DENY" and r.headers["Referrer-Policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in csp
    script = next(p for p in csp.split(";") if "script-src" in p)
    nonce = re.search(r"'nonce-([^']+)'", script)[1]
    assert "unsafe-inline" not in script
    assert re.findall(r"<script[^>]*>", page) == [f'<script nonce="{nonce}">']
    assert not re.search(r"<[^>]+\son\w+=", page.split("<script")[0])  # slike attributter ville ikke virket
    with urllib.request.urlopen(testpage.page_url(server)) as r:
        assert nonce not in r.read().decode()


def test_import_cannot_replace_text_with_other_types():
    with pytest.raises(ValueError, match="regulært uttrykk"):
        Settings.from_dict({"patterns": [{"name": "x", "regex": 5}]})


# ------------------------------------------------------------------ uvanlige filer
def _rewrite(src, dst, name, edit):
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as b:
        for n in a.namelist():
            b.writestr(n, edit(a.read(n)) if n == name else a.read(n))


def test_stray_cell_far_away_does_not_hang(tmp_path):
    from openpyxl import Workbook, load_workbook

    wb = Workbook()
    wb.active["A1"], wb.active["A2"], wb.active["XFD1048576"] = "Kontaktperson", "Kari Nordmann", "slutt"
    src, dst = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    wb.save(src)
    started = time.monotonic()
    doc = extract(src)
    assert [(b.text, b.location, b.column_header) for b in doc.blocks if not b.hidden][1:] == [
        ("Kari Nordmann", "Ark Sheet!A2", "Kontaktperson"), ("slutt", "Ark Sheet!XFD1048576", None)]
    assert redact(src, dst).ok
    assert load_workbook(dst).active["A2"].value == "[NAVN]"
    assert time.monotonic() - started < 10


def test_office_file_that_expands_too_much_is_refused(tmp_path):
    from docx import Document

    Document().save(tmp_path / "a.docx")
    _rewrite(tmp_path / "a.docx", tmp_path / "b.docx", "word/document.xml",
             lambda d: d.replace(b"<w:body>", b"<w:body>" + b" " * (12 * 2**20)))
    r = scan_file(tmp_path / "b.docx")
    assert r.status == "error" and "uvanlig stor" in r.error and r.risk != "grønn"


def test_word_table_with_absurd_span_is_refused(tmp_path):
    from docx import Document

    d = Document()
    d.add_table(1, 2)
    d.save(tmp_path / "a.docx")
    _rewrite(tmp_path / "a.docx", tmp_path / "b.docx", "word/document.xml",
             lambda x: x.replace(b"<w:tcPr>", b'<w:tcPr><w:gridSpan w:val="2000000000"/>', 1))
    r = scan_file(tmp_path / "b.docx")
    assert r.status == "error" and "tabell" in r.error


def test_very_large_pdf_page_can_be_redacted(tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    c = Canvas(str(tmp_path / "a.pdf"), pagesize=(14000, 14000))
    c.setFont("Helvetica", 200)
    c.drawString(1000, 1000, "Kontaktperson: Kari Nordmann")
    c.save()
    rep = redact(tmp_path / "a.pdf", tmp_path / "b.pdf")
    assert rep.ok and rep.replaced == 1


def test_same_name_twice_in_zip_is_reported(tmp_path):
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as zf:
        zf.writestr("a.txt", "Kontaktperson: Kari Nordmann")
        with pytest.warns(UserWarning):
            zf.writestr("a.txt", "Ingenting her")
    batch = scan_path(tmp_path / "a.zip")
    assert [f.text for f in batch.files[0].findings] == ["Kari Nordmann"]
    assert "flere ganger" in batch.skipped[0].reason


@pytest.mark.parametrize("unit", ["Aa-", "1.1.", "Aa ", "a-"])
def test_long_line_takes_reasonable_time(unit):
    started = time.monotonic()
    find_all(extract_text(unit * (60_000 // len(unit))))
    assert time.monotonic() - started < 10  # var over 30 s


def test_broken_html_mail_takes_reasonable_time(tmp_path):
    p = tmp_path / "a.eml"
    p.write_bytes(b"Subject: x\nContent-Type: text/html\n\n<p>Kontaktperson: Kari Nordmann</p>" + b"<" * 300_000)
    started = time.monotonic()
    assert any(f.text == "Kari Nordmann" for f in scan_file(p).findings)
    assert time.monotonic() - started < 10


def test_slow_pattern_is_rejected_when_saved():
    with pytest.raises(ValueError, match="for tregt"):
        check_speed([CustomPattern("Treg", r"(a+)+$")])
    check_speed([CustomPattern("Prosjektkode", r"PRJ-\d{4}"), CustomPattern("Sak", r"\bsak\s+\w+[-/]\d+\b")])


# ------------------------------------------------------------------ rapporter og tilbakemelding
def _table_with_name_in_header():
    from xlent_scanner_light.extract import TABLE_CELL, Block, Document

    doc = Document("x", "docx")
    doc.blocks.append(Block("Ingrid Solberg", TABLE_CELL, "Tabell 1, rad 2, kolonne 1",
                            column_header="Kontaktperson Kari Nordmann"))
    return [f for f in find_all(doc) if f.category == "person_name"]


def test_masked_report_and_feedback_do_not_quote_the_document():
    f = _table_with_name_in_header()[0]
    assert any("Nordmann" in n for n, _ in f.signals)  # vises i programmet, men skal ikke ut av det
    batch = BatchResult("x", files=[FileResult("a.docx", "a.docx", findings=[f])])
    for render in (to_html, to_csv, to_json):
        assert "Nordmann" not in render(batch) and "Nordmann" in render(batch, include_values=True)
    feedback.record({"text": f.text, "key": "custom:Prosjekt Hemmelig", "reason": f.reason,
                     "signals": [{"name": n, "weight": w} for n, w in f.signals]})
    out = feedback.export()
    assert "Nordmann" not in out and "Hemmelig" not in out
    assert json.loads(out)["false_positives"][0]["category"] == "custom"


# ------------------------------------------------------------------ midlertidige filer
def test_leftover_temporary_files_are_removed_at_startup(tmp_path, monkeypatch):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(app, "app_data_dir", lambda: tmp_path)
    left = tmp_path / "xlent-scanner-light-midlertidig" / "xlent-light-zip-abc"
    left.mkdir(parents=True)
    (left / "a.docx").write_text("rest etter et krasj")
    (tmp_path / "andres.txt").write_text("skal ikke røres")
    own = app._use_own_temp()
    assert not left.exists() and tempfile.gettempdir() == str(own) and (tmp_path / "andres.txt").exists()


def test_temporary_folder_is_restored_when_the_program_ends(tmp_path, monkeypatch):
    import tempfile

    monkeypatch.setenv("XLENT_LIGHT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    used = []
    monkeypatch.setattr(app, "_run_window", lambda *a: used.append(tempfile.gettempdir()) or 0)
    assert app.main([]) == 0
    assert used != [str(tmp_path)] and tempfile.gettempdir() == str(tmp_path)
    with tempfile.TemporaryDirectory():
        pass
