"""Mappevakt: hva som skannes og når, varsler uten innhold, og sladdede kopier."""
import json
import os
import shutil
import time
import zipfile
from pathlib import Path

import pytest

from xlent_scanner_light import watch
from xlent_scanner_light.scan import REDACTED_MARKER
from xlent_scanner_light.watch import FolderWatch, WatchConfig, WatchError, WatchRun

SENSITIVE = "Kontaktperson: Kari Nordmann, fødselsnummer 14038540069."
DOCS = Path(__file__).resolve().parents[1] / "testdata" / "dokumenter"


@pytest.fixture()
def folder(tmp_path):
    d = tmp_path / "Innboks"
    d.mkdir()
    return d


def _run(folder, saved=None, **kw):
    run = WatchRun(WatchConfig(folder=str(folder), enabled=True, **kw), saved)
    run.round()
    return run


def _write(path, text=SENSITIVE):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _rounds(run, n=2):
    return [r for _ in range(n) for r in run.round()]


def test_existing_files_are_left_alone_until_changed(folder):
    f = _write(folder / "gammel.txt", "Ingenting her.")
    run = _run(folder)
    assert _rounds(run, 3) == [] and run.results == []
    _write(f)
    assert [r["file"] for r in _rounds(run)] == ["gammel.txt"]


def test_new_file_is_scanned_once_and_only_when_it_has_settled(folder):
    run = _run(folder)
    f = _write(folder / "ny.txt", "Første del. ")
    assert run.round() == []  # nettopp sett
    _write(f)  # fortsatt under skriving
    assert run.round() == []
    news = run.round()
    assert [(r["file"], r["risk"]) for r in news] == [("ny.txt", "svart")]
    assert _rounds(run, 3) == []
    assert "14038540069" not in json.dumps(run.results) and "Nordmann" not in json.dumps(run.results)


def test_same_content_saved_again_is_not_scanned_again(folder, monkeypatch):
    run = _run(folder)
    f = _write(folder / "a.txt")
    _rounds(run)
    first = run.results[0]["id"]
    os.utime(f, (time.time() + 10, time.time() + 10))
    _rounds(run, 3)
    assert run.results[0]["id"] == first and not run.pending


def test_changed_file_updates_the_row_but_alerts_only_when_the_result_differs(folder):
    run = _run(folder)
    f = _write(folder / "a.txt")
    _rounds(run)
    _write(f, SENSITIVE + " Mer vanlig tekst.")
    assert _rounds(run, 3) == []
    _write(f, "Bare vanlig tekst nå.")
    assert [r["risk"] for r in _rounds(run, 3)] == ["grønn"]
    assert len(run.results) == 1


def test_word_style_save_and_temp_files(folder):
    run = _run(folder)
    _write(folder / "~$notat.txt")
    _write(folder / ".skjult.txt")
    _write(folder / "nedlasting.pdf.crdownload")
    _write(folder / "tom.txt", "")
    tmp = _write(folder / "~WRD0001.tmp")
    tmp.replace(folder / "notat.txt")  # Word skriver en midlertidig fil og bytter navn
    assert [r["file"] for r in _rounds(run, 3)] == ["notat.txt"]
    assert run.pending["tom.txt"].reason == watch.WAIT_EMPTY


def test_rename_is_not_a_new_document_but_a_copy_is(folder):
    old = _write(folder / "gammel.txt", SENSITIVE)
    run = _run(folder)
    old.rename(folder / "nytt navn.txt")
    assert _rounds(run, 3) == []
    shutil.copy2(folder / "nytt navn.txt", folder / "kopi.txt")
    assert [r["file"] for r in _rounds(run, 3)] == ["kopi.txt"]


def test_subfolders_ignore_rules_and_symlinks(folder, tmp_path):
    run = _run(folder)
    _write(folder / "under" / "a.txt")
    _write(folder / "node_modules" / "b.txt")
    outside = _write(tmp_path / "utenfor" / "c.txt")
    try:
        (folder / "lenke").symlink_to(outside.parent, target_is_directory=True)
    except OSError:
        pass  # Windows krever utviklermodus for symbolske lenker
    assert [r["file"] for r in _rounds(run, 3)] == ["under/a.txt"]
    flat = _run(folder, recursive=False)
    _write(folder / "under" / "d.txt")
    assert _rounds(flat, 3) == []


def test_cloud_only_file_is_never_opened(folder, monkeypatch):
    cloud = {"sky.txt"}
    real = watch._meta

    def meta(st):
        m = real(st)
        return watch.Meta(m.key, m.stamp, bool(cloud))

    monkeypatch.setattr(watch, "_meta", meta)
    monkeypatch.setattr(watch.shutil, "copyfile", lambda *a: pytest.fail("filen ble åpnet"))
    run = _run(folder)
    _write(folder / "sky.txt")
    assert _rounds(run, 3) == []
    assert run.pending["sky.txt"].reason == watch.WAIT_CLOUD
    monkeypatch.undo()  # filen er lastet ned
    assert [r["file"] for r in _rounds(run)] == ["sky.txt"]


def test_cloud_attributes():
    class St:
        st_file_attributes = 0x400000 | 0x20

    assert watch._is_cloud(St()) is True
    St.st_file_attributes = 0x20
    assert watch._is_cloud(St()) is False


def test_locked_file_waits(folder, monkeypatch):
    run = _run(folder)
    _write(folder / "a.txt")
    real = shutil.copyfile

    def locked(*a):
        raise PermissionError

    monkeypatch.setattr(watch.shutil, "copyfile", locked)
    assert _rounds(run, 3) == []
    assert run.pending["a.txt"].reason == watch.WAIT_LOCKED
    monkeypatch.setattr(watch.shutil, "copyfile", real)
    assert len(run.round()) == 1


def test_missing_folder_is_reported_and_recovers(folder):
    _write(folder / "gammel.txt")
    run = _run(folder)
    away = folder.with_name("Borte")
    folder.rename(away)
    assert run.round() == [] and "Får ikke lest mappen" in run.error
    away.rename(folder)
    assert _rounds(run, 3) == [] and run.error == ""


def test_files_saved_while_the_program_was_closed(folder):
    _write(folder / "gammel.txt")
    os.utime(folder / "gammel.txt", (1, 1))
    time.sleep(0.05)
    run = _run(folder)
    saved = json.loads(json.dumps(run.dump()))
    time.sleep(0.05)
    _write(folder / "ny.txt")
    again = _run(folder, saved)
    assert [r["file"] for r in _rounds(again, 3)] == ["ny.txt"]


def test_include_existing(folder):
    _write(folder / "gammel.txt")
    run = _run(folder)
    assert run.include_existing() == 1
    assert [r["file"] for r in _rounds(run, 3)] == ["gammel.txt"]


def test_zip_and_unreadable_files(folder):
    run = _run(folder)
    with zipfile.ZipFile(folder / "a.zip", "w") as zf:
        zf.writestr("inni.txt", SENSITIVE)
        zf.writestr("bilde.png", b"x")
    (folder / "ødelagt.docx").write_bytes(b"ikke en docx")
    news = {r["file"]: r for r in _rounds(run, 3)}
    assert news["a.zip"]["risk"] == "svart" and "1 filer" in news["a.zip"]["error"]
    assert news["ødelagt.docx"]["status"] == "error"


# ------------------------------------------------------------------ sladdede kopier
def test_redacted_copy_is_made_and_not_watched(folder):
    run = _run(folder, redact=True)
    src = _write(folder / "under" / "a.txt")
    news = _rounds(run, 5)
    copy = folder / "redacted" / "under" / "a_sladdet.txt"
    assert [r["file"] for r in news] == ["under/a.txt"]
    assert news[0]["copy"]["ok"] and news[0]["copy"]["path"] == str(copy)
    assert "14038540069" not in copy.read_text(encoding="utf-8") and "Kari" not in copy.read_text(encoding="utf-8")
    assert src.read_text(encoding="utf-8") == SENSITIVE
    assert not list(folder.rglob("*.del"))


def test_changed_original_replaces_the_copy(folder):
    run = _run(folder, redact=True)
    f = _write(folder / "a.txt")
    _rounds(run)
    _write(f, "Ny versjon. " + SENSITIVE)
    _rounds(run, 3)
    copies = [c for c in (folder / "redacted").iterdir() if c.name != REDACTED_MARKER]
    assert [c.name for c in copies] == ["a_sladdet.txt"]
    assert copies[0].read_text(encoding="utf-8").startswith("Ny versjon.")


def test_copy_edited_by_the_user_is_never_overwritten(folder):
    run = _run(folder, redact=True)
    f = _write(folder / "a.txt")
    _rounds(run)
    out = folder / "redacted"
    _write(out / "a_sladdet.txt", "Mine egne rettelser")
    _write(f, "Ny versjon. " + SENSITIVE)
    _rounds(run, 3)
    assert (out / "a_sladdet.txt").read_text(encoding="utf-8") == "Mine egne rettelser"
    assert (out / "a_sladdet (2).txt").read_text(encoding="utf-8").startswith("Ny versjon.")
    assert "utdatert" in run.results[0]["copy"]["message"]


def test_foreign_file_with_the_same_name_is_kept(folder):
    _write(folder / "redacted" / "a_sladdet.txt", "Laget for hånd")
    run = _run(folder, redact=True)
    _write(folder / "a.txt")
    _rounds(run)
    assert (folder / "redacted" / "a_sladdet.txt").read_text(encoding="utf-8") == "Laget for hånd"
    assert run.results[0]["copy"]["path"].endswith("a_sladdet (2).txt")


def test_unreadable_file_gets_no_copy_and_the_outdated_one_is_removed(folder):
    run = _run(folder, redact=True)
    f = folder / "a.docx"
    shutil.copyfile(DOCS / "01_moetereferat_nb.docx", f)
    _rounds(run)
    copy = folder / "redacted" / "a_sladdet.docx"
    assert copy.exists()
    f.write_bytes(b"ikke en docx lenger")
    news = _rounds(run, 3)
    assert news[0]["copy"]["ok"] is False and not copy.exists()


def test_scanned_pdf_gets_no_copy(folder):
    from reportlab.pdfgen import canvas

    run = _run(folder, redact=True)
    c = canvas.Canvas(str(folder / "skannet.pdf"))
    c.rect(10, 10, 100, 100, fill=1)
    c.save()
    news = _rounds(run, 3)
    assert news[0]["status"] == "not_checked" and news[0]["copy"]["ok"] is False
    assert not (folder / "redacted" / "skannet_sladdet.pdf").exists()


def test_copy_that_cannot_be_written_is_retried(folder, monkeypatch):
    run = _run(folder, redact=True)
    _write(folder / "a.txt")
    monkeypatch.setattr(watch.os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError()))
    news = _rounds(run, 2)
    assert news[0]["copy"]["ok"] is False and run.pending["a.txt"].reason == watch.WAIT_COPY
    monkeypatch.undo()
    assert run.round() == []  # venter litt før neste forsøk
    run.pending["a.txt"].not_before = 0
    assert run.round()[0]["copy"]["ok"] is True and not run.pending


def test_copies_survive_restart(folder):
    run = _run(folder, redact=True)
    f = _write(folder / "a.txt")
    _rounds(run)
    again = _run(folder, json.loads(json.dumps(run.dump())), redact=True)
    _write(f, "Ny versjon. " + SENSITIVE)
    _rounds(again, 3)
    assert [c.name for c in (folder / "redacted").iterdir() if c.name != REDACTED_MARKER] == ["a_sladdet.txt"]


def test_old_copy_folder_stays_excluded_when_another_is_chosen(folder, tmp_path):
    run = _run(folder, redact=True)
    _write(folder / "a.txt")
    _rounds(run)
    run.update_config(WatchConfig(folder=str(folder), enabled=True, redact=True, copy_folder=str(tmp_path / "Ut")))
    assert _rounds(run, 3) == []


def test_unredactable_findings_are_mentioned(folder):
    run = _run(folder, redact=True)
    _write(folder / "a.txt", "KONFIDENSIELT\n" + SENSITIVE)
    _rounds(run)
    assert "ikke sladdet" in run.results[0]["copy"]["message"]


# ------------------------------------------------------------------ oppsett og varsler
def test_validation(folder, tmp_path):
    for cfg in (WatchConfig(), WatchConfig(folder=str(tmp_path / "finnes ikke")),
                WatchConfig(folder=str(folder), redact=True, copy_folder=str(folder)),
                WatchConfig(folder=str(folder), redact=True, copy_folder=str(tmp_path)),
                WatchConfig(folder=str(folder), redact=True, copy_folder="relativ")):
        with pytest.raises(WatchError):
            cfg.validate()
    WatchConfig(folder=str(folder), redact=True).validate()


def _wait(check, seconds=10):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "tidsavbrudd"
        time.sleep(0.02)


def test_whole_watch_notifies_without_content_and_resumes(folder, monkeypatch):
    monkeypatch.setattr(watch, "POLL_SECONDS", 0.05)
    sent = []
    w = FolderWatch(notifier=lambda *a: sent.append(a))
    w.configure(WatchConfig(folder=str(folder), enabled=True))
    _wait(lambda: w.status()["ready"])
    _write(folder / "Oppsigelse Kari Nordmann.txt")
    _wait(lambda: sent)
    assert "svart" in sent[0][1] and "Nordmann" not in " ".join(sent[0]) and w.unseen == 1
    w.close()
    assert "14038540069" not in w.state_path().read_text(encoding="utf-8")

    again = FolderWatch()
    again.resume()
    assert again.enabled and again.cfg.folder == str(folder)
    again.configure(WatchConfig(folder=str(folder), enabled=False))
    assert not again.enabled
    third = FolderWatch()
    third.resume()
    assert not third.enabled


def test_low_level_does_not_notify(folder):
    sent = []
    w = FolderWatch(notifier=lambda *a: sent.append(a))
    run = WatchRun(WatchConfig(folder=str(folder), enabled=True))
    base = {"id": 1, "status": "ok", "copy": None}
    w._notify(run, [{**base, "risk": "gul"}])
    assert not sent
    run.cfg.notify = "gul"
    w._notify(run, [{**base, "risk": "gul"}])
    assert len(sent) == 1


def test_folder_scan_skips_watch_copies(tmp_path):
    from xlent_scanner_light.scan import Scanner
    from xlent_scanner_light.settings import Settings

    folder = tmp_path / "vakt"
    _write(folder / "a.txt", "Ring Kari Hansen på 912 34 567.")
    # Kopimappen fra mappevakten har samme navn og merke som «Sladd alle».
    out = folder / "redacted"
    out.mkdir()
    watch.mark_redacted_dir(out)
    _write(out / "a_sladdet.txt", "Ring [NAVN] på [TELEFON].")
    batch = Scanner(Settings()).scan(folder)
    assert [f.rel for f in batch.files] == ["a.txt"]
