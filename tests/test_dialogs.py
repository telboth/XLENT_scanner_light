"""Mappevelgeren for testsiden: riktig kommando per plattform, uten å åpne noe."""
import subprocess

import pytest

import xlent_scanner_light.dialogs as d


class Done:
    def __init__(self, out):
        self.stdout = out


def _real():
    return d


def test_windows_uses_powershell(monkeypatch, tmp_path):
    m = _real()
    monkeypatch.setattr(m.sys, "platform", "win32")
    monkeypatch.setattr(m.shutil, "which", lambda n: "C:/feil.exe")
    ps = tmp_path / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    ps.parent.mkdir(parents=True)
    ps.touch()
    monkeypatch.setenv("SystemRoot", str(tmp_path))  # full sti, ikke oppslag i arbeidsmappen
    seen = {}

    def run(cmd, **kw):
        seen["cmd"] = cmd
        return Done("C:\\Users\\Kari\\Dokumenter\\Prosjekt Ø".encode("utf-8"))

    monkeypatch.setattr(m.subprocess, "run", run)
    assert m.choose_folder() == "C:\\Users\\Kari\\Dokumenter\\Prosjekt Ø"
    assert seen["cmd"][0] == str(ps) and "-STA" in seen["cmd"]
    assert "FolderBrowserDialog" in seen["cmd"][-1]


def test_cancel_returns_none(monkeypatch):
    m = _real()
    monkeypatch.setattr(m.sys, "platform", "darwin")
    monkeypatch.setattr(m.subprocess, "run", lambda cmd, **kw: Done(b""))
    assert m.choose_folder() is None


def test_mac_strips_trailing_slash(monkeypatch):
    m = _real()
    monkeypatch.setattr(m.sys, "platform", "darwin")
    monkeypatch.setattr(m.subprocess, "run", lambda cmd, **kw: Done(b"/Users/kari/Prosjekt/\n"))
    assert m.choose_folder() == "/Users/kari/Prosjekt"


def test_timeout_gives_readable_error(monkeypatch):
    m = _real()
    monkeypatch.setattr(m.sys, "platform", "darwin")

    def run(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(m.subprocess, "run", run)
    with pytest.raises(m.NoDialog, match="Skriv inn stien"):
        m.choose_folder()
