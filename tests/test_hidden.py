"""Skjult informasjon: funnet av skanningen og borte fra kopien, kontrollert i selve filen.

Oppdiktede verdier. Kopien åpnes med tools/measure_hidden.py, ikke med programmets egen lesing.
"""
from __future__ import annotations

import io
import json
import re
import runpy
import zipfile
from pathlib import Path

import pytest

from xlent_scanner_light import ooxml
from xlent_scanner_light.extract import extract
from xlent_scanner_light.match import Target, replace_all, safe_name
from xlent_scanner_light.pseudonym import document_text
from xlent_scanner_light.redact import redact
from xlent_scanner_light.scan import Scanner, find_all, redact_batch

ROOT = Path(__file__).resolve().parents[1]
MEASURE = runpy.run_path(str(ROOT / "tools" / "measure_hidden.py"))
leaks, raw_texts = MEASURE["leaks"], MEASURE["raw_texts"]
FASIT = [fp for fp in sorted((ROOT / "testdata" / "fasit").glob("*.json")) if "hidden" in json.loads(fp.read_text(encoding="utf-8"))]
KARI = Target("Kari Lunde", "person_name")


def _patch(path: Path, changes: dict) -> None:
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    for name, change in changes.items():
        parts[name] = change(parts[name].decode("utf-8")).encode("utf-8") if callable(change) else change
    with zipfile.ZipFile(path, "w") as z:
        for n, d in parts.items():
            z.writestr(n, d)


@pytest.mark.parametrize("fp", FASIT, ids=lambda p: p.stem)
def test_skjult_informasjon_er_borte_fra_kopien(fp, tmp_path):
    fasit = json.loads(fp.read_text(encoding="utf-8"))
    src = ROOT / "testdata" / fasit["document"]
    values = {**fasit["hidden"], **fasit["raw_absent"]}
    assert leaks(src, values) == values  # testfilen inneholder faktisk det vi leter etter
    found = {f.text for f in find_all(extract(src))}
    assert set(fasit["hidden"].values()) <= found
    out = tmp_path / f"ut{src.suffix}"
    rep = redact(src, out)
    assert rep.ok, rep.residue_where
    assert leaks(out, values) == {}


def test_kopien_kan_apnes_og_resten_star(tmp_path):
    from docx import Document
    from openpyxl import load_workbook
    from pptx import Presentation

    docs = ROOT / "testdata" / "dokumenter"
    redact(docs / "53_skjult_notat_nb.docx", tmp_path / "a.docx")
    d = Document(tmp_path / "a.docx")
    text = extract(tmp_path / "a.docx").text
    assert "Leveransen følger planen" in text and "Testingen starter i uke 9." in text
    assert len(d.inline_shapes) == 1
    assert [c.text for c in d.comments] == ["Kan du sjekke dette med [NAVN] først?"]
    redact(docs / "54_skjult_regneark_nb.xlsx", tmp_path / "b.xlsx")
    wb = load_workbook(tmp_path / "b.xlsx")
    assert wb.sheetnames == ["Oversikt", "Skjult", "NAVN"]
    assert wb["Skjult"].sheet_state == "hidden"
    assert wb["Oversikt"]["B6"].value == "='NAVN'!B2"
    assert wb["Oversikt"]["B5"].value == '=IF(B2>0,"Ansvarlig: [NAVN]","")'
    redact(docs / "55_skjult_presentasjon_nb.pptx", tmp_path / "c.pptx")
    prs = Presentation(tmp_path / "c.pptx")
    chart = next(s for s in prs.slides[0].shapes if s.has_chart).chart
    assert list(chart.plots[0].categories) == ["Kontaktperson: [NAVN]", "Drift"]
    assert load_workbook(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob)).active["A2"].value == "Kontaktperson: [NAVN]"


def test_pdf_bildet_under_tekstlaget_er_borte(tmp_path):
    from pypdf import PdfReader

    redact(ROOT / "testdata" / "dokumenter" / "56_skjult_notat_nb.pdf", tmp_path / "a.pdf")
    images = list(PdfReader(tmp_path / "a.pdf").pages[1].images)
    assert len(images) == 1 and images[0].image.size[0] > 1000  # bare siden med svart boks, ikke det skannede bildet


def test_vanlige_dokumenter_gir_ikke_nye_funn():
    """Få falske treff: skjult lesing av vanlige filer skal ikke finne noe nytt."""
    for path in sorted((ROOT / "testdata" / "dokumenter").iterdir()):
        if int(path.name[:2]) >= 53:
            continue
        doc = extract(path)
        assert [f.text for f in find_all(doc) if doc.blocks[f.block_index].hidden] == [], path.name


def test_skanningen_sier_fra_om_skjult_innhold():
    warnings = " ".join(extract(ROOT / "testdata" / "dokumenter" / "53_skjult_notat_nb.docx").warnings)
    assert "1 kommentar" in warnings and "1 sporet sletting" in warnings and "1 bilde" in warnings
    warnings = " ".join(extract(ROOT / "testdata" / "dokumenter" / "54_skjult_regneark_nb.xlsx").warnings)
    assert "1 skjult ark" in warnings and "skjulte rader" in warnings


def test_skjult_innhold_folger_ikke_med_til_ai():
    text = document_text(extract(ROOT / "testdata" / "dokumenter" / "53_skjult_notat_nb.docx"))
    assert "Leveransen" in text and "Testingen starter i uke 9." in text  # sporet tillegg er synlig tekst
    assert "Eirik Solberg" not in text and "Silje Haugen" not in text


def test_filnavn_og_mappenavn_sladdes(tmp_path):
    folder = tmp_path / "Ansatte" / "Marte Lund"
    folder.mkdir(parents=True)
    (folder / "Oppsigelse_Marte_Lund.txt").write_text("Oppsigelsen er levert.", encoding="utf-8")
    with Scanner() as s:
        batch = s.scan(tmp_path / "Ansatte")
    assert [f.text for f in batch.files[0].findings] == ["Marte Lund"]
    outcome = redact_batch(batch, tmp_path / "ut")[0]
    assert outcome.ok and Path(outcome.output).relative_to(tmp_path / "ut").as_posix() == "NAVN/Oppsigelse_NAVN_sladdet.txt"


def test_navn_i_tekniske_felt():
    assert safe_name("kari.lunde_CV", [KARI]) == "NAVN_CV"
    assert safe_name("Lunden-rapport", [Target("Lunde", "person_name")]) == "Lunden-rapport"


def test_navn_som_ogsa_er_et_ord():
    """Fornavnet Will skal ikke ta ordet «will», verken ved sladding eller i kontrollen."""
    assert replace_all("Will said he will. WILL!", [Target("Will", "person_name")])[0] == "[NAVN] said he will. [NAVN]!"


def test_folsomhetsetikett_beholdes(tmp_path):
    from docx import Document

    src = tmp_path / "a.docx"
    d = Document()
    d.add_paragraph("Notat")
    d.save(src)
    prop = '<property fmtid="{{D5CDD505-2E9C-101B-9397-08002B2CF9AE}}" pid="{}" name="{}"><vt:lpwstr>{}</vt:lpwstr></property>'
    xml = ('<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
           'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
           + prop.format(2, "MSIP_Label_x_Name", "Intern") + prop.format(3, "MSIP_Label_x_Owner", "kari@fjordlys.example")
           + prop.format(4, "Kunde", "Fjordlys") + "</Properties>")
    _patch(src, {
        "_rels/.rels": lambda s: s.replace("</Relationships>", '<Relationship Id="rIdC" Type="http://schemas.openxmlformats.org/'
                                           'officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/></Relationships>')})
    with zipfile.ZipFile(src, "a") as z:
        z.writestr("docProps/custom.xml", xml)
    redact(src, tmp_path / "b.docx", targets=[])
    with zipfile.ZipFile(tmp_path / "b.docx") as z:
        custom = z.read("docProps/custom.xml").decode()
    assert "MSIP_Label_x_Name" in custom and "Owner" not in custom and "Fjordlys" not in custom


def test_excel_tabell_dato_tall_og_formler(tmp_path):
    """Navn som kolonneoverskrift i en tabell, tall og datoer som er funn, og formler som viser til dem."""
    import datetime

    from openpyxl import Workbook, load_workbook
    from openpyxl.worksheet.table import Table

    wb = Workbook()
    ws = wb.active
    ws.append(["Uke", "Kari Lunde", "Ola Norheim", "Født", "Konto"])
    ws.append([1, 30, 20, datetime.date(1985, 6, 14), 99980012345])
    ws.append([2, 10, 25, None, 12])
    ws.add_table(Table(displayName="Plan", ref="A1:E3"))
    ws["G1"] = "=SUM(Plan[Kari Lunde])"
    ws["G2"] = "=99980012345+1"
    ws["XFD1048576"] = "langt unna"  # én celle i ytterste hjørne skal ikke gjøre dette tregt
    src, out = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    wb.save(src)
    data, res = ooxml.redact_package(src.read_bytes(), "xlsx", [
        KARI, Target("Ola Norheim", "person_name"), Target("1985-06-14 00:00:00", "birth_date"), Target("99980012345", "bank_account_no")])
    out.write_bytes(data)
    assert ooxml.residue(data, [KARI, Target("99980012345", "bank_account_no")]) == {}
    ws = load_workbook(out).active
    assert [c.value for c in ws[1]][:5] == ["Uke", "[NAVN]", "[NAVN] 2", "Født", "Konto"]
    assert [c.name for c in ws.tables["Plan"].tableColumns] == ["Uke", "[NAVN]", "[NAVN] 2", "Født", "Konto"]
    assert ws["D2"].value == "[FØDSELSDATO]" and ws["E2"].value == "[KONTONUMMER]" and ws["B2"].value == 30
    assert ws["G1"].value is None and ws["G2"].value is None  # formlene avslørte funnene
    assert any("formler" in w for w in res.warnings)


def test_innebygd_fil_som_ikke_kan_leses_fjernes(tmp_path):
    from docx import Document
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml

    d = Document()
    p = d.add_paragraph("Se vedlagt fil.")
    part = Part(PackURI("/word/embeddings/oleObject1.bin"), "application/vnd.openxmlformats-officedocument.oleObject",
                b"\xd0\xcf\x11\xe0 Kari Lunde", d.part.package)
    rid = d.part.relate_to(part, RT.OLE_OBJECT)
    p._p.append(parse_xml(
        '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:o="urn:schemas-microsoft-com:office:office" '
        'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:object>'
        f'<v:shape id="s1" style="width:50pt;height:50pt"/><o:OLEObject Type="Embed" ProgID="Package" ShapeID="s1" r:id="{rid}"/></w:object></w:r>'))
    src, out = tmp_path / "a.docx", tmp_path / "b.docx"
    d.save(src)
    assert any("1 innebygd fil" in w for w in extract(src).warnings)
    rep = redact(src, out)
    assert rep.ok and any("Innebygde filer" in w for w in rep.warnings)
    assert not any("Kari Lunde" in t for t in raw_texts(out.read_bytes(), out.name))
    assert Document(out).paragraphs[0].text == "Se vedlagt fil."


def test_kontrollen_ser_steder_lesingen_ikke_ser(tmp_path):
    """Blir noe stående et sted ingen leser, skal kopien ikke regnes som ferdig sladdet."""
    from docx import Document

    src = tmp_path / "a.docx"
    d = Document()
    d.add_paragraph("Notat")
    d.save(src)
    _patch(src, {"word/styles.xml": lambda s: re.sub(r'w:styleId="Normal"', 'w:styleId="Normal" w:ukjent="Kari Lunde"', s, count=1)})
    assert "Kari Lunde" in ooxml.residue(src.read_bytes(), [KARI])
    # Et enkelt ord som også er et stilnavn, er derimot ingen rest.
    normal = [Target("Normal", "blacklist")]
    data, _res = ooxml.redact_package(src.read_bytes(), "docx", normal)
    assert ooxml.residue(data, normal) == {}
    assert Document(io.BytesIO(data)).paragraphs[0].style.name == "Normal"


def test_rotert_pdf_side_sladdes_paa_rett_sted(tmp_path):
    from pypdf import PdfReader
    from reportlab.pdfgen import canvas

    src, out = tmp_path / "a.pdf", tmp_path / "b.pdf"
    c = canvas.Canvas(str(src))
    c.setPageRotation(90)
    c.drawString(72, 500, "Kontaktperson: Kari Lunde")
    c.drawString(72, 700, "Prosjektleder: Ola Norheim")  # utenfor den liggende siden
    c.drawString(72, 400, "Leveransen er i rute.")
    c.save()
    assert "Ola Norheim" in {f.text for f in find_all(extract(src))}
    rep = redact(src, out)
    assert rep.ok and leaks(out, {"utenfor siden": "Ola Norheim", "på siden": "Kari Lunde"}) == {}
    page = PdfReader(out).pages[0]
    assert page.rotation == 90
    image = page.images[0].image.convert("L")
    dark = [x for x in range(image.width) if image.getpixel((x, image.height // 2)) < 40]
    assert len(dark) > image.width // 4  # den svarte boksen er med i linjebildet
    assert "Leveransen er i rute." in extract(out).text


def test_bildemetadata_fjernes_uten_aa_rore_bildet():
    from PIL import Image

    img = Image.radial_gradient("L").convert("RGB").crop((0, 0, 80, 40))
    exif = Image.Exif()
    exif[0x013B], exif[0x0112] = "Kari Lunde", 6
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    clean = ooxml.strip_image_metadata(buf.getvalue())
    assert b"Kari" not in clean
    after = Image.open(io.BytesIO(clean))
    assert after.getexif()[0x0112] == 6  # ellers ville bildet ligget på siden
    assert after.tobytes() == Image.open(io.BytesIO(buf.getvalue())).tobytes()


S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def test_pivotdata_og_tradkommentarer(tmp_path):
    """Pivotdata er en skjult kopi av kildetabellen. Like erstatninger må få ulike navn der."""
    from openpyxl import Workbook

    src = tmp_path / "a.xlsx"
    wb = Workbook()
    wb.active["A1"] = "Oversikt"
    wb.save(src)
    with zipfile.ZipFile(src, "a") as z:
        z.writestr("xl/pivotCache/pivotCacheDefinition1.xml", f'<pivotCacheDefinition {S}><cacheFields count="2"><cacheField name="Navn">'
                   '<sharedItems count="2"><s v="Kari Lunde"/><s v="Ola Norheim"/></sharedItems></cacheField><cacheField name="Lønn">'
                   '<sharedItems containsNumber="1" minValue="555000" maxValue="650000"/></cacheField></cacheFields></pivotCacheDefinition>')
        z.writestr("xl/pivotCache/pivotCacheRecords1.xml", f'<pivotCacheRecords {S}><r><x v="0"/><n v="650000"/></r></pivotCacheRecords>')
        z.writestr("xl/persons/person.xml", '<personList xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments">'
                   '<person displayName="Per Ås" id="{1}" userId="S::per.aas@fjordlys.example::1" providerId="AD"/></personList>')
        z.writestr("xl/threadedComments/threadedComment1.xml", '<ThreadedComments xmlns="http://schemas.microsoft.com/office/spreadsheetml/'
                   '2018/threadedcomments"><threadedComment ref="A1" personId="{1}"><text>@Per Ås spør Kari Lunde</text></threadedComment></ThreadedComments>')
    assert {"Kari Lunde", "Ola Norheim"} <= {b.text for b in extract(src).blocks}
    targets = [KARI, Target("Ola Norheim", "person_name"), Target("650000", "salary")]
    data, _res = ooxml.redact_package(src.read_bytes(), "xlsx", targets)
    assert ooxml.residue(data, targets) == {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        cache = z.read("xl/pivotCache/pivotCacheDefinition1.xml").decode()
        everything = "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist())
    assert 'v="[NAVN]"' in cache and 'v="[NAVN] 2"' in cache and 'minValue="555000"' in cache
    for gone in ("650000", "Per Ås", "per.aas"):
        assert gone not in everything
    assert "@Forfatter 1 spør [NAVN]" in everything


def test_slettede_tabellrader_og_flyttet_tekst(tmp_path):
    from docx import Document
    from docx.oxml import parse_xml

    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    who = 'w:id="9" w:author="Per Ås" w:date="2026-01-05T10:00:00Z"'
    d = Document()
    t = d.add_table(2, 1)
    t.cell(0, 0).text, t.cell(1, 0).text = "Beholdt rad", "Fjernet rad"
    t.rows[1]._tr.get_or_add_trPr().append(parse_xml(f"<w:del {w} {who}/>"))
    p = d.add_paragraph("Notat. ")
    p._p.append(parse_xml(f"<w:moveFrom {w} {who}><w:r><w:t>Flyttet setning.</w:t></w:r></w:moveFrom>"))
    p = d.add_paragraph()
    p._p.append(parse_xml(f"<w:moveTo {w} {who}><w:r><w:t>Flyttet setning.</w:t></w:r></w:moveTo>"))
    src, out = tmp_path / "a.docx", tmp_path / "b.docx"
    d.save(src)
    assert redact(src, out).ok
    text = extract(out).text
    assert "Fjernet rad" not in text and "Beholdt rad" in text and text.count("Flyttet setning.") == 1
    assert leaks(out, {"forfatter": "Per Ås"}) == {}


def test_powerpoint_objekt_blir_bilde(tmp_path):
    from pptx import Presentation
    from pptx.util import Cm

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_ole_object(io.BytesIO(b"\xd0\xcf\x11\xe0 Kari Lunde"), "Package", Cm(1), Cm(1))
    src, out = tmp_path / "a.pptx", tmp_path / "b.pptx"
    prs.save(src)
    assert redact(src, out).ok
    assert [s.shape_type for s in Presentation(out).slides[0].shapes] == [13]  # bilde
    assert leaks(out, {"innebygd fil": "Kari Lunde"}) == {}


def test_reading_is_the_same_every_time():
    """To tekster som ikke hører sammen, ble oftest limt sammen til én («TestingAnsvarlig: …»). Et navn midt i
    en slik sammenliming kunne glippe, og resultatet varierte fra gang til gang."""
    path = next((ROOT / "testdata" / "dokumenter").glob("54_*.xlsx"))
    first = [(b.location, b.text) for b in extract(path).blocks]
    assert not any("TestingAnsvarlig" in text for _, text in first)
    for _ in range(40):
        assert [(b.location, b.text) for b in extract(path).blocks] == first
