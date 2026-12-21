"""Lokal testside: sikkerhet og analyse."""
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

import pytest

from xlent_scanner_light import testpage

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def server():
    srv = testpage.serve(0, open_browser=False)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _url(srv, path="/"):
    return f"http://127.0.0.1:{srv.server_address[1]}{path}"


def _file_headers(token, name):
    return {"Content-Type": "application/octet-stream", "X-File-Name": quote(name), "X-Token": token}


def _post(srv, path, body, headers):
    req = urllib.request.Request(_url(srv, path), data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_binds_to_localhost_only(server):
    assert server.server_address[0] == "127.0.0.1"


def test_page_contains_token_and_text_analysis_works(server):
    with urllib.request.urlopen(_url(server)) as r:
        page = r.read().decode()
    token = server.RequestHandlerClass.token
    assert token in page
    status, data = _post(server, "/analyze-text", json.dumps({"text": "Kontaktperson: Ingrid Solberg Haugen, ingrid@example.org"}).encode(),
                         {"Content-Type": "application/json", "X-Token": token})
    assert status == 200
    cats = {(f["category"], f["text"]) for f in data["findings"]}
    assert ("Navn", "Ingrid Solberg Haugen") in cats and ("E-post", "ingrid@example.org") in cats
    assert '<mark class="name">Ingrid Solberg Haugen</mark>' in data["blocks"][0]["html"]


def test_requests_without_token_are_refused(server):
    status, _ = _post(server, "/analyze-text", b'{"text":"x"}', {"Content-Type": "application/json"})
    assert status == 403


def test_simple_cross_site_post_is_refused(server):
    token = server.RequestHandlerClass.token
    status, _ = _post(server, "/analyze-text", b'{"text":"x"}', {"Content-Type": "text/plain", "X-Token": token})
    assert status == 415


def test_foreign_host_header_is_refused(server):
    req = urllib.request.Request(_url(server), headers={"Host": "evil.example"})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req)
    assert exc.value.code == 403


def test_file_upload(server):
    token = server.RequestHandlerClass.token
    data = (ROOT / "testdata" / "dokumenter" / "02_kundeliste.xlsx").read_bytes()
    status, result = _post(server, "/analyze-file", data, _file_headers(token, "kundeliste.xlsx"))
    assert status == 200, result
    assert result["file_name"] == "kundeliste.xlsx"
    assert "Mæland" in {f["text"] for f in result["findings"]}


def test_redact_upload_returns_redacted_copy(server):
    token = server.RequestHandlerClass.token
    data = (ROOT / "testdata" / "dokumenter" / "03_avtale_sv_en.pdf").read_bytes()
    req = urllib.request.Request(
        _url(server, "/redact-file"), data=data, headers=_file_headers(token, "avtale.pdf"), method="POST"
    )
    with urllib.request.urlopen(req) as r:
        assert r.status == 200
        assert "avtale_sladdet.pdf" in r.headers["Content-Disposition"]
        out = r.read()
    assert out.startswith(b"%PDF") and out != data


def test_oversized_upload_gets_clear_error_not_broken_connection(server, monkeypatch):
    monkeypatch.setattr(testpage, "MAX_UPLOAD", 1000)
    token = server.RequestHandlerClass.token
    status, result = _post(server, "/analyze-file", b"x" * 200_000, _file_headers(token, "stor.txt"))
    assert status == 413
    assert "MB" in result["error"]


def test_limit_is_250_mb():
    assert testpage.MAX_UPLOAD == 250 * 1024 * 1024


def test_upload_with_non_ascii_name_and_temp_files_removed(server, monkeypatch, tmp_path):
    monkeypatch.setattr(testpage.tempfile, "tempdir", str(tmp_path))
    token = server.RequestHandlerClass.token
    data = (ROOT / "testdata" / "dokumenter" / "01_moetereferat_nb.docx").read_bytes()
    status, result = _post(server, "/analyze-file", data, _file_headers(token, "Møtereferat æøå.docx"))
    assert status == 200 and result["file_name"] == "Møtereferat æøå.docx"
    assert list(tmp_path.iterdir()) == []


def test_unsupported_type_is_rejected(server):
    token = server.RequestHandlerClass.token
    status, result = _post(server, "/analyze-file", b"MZ", _file_headers(token, "program.exe"))
    assert status == 400 and ".exe" in result["error"]


def test_stale_token_tells_user_to_reload(server):
    status, result = _post(server, "/analyze-text", b"{}", {"Content-Type": "application/json", "X-Token": "gammel"})
    assert status == 403
    assert "Last inn siden på nytt" in result["error"]


def test_server_logs_request_without_content(server, capsys):
    token = server.RequestHandlerClass.token
    body = json.dumps({"text": "Kari Nordmann ringte 912 34 567"}).encode()
    status, _ = _post(server, "/analyze-text", body, {"Content-Type": "application/json", "X-Token": token})
    assert status == 200
    out = capsys.readouterr().out
    assert "/analyze-text" in out and "Kari" not in out and "912" not in out


def _app_server(save_dialog):
    srv = testpage.serve(0, open_browser=False, save_dialog=save_dialog)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_app_mode_saves_via_dialog(tmp_path):
    target = tmp_path / "valgt.pdf"
    asked = []
    srv = _app_server(lambda name: asked.append(name) or str(target))
    try:
        assert srv.server_address[1] != testpage.PREFERRED_PORT
        token = srv.RequestHandlerClass.token
        with urllib.request.urlopen(_url(srv)) as r:
            page = r.read().decode()
        assert "const APP = true" in page and "<title>XLENT scanner light</title>" in page
        data = (ROOT / "testdata" / "dokumenter" / "03_avtale_sv_en.pdf").read_bytes()
        status, result = _post(srv, "/redact-file", data, _file_headers(token, "avtale.pdf"))
        assert status == 200 and result["saved"] == str(target)
        assert asked == ["avtale_sladdet.pdf"]
        assert target.read_bytes().startswith(b"%PDF")
    finally:
        srv.shutdown()
        srv.server_close()


def test_app_mode_cancelled_dialog_saves_nothing(tmp_path):
    srv = _app_server(lambda name: None)
    try:
        token = srv.RequestHandlerClass.token
        data = (ROOT / "testdata" / "dokumenter" / "11_fagartikkel_en.md").read_bytes()
        status, result = _post(srv, "/redact-file", data, _file_headers(token, "artikkel.md"))
        assert status == 200 and result.get("cancelled") is True
    finally:
        srv.shutdown()
        srv.server_close()
