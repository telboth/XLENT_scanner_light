"""Varsel om ny versjon (update.py), med en oppdiktet releaseliste. Ingen nettverkskall."""
from __future__ import annotations

import json
import threading
import urllib.request

import pytest

from xlent_scanner_light import testpage, update
from xlent_scanner_light.settings import Settings, load_settings, save_settings

PAGE = update.RELEASE_PAGE


def rel(tag, draft=False, body="", url=None):
    return {"tag_name": tag, "draft": draft, "prerelease": True, "body": body, "html_url": url or PAGE + tag}


def test_version_numbers_compare_as_numbers():
    assert update.parse_version("v0.10.0") > update.parse_version("v0.9.3")
    assert update.parse_version("1.2") is None and update.parse_version("v0.8.0-beta") is None


def test_newest_skips_drafts_older_and_foreign_links():
    releases = [
        rel("v0.9.0"), rel("v0.10.0"), rel("v0.11.0", draft=True), rel("v0.7.0"),
        rel("v0.12.0", url="https://example.com/evil"), rel("v0.13.0", url=PAGE + "v0.13.0/../../x"),
        {"tag_name": None}, "rubbish",
    ]
    u = update.newest(releases, "0.8.0")
    assert u.to_dict() == {"version": "0.10.0", "url": PAGE + "v0.10.0", "important": False}
    assert update.newest(releases, "0.10.0") is None
    assert update.newest({"message": "API rate limit exceeded"}, "0.8.0") is None


def test_important_if_any_newer_release_is_marked():
    releases = [rel("v0.9.0", body="Retter lekkasje.\n" + update.IMPORTANT_MARK), rel("v0.10.0")]
    assert update.newest(releases, "0.8.0").important is True
    assert update.newest(releases, "0.9.0").important is False


def test_checks_at_most_once_a_day_and_is_silent_when_offline():
    calls = []

    def fetch():
        calls.append(1)
        return [rel("v9.0.0", body="<script>alert(1)</script>")]

    first = update.check(now=1000, fetch=fetch, current="0.8.0")
    assert first["update"]["version"] == "9.0.0" and len(calls) == 1
    again = update.check(now=1000 + 3600, fetch=fetch, current="0.8.0")
    assert again == {"checked": False, "update": first["update"], "error": False} and len(calls) == 1
    # Ingen fritekst fra svaret lagres.
    assert "script" not in (update.app_data_dir() / update.STATE_FILE).read_text(encoding="utf-8")

    def offline():
        raise OSError("no network")

    later = update.check(now=1000 + update.INTERVAL + 1, fetch=offline, current="0.8.0")
    assert later == {"checked": True, "update": None, "error": True}
    assert update.check(now=1000 + update.INTERVAL + 2, fetch=fetch, current="0.8.0")["checked"] is False
    assert update.check(force=True, now=1000 + update.INTERVAL + 3, fetch=fetch, current="0.8.0")["checked"] is True


def test_only_release_pages_of_this_repo_can_be_opened():
    assert update.is_release_page(PAGE + "v0.9.0")
    for bad in ("https://example.com", PAGE + "v0.9.0?x", PAGE + "evil", "javascript:alert(1)", PAGE):
        assert not update.is_release_page(bad)


def test_setting_is_on_by_default_and_kept_when_importing_shared_settings():
    assert Settings().check_updates is True
    s = Settings.from_dict({"check_updates": False})
    assert s.to_dict()["check_updates"] is False
    from xlent_scanner_light.settings import merge
    assert merge(s, Settings()).check_updates is False


@pytest.fixture
def server(monkeypatch):
    srv = testpage.serve(0, open_browser=False)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(srv, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", data=json.dumps(body).encode(),
                                 headers={"X-Token": srv.RequestHandlerClass.token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read()) | {"status": e.code}


def test_server_checks_respects_the_setting_and_opens_only_release_pages(server, monkeypatch):
    server.RequestHandlerClass.update_fetch = staticmethod(lambda: [rel("v99.0.0")])
    opened = []
    monkeypatch.setattr(testpage.webbrowser, "open", opened.append)
    d = call(server, "/update-check", {})
    assert d["update"]["version"] == "99.0.0"
    s = load_settings()
    s.check_updates = False
    save_settings(s)
    assert call(server, "/update-check", {}) == {"off": True, "update": None}
    assert call(server, "/update-check", {"force": True})["update"]["version"] == "99.0.0"
    assert call(server, "/update-open", {"url": PAGE + "v99.0.0"}) == {}
    assert "error" in call(server, "/update-open", {"url": "https://example.com/"})
    assert opened == [PAGE + "v99.0.0"]
