"""Høyreklikk: ett vindu om gangen, og filer og mapper som åpnes utenfra."""
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from xlent_scanner_light import app, desktop, instance, testpage
from xlent_scanner_light.instance import Instance

TEXT = "Kontaktperson: Kari Nordmann, tlf. 912 34 567."


@pytest.fixture()
def running(monkeypatch):
    monkeypatch.setattr(instance, "GATHER_SECONDS", 0.0)
    srv = testpage.serve(0, open_browser=False, save_dialog=lambda name: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    first = Instance()
    assert first.acquire()
    first.publish(srv.server_address[1], srv.RequestHandlerClass.token)
    yield srv
    first.close()
    srv.shutdown()
    srv.server_close()


def _post(srv, path, body=None, raw=False):
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json", "X-Token": srv.RequestHandlerClass.token})
    try:
        with urllib.request.urlopen(req) as r:
            data = r.read()
            return data if raw else json.loads(data)
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def test_second_start_hands_over_the_path_and_exits(running, tmp_path):
    shown = []
    running.RequestHandlerClass.show_window = staticmethod(lambda: shown.append(1))
    f = tmp_path / "møte notat.txt"
    f.write_text(TEXT, encoding="utf-8")
    code = "import sys; from xlent_scanner_light.app import main; sys.exit(main(sys.argv[1:]))"
    assert subprocess.run([sys.executable, "-c", code, str(f)], timeout=60).returncode == 0
    assert shown
    assert _post(running, "/pulse")["open"] == {"kind": "file", "name": "møte notat.txt"}
    assert _post(running, "/open-file", raw=True).decode() == TEXT
    assert "error" in _post(running, "/open-file")  # bare én gang, og aldri en sti siden velger
    assert _post(running, "/pulse")["open"] is None


def test_several_files_and_folders_are_scanned_together(running, tmp_path):
    for d in ("en", "to"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "a.txt").write_text(TEXT, encoding="utf-8")
    for p in (tmp_path / "en" / "a.txt", tmp_path / "to" / "a.txt", tmp_path / "to"):
        assert Instance().acquire_or_send({"paths": [str(p)]}) == "sent"
    assert _post(running, "/pulse")["open"] == {"kind": "scan"}
    end = time.monotonic() + 10
    while (job := _post(running, "/job-status"))["state"] == "running":
        assert time.monotonic() < end
        time.sleep(0.05)
    assert [f["file"] for f in job["result"]["files"]] == ["a.txt", "2/a.txt", "to/a.txt"]


def test_missing_file_gives_a_message(running, tmp_path):
    Instance().acquire_or_send({"paths": [str(tmp_path / "borte.txt")]})
    assert "Finner ikke" in _post(running, "/pulse")["open"]["error"]


def test_files_selected_together_are_gathered(monkeypatch, tmp_path):
    q = instance.OpenQueue()
    q.add([tmp_path / "a"])
    assert q.take() == []
    q.add([tmp_path / "b"])
    monkeypatch.setattr(instance, "GATHER_SECONDS", 0.0)
    assert len(q.take()) == 2 and q.take() == []


def test_quit(running):
    asked = []
    running.RequestHandlerClass.quit_app = staticmethod(lambda: asked.append(1))
    assert Instance().acquire_or_send({"quit": True}) == "sent"
    end = time.monotonic() + 5
    while not asked and time.monotonic() < end:
        time.sleep(0.01)
    assert asked


def test_quit_when_nothing_is_running():
    assert app.main(["--avslutt"]) == 0
    first = Instance()
    assert first.acquire()  # låsen er sluppet igjen
    first.close()


def test_hung_program_is_reported():
    first = Instance()
    assert first.acquire()
    try:
        assert Instance().acquire_or_send({}, timeout=0.3) == "failed"
    finally:
        first.close()


def test_started_with_windows_but_watch_is_off():
    pytest.importorskip("webview")
    assert app.main([desktop.MINIMIZED]) == 0


def test_instance_route_needs_token(running):
    running.RequestHandlerClass.token = "en annen"
    assert Instance().acquire_or_send({"paths": ["x"]}, timeout=0.3) == "failed"


def test_watch_routes(running, tmp_path, monkeypatch):
    from xlent_scanner_light import watch

    monkeypatch.setattr(watch, "POLL_SECONDS", 0.05)
    assert "error" in _post(running, "/watch-set", {"enabled": True, "folder": ""})
    d = _post(running, "/watch-set", {"enabled": True, "folder": str(tmp_path)})
    assert d["enabled"] and _post(running, "/pulse")["watch"]["enabled"]
    end = time.monotonic() + 10
    while not _post(running, "/watch-get")["ready"]:
        assert time.monotonic() < end
        time.sleep(0.02)
    (tmp_path / "ny.txt").write_text(TEXT, encoding="utf-8")
    while not (res := _post(running, "/watch-get")["results"]):
        assert time.monotonic() < end
        time.sleep(0.02)
    _post(running, "/watch-open", {"id": res[0]["id"]})
    assert _post(running, "/pulse")["open"] == {"kind": "file", "name": "ny.txt"}
    assert not _post(running, "/watch-set", {"enabled": False, "folder": str(tmp_path)})["enabled"]
