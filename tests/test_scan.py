"""Mappeskanning, ZIP, risikonivå, rapporter og sladding av mange filer."""
import csv
import io
import json
import zipfile
from pathlib import Path

import pytest

from xlent_scanner_light import report, risk
from xlent_scanner_light.extract import extract_text
from xlent_scanner_light.scan import Scanner, find_all, main, redact_batch, scan_path
from xlent_scanner_light.settings import DEFAULT_IGNORE, Settings, save_settings

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "testdata" / "dokumenter"
SENSITIVE = "Kontaktperson: Kari Nordmann, tlf. 912 34 567, fødselsnummer 14038540069."


@pytest.fixture()
def folder(tmp_path):
    d = tmp_path / "prosjekt"
    (d / "under").mkdir(parents=True)
    (d / "Arkiv").mkdir()
    (d / "a.txt").write_text(SENSITIVE, encoding="utf-8")
    (d / "tom.txt").write_text("Møtet handlet om budsjett og fremdrift.", encoding="utf-8")
    (d / "under" / "b.md").write_text("Send til ola@example.org", encoding="utf-8")
    (d / "Arkiv" / "c.txt").write_text(SENSITIVE, encoding="utf-8")
    (d / "bilde.png").write_bytes(b"\x89PNG")
    (d / "~$a.docx").write_bytes(b"lock")
    with zipfile.ZipFile(d / "pakke.zip", "w") as zf:
        zf.writestr("inni/d.txt", SENSITIVE)
        zf.writestr("inni/e.exe", b"MZ")
    return d


def test_risk_levels():
    assert risk.severity("fodselsnummer_no") == "svart"
    assert risk.severity("fodselsnummer_no", "possible") == "rød"
    assert risk.severity("person_name", "possible") == "gul"
    assert risk.severity("ukjent") == "gul"
    assert risk.overall([]) == "grønn" and risk.overall(["gul", "svart", "rød"]) == "svart"


def test_find_all_applies_allow_and_deny():
    doc = extract_text("Kontaktperson: Kari Nordmann. Hun jobber med Prosjekt Falk. Ring 912 34 567.")
    plain = {f.text for f in find_all(doc)}
    assert "Kari Nordmann" in plain
    s = Settings(allow=["kari nordmann"], deny=["Prosjekt Falk"])
    found = {(f.category, f.text) for f in find_all(doc, s)}
    assert ("blacklist", "Prosjekt Falk") in found
    assert not any(t == "Kari Nordmann" for _, t in found)


def test_folder_scan(folder):
    batch = scan_path(folder, Settings(ignore=["~$*", "Arkiv"]))
    rels = {f.rel: f for f in batch.files}
    assert set(rels) == {"a.txt", "tom.txt", "under/b.md", "pakke.zip/inni/d.txt"}
    assert rels["a.txt"].risk == "svart" and rels["tom.txt"].risk == "grønn"
    assert rels["under/b.md"].risk == "gul"
    skipped = {s.rel: s.reason for s in batch.skipped}
    assert "Arkiv/" in skipped and "~$a.docx" in skipped
    assert "bilde.png" in skipped and "pakke.zip/inni/e.exe" in skipped
    assert batch.risk == "svart" and batch.risk_counts()["svart"] == 2


def test_not_recursive(folder):
    batch = scan_path(folder, Settings(), recursive=False)
    assert "under/b.md" not in {f.rel for f in batch.files}


def test_zip_temp_dirs_are_removed(folder):
    with Scanner() as s:
        batch = s.scan(folder / "pakke.zip")
        tmp = Path(batch.files[0].path)
        assert tmp.exists() and batch.files[0].rel == "pakke.zip/inni/d.txt"
    assert not tmp.exists()


def test_zip_slip_is_refused(tmp_path):
    z = tmp_path / "ond.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../../utenfor.txt", SENSITIVE)
    batch = scan_path(z)
    assert batch.files == []
    assert any("Usikker sti" in s.reason for s in batch.skipped)
    assert not (tmp_path.parent / "utenfor.txt").exists()


def test_broken_file_does_not_stop_scan(tmp_path):
    (tmp_path / "ødelagt.docx").write_bytes(b"ikke en docx")
    (tmp_path / "ok.txt").write_text(SENSITIVE, encoding="utf-8")
    batch = scan_path(tmp_path)
    bad = next(f for f in batch.files if f.rel == "ødelagt.docx")
    assert bad.status == "error" and bad.risk == "gul"
    assert next(f for f in batch.files if f.rel == "ok.txt").risk == "svart"


def test_testdata_folder():
    batch = scan_path(DOCS)
    assert len(batch.files) == 69
    assert all(f.status == "ok" for f in batch.files)
    # 41 og 44 er rene tekster (se testdata/README.md); de har høyst mulige funn.
    assert all(f.risk != "grønn" for f in batch.files if not f.rel.startswith(("41_", "44_")))


def test_cancel(folder):
    with Scanner() as s:
        batch = s.scan(folder, cancel=lambda: True)
    assert batch.cancelled and batch.files == []


def test_report_masks_values(folder):
    batch = scan_path(folder)
    for fmt in ("html", "csv", "json"):
        out = report.render(batch, fmt)
        assert "14038540069" not in out and "Kari Nordmann" not in out and "912 34 567" not in out
        assert str(folder) not in out  # full sti står ikke i rapporten
    data = json.loads(report.render(batch, "json"))
    assert data["risk"] == "svart" and data["values_included"] is False
    full = report.render(batch, "json", include_values=True)
    assert "14038540069" in full


def test_mask():
    assert report.mask("Kari Nordmann") == "K*** No******"
    assert report.mask("ola") == "***"


def test_csv_is_excel_friendly_and_safe(tmp_path):
    (tmp_path / "x.txt").write_text("Prosjekt: =HYPERLINK", encoding="utf-8")
    batch = scan_path(tmp_path, Settings(deny=["=HYPERLINK"]))
    # svartelisten krever hele ord; "=" er ikke et ordtegn, så treffet blir "HYPERLINK"
    text = report.render(batch, "csv", include_values=True)
    assert text.startswith("\ufeffFil;Risiko")
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
    assert all(not c.startswith("=") for r in rows for c in r)


def test_html_escapes():
    # Windows tillater ikke < og > i filnavn, så resultatet bygges direkte.
    from xlent_scanner_light.scan import BatchResult, FileResult

    batch = BatchResult("<b>mappe</b>", files=[FileResult("x", "<script>.txt", error="<i>feil</i>", status="error")])
    out = report.render(batch, "html")
    assert "<script>" not in out and "&lt;script&gt;.txt" in out and "<i>" not in out


def test_redact_batch(folder, tmp_path):
    out = tmp_path / "ut"
    with Scanner(Settings(ignore=[*DEFAULT_IGNORE, "Arkiv"])) as s:
        batch = s.scan(folder)
        outcomes = redact_batch(batch, out)
    assert all(o.ok for o in outcomes), [(o.rel, o.message) for o in outcomes]
    a = (out / "a_sladdet.txt").read_text(encoding="utf-8")
    assert "14038540069" not in a and "Kari Nordmann" not in a and "[FØDSELSNUMMER]" in a
    d = (out / "pakke_zip" / "inni" / "d_sladdet.txt").read_text(encoding="utf-8")
    assert "912 34 567" not in d
    assert (out / "under" / "b_sladdet.md").exists()


def test_cli(folder, tmp_path, capsys):
    save_settings(Settings(ignore=["Arkiv", "~$*"]))
    rep = tmp_path / "r.html"
    assert main([str(folder), "--rapport", str(rep), "--sladd-til", str(tmp_path / "ut")]) == 0
    out = capsys.readouterr().out
    assert "a.txt" in out and "Arkiv/" in out and rep.exists()
    assert (tmp_path / "ut" / "a_sladdet.txt").exists()
    assert main([]) == 2 and main([str(folder), "--ukjent"]) == 2


def test_default_redact_dir_and_rescan_skips_copies(folder, tmp_path):
    from xlent_scanner_light.scan import REDACTED_DIR, default_redact_dir

    batch = Scanner(Settings()).scan(folder)
    out = default_redact_dir(batch)
    assert out == folder.resolve() / REDACTED_DIR and not out.exists()  # lages først ved lagring
    first = redact_batch(batch, out)
    assert any(o.ok for o in first)
    # Ny skanning av samme mappe hopper over kopiene.
    again = Scanner(Settings()).scan(folder)
    assert not any(f.rel.startswith(REDACTED_DIR + "/") for f in again.files)
    assert any(s.rel == REDACTED_DIR + "/" for s in again.skipped)
    assert len(again.files) == len(batch.files)
    # Eksisterende kopier overskrives ikke: andre runde får « (2)».
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    redact_batch(again, out)
    for p, data in before.items():
        assert p.read_bytes() == data
    assert any(p.stem.endswith(" (2)") for p in out.rglob("*_sladdet (2).*"))


def test_default_redact_dir_for_zip(tmp_path):
    from xlent_scanner_light.scan import default_redact_dir

    z = tmp_path / "arkiv.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.txt", "hei")
    with Scanner(Settings()) as sc:
        batch = sc.scan(z)
    assert default_redact_dir(batch) == tmp_path.resolve() / "arkiv_redacted"


def test_redact_batch_can_be_cancelled(folder, tmp_path):
    batch = Scanner(Settings()).scan(folder)
    calls = []
    out = redact_batch(batch, tmp_path / "ut", cancel=lambda: len(calls) >= 2,
                       progress=lambda d, t, c: calls.append(d))
    assert len(out) == 2 < len(batch.files)  # stopper mellom to filer
    for o in out:
        assert not o.ok or Path(o.output).is_file()  # det som er laget, er komplett
