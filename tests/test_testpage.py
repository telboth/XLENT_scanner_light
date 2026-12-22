"""Lokal testside: sikkerhet og analyse."""
import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, unquote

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
    with urllib.request.urlopen(testpage.page_url(server)) as r:
        page = r.read().decode()
    token = server.RequestHandlerClass.token
    assert token in page
    status, data = _post(server, "/analyze-text", json.dumps({"text": "Kontaktperson: Ingrid Solberg Haugen, ingrid@example.org"}).encode(),
                         {"Content-Type": "application/json", "X-Token": token})
    assert status == 200
    cats = {(f["category"], f["text"]) for f in data["findings"]}
    assert ("Navn", "Ingrid Solberg Haugen") in cats and ("E-post", "ingrid@example.org") in cats
    assert '<mark class="name">Ingrid Solberg Haugen</mark>' in data["blocks"][0]["html"]


def test_logo_is_served_locally(server):
    with urllib.request.urlopen(testpage.page_url(server)) as r:
        page = r.read().decode()
    assert '<img src="/logo.svg" alt="XLENT">' in page
    assert not {"__HEADING__", "__TITLE__", "__VERSION__", "__SUFFIXES__"} & set(re.findall(r"__[A-Z]+__", page))
    assert not re.search(r"""(?:src|href)=["']https?:|url\(""", page)  # ingen eksterne ressurser
    with urllib.request.urlopen(_url(server, "/logo.svg")) as r:
        assert r.headers["Content-Type"] == "image/svg+xml"
        assert b"<svg" in r.read()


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
    assert "vinduet som åpnet seg sist" in result["error"]


def test_server_logs_request_without_content(server, capsys):
    token = server.RequestHandlerClass.token
    body = json.dumps({"text": "Kari Nordmann ringte 912 34 567"}).encode()
    status, _ = _post(server, "/analyze-text", body, {"Content-Type": "application/json", "X-Token": token})
    assert status == 200
    # Logglinjen skrives etter at svaret er sendt; vent litt på den.
    import time

    out = ""
    for _ in range(50):
        out += capsys.readouterr().out
        if "/analyze-text" in out:
            break
        time.sleep(0.02)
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
        with urllib.request.urlopen(testpage.page_url(srv)) as r:
            page = r.read().decode()
        assert "const APP = true" in page and "<title>Redaction Scanner</title>" in page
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


# ---------------------------------------------------------------- mappe, rapport og innstillinger
SENSITIVE = "Kontaktperson: Kari Nordmann, tlf. 912 34 567, fødselsnummer 14038540069."


def _api(srv, path, body=None):
    token = srv.RequestHandlerClass.token
    return _post(srv, path, json.dumps(body or {}).encode(), {"Content-Type": "application/json", "X-Token": token})


def _wait(srv):
    import time

    for _ in range(200):
        _, st = _api(srv, "/job-status")
        if st["state"] != "running":
            return st
        time.sleep(0.05)
    raise AssertionError("jobben ble ikke ferdig")


def test_folder_scan_report_and_redact(server, tmp_path):
    src = tmp_path / "mappe"
    src.mkdir()
    (src / "a.txt").write_text(SENSITIVE, encoding="utf-8")
    status, st = _api(server, "/scan-start", {"path": str(src)})
    assert status == 200 and st["kind"] == "scan"
    st = _wait(server)
    assert st["state"] == "done" and st["result"]["risk"] == "svart"
    assert st["result"]["files"][0]["file"] == "a.txt"
    # Rapport lastes ned i nettlesermodus, med maskerte verdier.
    token = server.RequestHandlerClass.token
    req = urllib.request.Request(_url(server, "/report"), data=b'{"format":"csv"}', method="POST",
                                 headers={"Content-Type": "application/json", "X-Token": token})
    with urllib.request.urlopen(req) as r:
        body = r.read().decode("utf-8-sig")
        assert "attachment" in r.headers["Content-Disposition"]
    assert "a.txt;svart" in body and "14038540069" not in body
    status, st = _api(server, "/redact-batch", {"out_dir": str(tmp_path / "ut")})
    assert status == 200
    st = _wait(server)
    assert st["kind"] == "redact" and st["result"]["ok"] == 1
    assert "912 34 567" not in (tmp_path / "ut" / "a_sladdet.txt").read_text(encoding="utf-8")


def test_redact_batch_defaults_to_redacted_subfolder(server, tmp_path):
    src = tmp_path / "mappe"
    src.mkdir()
    (src / "a.txt").write_text(SENSITIVE, encoding="utf-8")
    _api(server, "/scan-start", {"path": str(src)})
    st = _wait(server)
    assert st["result"]["default_out"] == str(src.resolve() / "redacted")
    assert not (src / "redacted").exists()
    status, st = _api(server, "/redact-batch", {})  # tomt felt: bruk forslaget, ingen dialog
    assert status == 200
    st = _wait(server)
    assert st["result"]["ok"] == 1
    assert (src / "redacted" / "a_sladdet.txt").exists()


def test_scan_errors_are_readable(server, tmp_path):
    status, data = _api(server, "/scan-start", {"path": str(tmp_path / "finnes-ikke")})
    assert status == 400 and "Finner ikke" in data["error"]
    status, data = _api(server, "/report", {"format": "html"})
    assert status == 400 and "Skann en mappe først" in data["error"]
    status, data = _api(server, "/pick-folder")
    assert status == 400 and "Skriv inn stien" in data["error"]  # ingen mappevelger på maskinen


def test_zip_upload_scan(server, tmp_path):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("inni/a.txt", SENSITIVE)
    token = server.RequestHandlerClass.token
    status, st = _post(server, "/scan-upload", buf.getvalue(), _file_headers(token, "pakke.zip"))
    assert status == 200
    st = _wait(server)
    assert [f["file"] for f in st["result"]["files"]] == ["pakke.zip/inni/a.txt"]
    tmp_dirs = list(server.RequestHandlerClass.state.extra_tmp)
    assert tmp_dirs and tmp_dirs[0].exists()
    server.RequestHandlerClass.state.close()
    assert not tmp_dirs[0].exists()


def test_settings_and_allow_list(server):
    status, data = _api(server, "/settings-save", {"allow": [], "deny": ["Prosjekt Falk"], "ignore": ["*.tmp"]})
    assert status == 200 and data["deny"] == ["Prosjekt Falk"]
    _, d = _api(server, "/analyze-text", {"text": "Kontaktperson: Kari Nordmann om Prosjekt Falk."})
    found = {(f["key"], f["text"]) for f in d["findings"]}
    assert ("blacklist", "Prosjekt Falk") in found and ("person_name", "Kari Nordmann") in found
    assert d["risk"] == "rød"
    status, _ = _api(server, "/allow-add", {"text": "Kari Nordmann"})
    assert status == 200
    _, d = _api(server, "/analyze-text", {"text": "Kontaktperson: Kari Nordmann om Prosjekt Falk."})
    assert "Kari Nordmann" not in {f["text"] for f in d["findings"]}
    _, s = _api(server, "/settings-get")
    assert s["allow"] == ["Kari Nordmann"] and s["ignore"] == ["*.tmp"]


def test_app_mode_report_uses_save_dialog(tmp_path):
    target = tmp_path / "rapport.html"
    srv = testpage.serve(0, open_browser=False, save_dialog=lambda name: str(target), folder_dialog=lambda: str(tmp_path))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        (tmp_path / "a.txt").write_text(SENSITIVE, encoding="utf-8")
        _, d = _api(srv, "/pick-folder")
        assert d["path"] == str(tmp_path)
        _api(srv, "/scan-start", {"path": str(tmp_path)})
        assert _wait(srv)["state"] == "done"
        status, d = _api(srv, "/report", {"format": "html"})
        assert status == 200 and d["saved"] == str(target)
        assert "Skannerapport" in target.read_text(encoding="utf-8")
    finally:
        srv.shutdown()
        srv.server_close()


def test_browser_mode_folder_picker(server, monkeypatch, tmp_path):
    from xlent_scanner_light import dialogs

    monkeypatch.setattr(dialogs, "choose_folder", lambda: str(tmp_path))
    status, d = _api(server, "/pick-folder")
    assert status == 200 and d["path"] == str(tmp_path)
    monkeypatch.setattr(dialogs, "choose_folder", lambda: None)
    status, d = _api(server, "/pick-folder")
    assert status == 200 and d["cancelled"] is True


def test_settings_patterns_import_export(server, tmp_path):
    status, d = _api(server, "/settings-save", {"patterns_text": "Kode | PRJ-\\d{4} | rød", "clients": ["Nordlys Energi"],
                                                 "disabled": ["url"]})
    assert status == 200 and d["patterns"][0]["severity"] == "rød" and "url" in d["groups"]
    _, a = _api(server, "/analyze-text", {"text": "Nordlys Energi og PRJ-1234, se www.example.org"})
    got = {(f["category"], f["text"]) for f in a["findings"]}
    assert ("Egendefinert: Kode", "PRJ-1234") in got and ("Kunde", "Nordlys Energi") in got
    assert a["risk"] == "rød" and not any(f["key"] == "url" for f in a["findings"])
    status, d = _api(server, "/settings-save", {"patterns_text": "Kode | ("})
    assert status == 400 and "Linje 1" in d["error"]
    token = server.RequestHandlerClass.token
    req = urllib.request.Request(_url(server, "/settings-export"), data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json", "X-Token": token})
    with urllib.request.urlopen(req) as r:
        exported = r.read().decode("utf-8")
    assert json.loads(exported)["clients"] == ["Nordlys Energi"]
    status, d = _api(server, "/settings-import", {"content": json.dumps({"clients": ["Fjellbyen kommune"]}), "mode": "merge"})
    assert status == 200 and d["clients"] == ["Nordlys Energi", "Fjellbyen kommune"] and d["patterns"]
    status, d = _api(server, "/settings-import", {"content": "ikke json", "mode": "merge"})
    assert status == 400 and "JSON" in d["error"]
    status, d = _api(server, "/settings-import", {"content": exported, "mode": "replace"})
    assert status == 200 and d["clients"] == ["Nordlys Energi"]


def test_allow_add_records_feedback_without_text(server):
    finding = {"key": "secret", "level": "mulig", "score": None, "reason": "lang tilfeldig streng (mulig nøkkel)",
               "signals": [], "location": "Side 29, linje 11", "format": "pdf"}
    status, d = _api(server, "/allow-add", {"text": "com/file/d/abc/view", "finding": finding})
    assert status == 200 and d["feedback"] == 1
    token = server.RequestHandlerClass.token
    req = urllib.request.Request(_url(server, "/feedback-export"), data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json", "X-Token": token})
    with urllib.request.urlopen(req) as r:
        body = r.read().decode("utf-8")
    assert "abc" not in body and "aaa/aaaa/a/aaa/aaaa" in body
    _, s = _api(server, "/settings-get")
    assert s["feedback"] == 1
    _api(server, "/feedback-clear")
    _, s = _api(server, "/settings-get")
    assert s["feedback"] == 0


def test_deny_add_from_selection(server):
    text = "Jeg jobber i Seabright, et lite selskap."
    _, d = _api(server, "/analyze-text", {"text": text})
    assert "Seabright" not in {f["text"] for f in d["findings"]}
    status, d = _api(server, "/deny-add", {"text": "  Seabright \n"})
    assert status == 200 and d["text"] == "Seabright"
    _api(server, "/deny-add", {"text": "seabright"})  # finnes fra før: ingen dublett
    _, s = _api(server, "/settings-get")
    assert s["deny"] == ["Seabright"]
    _, d = _api(server, "/analyze-text", {"text": text})
    assert ("blacklist", "Seabright") in {(f["key"], f["text"]) for f in d["findings"]}
    status, _ = _api(server, "/deny-add", {"text": "x"})
    assert status == 400


def test_tabs_are_not_nested():
    """En fane inne i en annen vises aldri. Det skjedde da en avsluttende </div> forsvant i en fletting."""
    from html.parser import HTMLParser

    open_tags, tabs = [], []

    class Tabs(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag in {"input", "img", "br", "meta"}:
                return
            a = dict(attrs)
            if "tab" in (a.get("class") or "").split():
                tabs.append((a["id"], list(open_tags)))
            open_tags.append(tag)

        def handle_endtag(self, tag):
            assert open_tags.pop() == tag, f"feil avslutning </{tag}> på linje {self.getpos()[0]}"

    Tabs().feed(testpage.PAGE)
    assert open_tags == []
    assert len(tabs) == 6 and all(parents == ["html", "body"] for _id, parents in tabs)


def test_list_from_file_is_previewed_then_added(server, capsys):
    token = server.RequestHandlerClass.token
    _api(server, "/settings-save", {"clients": ["Solhaug AS"]})
    content = "Kundenr;Kundenavn\n1;Fjordlys Konsult AS\n2;Bane AS\n3;Oslo\n4;solhaug as\n5;Fjordlys Konsult AS\n".encode("cp1252")
    status, d = _post(server, "/list-read", content, {**_file_headers(token, "kunder.csv"), "X-List": "clients"})
    c = d["columns"][0]
    assert status == 200 and c["values"] == ["Fjordlys Konsult AS", "Bane AS"]
    assert c["risky"] == [{"text": "Oslo", "reason": "stedsnavn"}] and c["existing"] == 1 and c["duplicates"] == 1
    assert _api(server, "/settings-get")[1]["clients"] == ["Solhaug AS"]  # ingenting lagret ennå

    status, d = _api(server, "/list-add", {"list": "clients", "values": c["values"], "short_names": True})
    assert status == 200 and (d["names"], d["shorts"], d["skipped_shorts"]) == (2, 1, ["Bane"])
    assert _api(server, "/settings-get")[1]["clients"] == ["Solhaug AS", "Fjordlys Konsult AS", "Bane AS", "Fjordlys Konsult"]
    assert "Fjordlys" not in capsys.readouterr().out


def test_list_add_refuses_too_many_and_unknown_list(server):
    status, d = _api(server, "/list-add", {"list": "clients", "values": [f"Kunde {i}" for i in range(5001)]})
    assert status == 400 and "Grensen er 5000" in d["error"]
    assert _api(server, "/settings-get")[1]["clients"] == []
    assert _api(server, "/list-add", {"list": "patterns", "values": ["x"]})[0] == 400


def test_list_read_errors_and_whitelist_keeps_common_words(server):
    token = server.RequestHandlerClass.token
    status, d = _post(server, "/list-read", b"x", {**_file_headers(token, "gammel.xls"), "X-List": "clients"})
    assert status == 400 and ".xlsx" in d["error"]
    status, d = _post(server, "/list-read", b"Oslo\nBane\n", {**_file_headers(token, "ord.txt"), "X-List": "allow"})
    assert d["columns"][0]["values"] == ["Oslo", "Bane"] and d["columns"][0]["risky"] == []


def test_patterns_can_be_tried_without_saving(server):
    status, d = _api(server, "/patterns-test", {"patterns_text": "Sak | SAK-\\d+", "text": "Se SAK-12"})
    assert status == 200 and d["patterns"][0]["hits"] == ["SAK-12"]
    s = _api(server, "/settings-get")[1]
    assert s["patterns"] == [] and len(s["examples"]) >= 5


# ---------------------------------------------------------------- valg av funn som sladdes
def _redact_with_choice(srv, text, choice):
    token = srv.RequestHandlerClass.token
    headers = _file_headers(token, "notat.txt")
    if choice is not None:
        headers["X-Choice"] = quote(json.dumps(choice))
    req = urllib.request.Request(_url(srv, "/redact-file"), data=text.encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req) as r:
        report = json.loads(unquote(r.headers["X-Redaction-Report"]))
        return r.read().decode("utf-8"), report


def test_findings_carry_default_choice(server):
    status, result = _api(server, "/analyze-text", {"text": SENSITIVE + " Konfidensielt. Leverandør: Nordlys Data AS."})
    by_text = {f["text"]: f["redact"] for f in result["findings"]}
    assert by_text["14038540069"] is True and by_text["Kari Nordmann"] is True
    assert by_text["Nordlys Data AS"] is False  # firmanavn sladdes ikke som standard
    assert any(v is None for v in by_text.values())  # merket «Konfidensielt» kan ikke sladdes


def test_only_chosen_findings_are_redacted(server):
    text = "Kari Nordmann ringte. Kari Nordmann har tlf. 912 34 567. Leverandør: Nordlys Data AS."
    out, rep = _redact_with_choice(server, text, None)
    assert "Kari Nordmann" not in out and "Nordlys Data AS" in out and rep["kept"] == 0
    # Navnet skal stå (overalt), firmanavnet skal sladdes likevel. Kontrollen godtar det som står med vilje.
    out, rep = _redact_with_choice(server, text, {"skip": ["Kari Nordmann"], "add": ["Nordlys Data AS"]})
    assert out.count("Kari Nordmann") == 2 and "912 34 567" not in out and "Nordlys Data AS" not in out
    assert rep["kept"] == 1 and rep["residue"] == 0
    # Tekst som ikke er et funn, kan ikke legges til.
    out, _ = _redact_with_choice(server, text, {"skip": [], "add": ["ringte"]})
    assert "ringte" in out


def test_bad_choice_header_gives_clear_error(server):
    token = server.RequestHandlerClass.token
    headers = {**_file_headers(token, "notat.txt"), "X-Choice": "ikke-json"}
    status, result = _post(server, "/redact-file", SENSITIVE.encode(), headers)
    assert status == 400 and "Valget av funn" in result["error"]


def test_ai_keeps_unticked_values(server):
    _, d = _api(server, "/ai-encode", {"text": SENSITIVE, "skip": [], "keep": ["Kari Nordmann"]})
    assert "Kari Nordmann" in d["text"] and "14038540069" not in d["text"]
    _api(server, "/ai-clear")
