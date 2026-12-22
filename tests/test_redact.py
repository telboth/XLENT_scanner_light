"""Sladding: funn fjernes fra kopien, originalen er urørt, og PDF-tekst er borte fra filen."""
import hashlib
import json
import re
import zlib
from pathlib import Path

import pytest

from xlent_scanner_light.business import SHOW_ONLY
from xlent_scanner_light.extract import extract
from xlent_scanner_light.redact import Target, default_output, redact

ROOT = Path(__file__).resolve().parents[1]
DOCS = sorted((ROOT / "testdata" / "fasit").glob("*.json"))


def _fasit(fp):
    return json.loads(fp.read_text(encoding="utf-8"))


@pytest.mark.parametrize("fp", DOCS, ids=lambda p: p.stem)
def test_required_findings_are_gone_and_original_untouched(fp, tmp_path):
    fasit = _fasit(fp)
    src = ROOT / "testdata" / fasit["document"]
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    out = tmp_path / ("sladdet" + src.suffix)
    rep = redact(src, out)
    assert rep.ok, rep.residue
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before
    text = extract(out).text
    for item in fasit["findings"]:
        # Firmanavn sladdes bare når brukeren har valgt det.
        if item["required"] and item["category"] not in {"company", *SHOW_ONLY} and "known_gap" not in item:
            assert item["text"] not in text, item


def _pdf_streams(path: Path) -> bytes:
    data = path.read_bytes()
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            out.append(zlib.decompress(m.group(1)))
        except zlib.error:
            out.append(m.group(1))
    return data + b"\n".join(out)


def test_pdf_text_is_removed_from_file_not_just_covered(tmp_path):
    src = ROOT / "testdata" / "dokumenter" / "03_avtale_sv_en.pdf"
    out = tmp_path / "s.pdf"
    redact(src, out)
    blob = _pdf_streams(out)
    for secret in (b"850614", b"910302", b"4111", b"akesson", b"9990 0000"):
        assert secret not in blob, secret


def test_pdf_keeps_unaffected_text_searchable(tmp_path):
    src = ROOT / "testdata" / "dokumenter" / "03_avtale_sv_en.pdf"
    out = tmp_path / "s.pdf"
    redact(src, out)
    assert "Uppsala" in extract(out).text


def test_docx_metadata_cleared(tmp_path):
    from docx import Document

    src = tmp_path / "a.docx"
    d = Document()
    d.core_properties.author = "Kari Nordmann"
    d.add_paragraph("Kontaktperson: Kari Nordmann, tlf. 912 34 567")
    d.save(src)
    out = tmp_path / "b.docx"
    rep = redact(src, out)
    assert rep.ok
    d2 = Document(out)
    assert d2.core_properties.author == ""
    assert "[TELEFON]" in d2.paragraphs[0].text and "Kari" not in d2.paragraphs[0].text


def test_finding_split_across_runs(tmp_path):
    from docx import Document

    src = tmp_path / "a.docx"
    d = Document()
    p = d.add_paragraph("Ring ")
    p.add_run("912 34")
    p.add_run(" 567").bold = True
    d.save(src)
    out = tmp_path / "b.docx"
    rep = redact(src, out)
    assert rep.ok
    assert "912" not in Document(out).paragraphs[0].text


def test_whole_words_only(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("Liv Strand skrev om strandsoner.", encoding="utf-8")
    out = tmp_path / "b.txt"
    redact(src, out, targets=[Target("Strand", "person_name")])
    assert out.read_text(encoding="utf-8") == "Liv [NAVN] skrev om strandsoner."


def test_eml_attachments_are_dropped(tmp_path):
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["From"] = "Kari Nordmann <kari@example.org>"
    msg["Subject"] = "Hei"
    msg.set_content("Ring meg på 912 34 567.")
    msg.add_attachment(b"hemmelig", maintype="application", subtype="octet-stream", filename="vedlegg.bin")
    src = tmp_path / "a.eml"
    src.write_bytes(bytes(msg))
    out = tmp_path / "b.eml"
    rep = redact(src, out)
    assert rep.ok
    assert b"vedlegg.bin" not in out.read_bytes()
    assert any("Vedlegg" in w for w in rep.warnings)


def test_refuses_to_overwrite_original(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        redact(src, src)
    assert default_output(src).name == "a_sladdet.txt"


def test_names_in_genitive_are_redacted(tmp_path):
    src, out = tmp_path / "a.txt", tmp_path / "b.txt"
    src.write_text("Kari Hansen kom. Kari Hansens rapport og Ola Nordmanns team. Emily Carter's plan.", encoding="utf-8")
    assert redact(src, out).ok
    assert out.read_text(encoding="utf-8") == "[NAVN] kom. [NAVN]s rapport og [NAVN]s team. [NAVN]'s plan."
