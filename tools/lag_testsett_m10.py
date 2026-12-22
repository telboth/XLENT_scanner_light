"""Genererer dokument 45-49: filer med skjult informasjon (kommentarer, sporede endringer,
skjulte ark, metadata, innebygde arbeidsbøker, tidligere PDF-versjoner ...).

Kjør: uv run python tools/lag_testsett_m10.py testdata

Alt er oppdiktet. Hvert sted har sitt eget navn, slik at en lekkasje kan spores til stedet.
Fasit har to felt i tillegg til de vanlige:
- ``hidden``: {sted: tekst}. Teksten skal finnes av skanningen og være borte fra kopien.
- ``raw_absent``: {sted: tekst}. Fjernes uten å være et funn (forfatter, firma, filstier).
Mål med tools/measure_hidden.py, som åpner kopien som fil og ikke bruker programmets egen lesing.
"""
from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from pathlib import Path

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "application/vnd.openxmlformats-officedocument."


class Zip:
    """Endrer deler i en ferdig Office-fil."""

    def __init__(self, data: bytes):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.parts = {n: z.read(n) for n in z.namelist()}

    def sub(self, name: str, old: str, new: str) -> None:
        text = self.parts[name].decode("utf-8")
        assert old in text, (name, old)
        self.parts[name] = text.replace(old, new, 1).encode("utf-8")

    def add(self, name: str, data: str | bytes, content_type: str | None = None) -> None:
        self.parts[name] = data.encode("utf-8") if isinstance(data, str) else data
        if content_type:
            self.sub("[Content_Types].xml", "</Types>",
                     f'<Override PartName="/{name}" ContentType="{content_type}"/></Types>')

    def rel(self, owner: str, rid: str, kind: str, target: str, external: bool = False) -> None:
        folder, _, base = owner.rpartition("/")
        name = f"{folder}/_rels/{base}.rels" if owner else "_rels/.rels"
        if name not in self.parts:
            self.parts[name] = f'<Relationships xmlns="{PKG}"></Relationships>'.encode()
        kind = kind if kind.startswith("http") else f"{R}/{kind}"
        text = self.parts[name].decode("utf-8")
        text = re.sub(r"<Relationships([^>]*)/>", r"<Relationships\1></Relationships>", text)
        mode = ' TargetMode="External"' if external else ""
        self.parts[name] = text.replace(
            "</Relationships>", f'<Relationship Id="{rid}" Type="{kind}" Target="{target}"{mode}/></Relationships>'
        ).encode("utf-8")

    def save(self) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for n, data in self.parts.items():
                z.writestr(zipfile.ZipInfo(n, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
        return out.getvalue()


def custom_props(z: Zip, person: str) -> None:
    z.add("docProps/custom.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties '
          'xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
          'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
          '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="Saksbehandler">'
          f"<vt:lpwstr>{person}</vt:lpwstr></property></Properties>", CT + "custom-properties+xml")
    z.rel("", "rIdCustom", "custom-properties", "docProps/custom.xml")


def app_props(z: Zip, company: str, manager: str) -> None:
    name = "docProps/app.xml"
    text = re.sub(r"<(Company|Manager)>.*?</\1>|<(Company|Manager)/>", "", z.parts[name].decode("utf-8"))
    z.parts[name] = text.replace("</Properties>", f"<Manager>{manager}</Manager><Company>{company}</Company></Properties>").encode()


def jpeg_with_author(author: str) -> bytes:
    from PIL import Image

    img = Image.new("RGB", (120, 60), "#3a6ea5")
    exif = Image.Exif()
    exif[0x013B] = author
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def make_docx() -> tuple[bytes, dict, dict]:
    from docx import Document
    from docx.oxml import parse_xml

    d = Document()
    d.core_properties.author = "Torunn Myhre"
    d.core_properties.last_modified_by = "Sindre Fjeld"
    d.core_properties.title = "Utkast fra Torunn Myhre"
    d.add_heading("Statusnotat", 1)
    p = d.add_paragraph("Leveransen følger planen, og neste møte er på torsdag.")
    d.add_comment(p.runs, text="Kan du sjekke dette med Silje Haugen først?", author="Halvard Brekke", initials="HB")
    p = d.add_paragraph("Ansvarlig for testing er avklart. ")
    p._p.append(parse_xml(f'<w:del {W} w:id="901" w:author="Halvard Brekke" w:date="2026-01-05T10:00:00Z"><w:r>'
                          '<w:delText xml:space="preserve">Kontaktperson: Eirik Solberg, tlf. 912 34 567.</w:delText></w:r></w:del>'))
    p._p.append(parse_xml(f'<w:ins {W} w:id="902" w:author="Halvard Brekke" w:date="2026-01-05T10:00:00Z"><w:r>'
                          "<w:t>Testingen starter i uke 9.</w:t></w:r></w:ins>"))
    p = d.add_paragraph("Se figuren under.")
    p._p.append(parse_xml(
        f'<w:r {W} xmlns:v="urn:schemas-microsoft-com:vml"><w:pict><v:shape id="tb1" style="width:200pt;height:40pt" '
        'alt="Bilde av Marte Lunde"><v:textbox><w:txbxContent><w:p><w:r><w:t>Prosjektleder: Ingrid Bakken</w:t></w:r></w:p>'
        "</w:txbxContent></v:textbox></v:shape></w:pict></w:r>"))
    p = d.add_paragraph("Les mer hos ")
    for x in ('<w:fldChar w:fldCharType="begin"/>', '<w:instrText xml:space="preserve"> HYPERLINK "mailto:lars.moen@fjordlys.example" </w:instrText>',
              '<w:fldChar w:fldCharType="separate"/>', "<w:t>prosjektkontoret</w:t>", '<w:fldChar w:fldCharType="end"/>'):
        p._p.append(parse_xml(f"<w:r {W}>{x}</w:r>"))
    p = d.add_paragraph("Forutsetningene står i fotnoten")
    p._p.append(parse_xml(f'<w:r {W}><w:footnoteReference w:id="2"/></w:r>'))
    t = d.add_table(1, 2)
    t.cell(0, 0).text = "Rolle"
    inner = t.cell(0, 1).add_table(1, 1)
    inner.cell(0, 0).text = "Kontaktperson: Jonas Haugland"
    d.add_picture(io.BytesIO(jpeg_with_author("Vidar Strand")))
    d.inline_shapes[0]._inline.docPr.set("descr", "Portrett av Kristin Aasen")
    s = d.sections[0]
    s.different_first_page_header_footer = True
    s.first_page_header.paragraphs[0].text = "Prosjekteier: Hanne Solheim"
    buf = io.BytesIO()
    d.save(buf)
    z = Zip(buf.getvalue())
    custom_props(z, "Bjørn Lien")
    app_props(z, "Nordfjord Rådgivning", "Astrid Vik")
    z.add("word/footnotes.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes {W}>'
          '<w:footnote w:type="separator" w:id="0"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
          '<w:footnote w:type="continuationSeparator" w:id="1"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
          '<w:footnote w:id="2"><w:p><w:r><w:t xml:space="preserve">Avklart med Ola Nor</w:t></w:r><w:r><w:t>heim i januar.</w:t></w:r></w:p></w:footnote>'
          "</w:footnotes>", CT + "wordprocessingml.footnotes+xml")
    z.rel("word/document.xml", "rIdFoot", "footnotes", "footnotes.xml")
    z.add("word/people.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w15:people '
          'xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml"><w15:person w15:author="Halvard Brekke">'
          '<w15:presenceInfo w15:providerId="AD" w15:userId="S::halvard.b@fjordlys.example::1234"/></w15:person></w15:people>',
          CT + "wordprocessingml.people+xml")
    z.rel("word/document.xml", "rIdPeople", "http://schemas.microsoft.com/office/2011/relationships/people", "people.xml")
    z.rel("word/settings.xml", "rIdTpl", "attachedTemplate", "file:///C:\\Users\\torunnm\\Maler\\notat.dotx", external=True)
    z.parts["word/settings.xml"] = re.sub(
        r"(<w:settings[^>]*>)", rf'\1<w:attachedTemplate xmlns:r="{R}" r:id="rIdTpl"/>', z.parts["word/settings.xml"].decode(), count=1).encode()
    hidden = {"kommentar": "Silje Haugen", "slettet tekst": "Eirik Solberg", "slettet telefon": "912 34 567",
              "tekstboks": "Ingrid Bakken", "alternativ tekst (VML)": "Marte Lunde", "alternativ tekst (bilde)": "Kristin Aasen",
              "feltkode": "lars.moen@fjordlys.example", "fotnote delt på to biter": "Ola Norheim",
              "tabell i tabell": "Jonas Haugland", "topptekst første side": "Hanne Solheim"}
    absent = {"forfatter": "Torunn Myhre", "sist endret av": "Sindre Fjeld", "forfatter av kommentar og endring": "Halvard Brekke",
              "brukerkonto (people.xml)": "halvard.b@fjordlys.example", "egendefinert egenskap": "Bjørn Lien",
              "firma": "Nordfjord Rådgivning", "leder": "Astrid Vik", "filsti til mal": "torunnm", "fotograf (EXIF)": "Vidar Strand"}
    return z.save(), hidden, absent


def make_xlsx() -> tuple[bytes, dict, dict]:
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table

    wb = Workbook()
    ws = wb.active
    ws.title = "Oversikt"
    ws.append(["Oppgave", "Timer", "Status"])
    ws.append(["Testing", 12, "Åpen"])
    ws.append(["Opplæring", 8, "Lukket"])
    ws.add_table(Table(displayName="Oppgaver", ref="A1:C3"))
    ws["A5"] = "Ansvarlig"
    ws["B5"] = '=IF(B2>0,"Ansvarlig: Kari Lunde","")'
    ws["A2"].comment = Comment("Gunnar Holte:\nSpør Silje Haugen om timene.", "Gunnar Holte")
    dv = DataValidation(type="list", formula1='"Eirik Solberg,Ingrid Bakken"', allow_blank=True)
    dv.promptTitle, dv.prompt = "Velg", "Kontaktperson: Marte Lunde"
    dv.showInputMessage = True
    dv.add("C5")
    ws.add_data_validation(dv)
    ws.oddFooter.left.text = "Prosjektleder: Jonas Haugland"
    ws.row_dimensions[8].hidden = True
    ws["A8"] = "Kontaktperson: Hanne Solheim"
    sheet = wb.create_sheet("Skjult")
    sheet.append(["Navn", "Kontonummer"])
    sheet.append(["Kristin Aasen", "Lagret som tall"])
    sheet.sheet_state = "hidden"
    person = wb.create_sheet("Lars Moen")
    person.append(["Uke", "Timer"])
    person.append([9, 30])
    ws["B6"] = "='Lars Moen'!B2"
    wb.properties.creator = "Torunn Myhre"
    wb.properties.lastModifiedBy = "Sindre Fjeld"
    wb.properties.keywords = "Bjørn Lien"
    buf = io.BytesIO()
    wb.save(buf)
    z = Zip(buf.getvalue())
    app_props(z, "Nordfjord Rådgivning", "Astrid Vik")
    custom_props(z, "Bjørn Lien")
    sheet1 = "xl/worksheets/sheet1.xml"
    text = z.parts[sheet1].decode()
    text = re.sub(r'<c r="B5"[^>]*>(<f>.*?</f>)<v\s*/?>(</v>)?</c>', r'<c r="B5" t="str">\1<v>Ansvarlig: Kari Lunde</v></c>', text)
    text = re.sub(r'<c r="B6"[^>]*>(<f>.*?</f>)<v\s*/?>(</v>)?</c>', r'<c r="B6">\1<v>30</v></c>', text)
    assert text.count("Kari Lunde") == 2
    z.parts[sheet1] = text.encode()
    book = z.parts["xl/workbook.xml"].decode()
    book = re.sub(r"(<bookViews>)", '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
                  '<mc:Choice Requires="x15"><x15ac:absPath xmlns:x15ac="http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac" '
                  'url="C:\\\\Users\\\\torunnm\\\\Prosjekt\\\\"/></mc:Choice></mc:AlternateContent>\\1', book, count=1)
    book = book.replace("<workbook ", '<workbook xmlns:x15="http://schemas.microsoft.com/office/spreadsheetml/2010/11/main" ', 1)
    book = re.sub(r"</sheets>", f'</sheets><externalReferences><externalReference xmlns:r="{R}" r:id="rIdExt"/></externalReferences>', book, count=1)
    z.parts["xl/workbook.xml"] = re.sub(r"<definedNames\s*/>", "", book).encode()
    z.add("xl/externalLinks/externalLink1.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><externalLink '
          f'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><externalBook xmlns:r="{R}" r:id="rId1">'
          '<sheetNames><sheetName val="Ark1"/></sheetNames><sheetDataSet><sheetData sheetId="0"><row r="1"><cell r="A1" t="str">'
          "<v>Kontaktperson: Ola Norheim</v></cell></row></sheetData></sheetDataSet></externalBook></externalLink>",
          CT + "spreadsheetml.externalLink+xml")
    z.rel("xl/externalLinks/externalLink1.xml", "rId1", "externalLinkPath", "file:///C:\\Users\\torunnm\\Kunder.xlsx", external=True)
    z.rel("xl/workbook.xml", "rIdExt", "externalLink", "externalLinks/externalLink1.xml")
    hidden = {"merknad i celle": "Silje Haugen", "valgliste 1": "Eirik Solberg", "valgliste 2": "Ingrid Bakken",
              "ledetekst": "Marte Lunde", "bunntekst": "Jonas Haugland", "skjult rad": "Hanne Solheim", "skjult ark": "Kristin Aasen",
              "arkfane": "Lars Moen", "formel og lagret verdi": "Kari Lunde", "ekstern kobling": "Ola Norheim"}
    absent = {"forfatter": "Torunn Myhre", "sist endret av": "Sindre Fjeld", "forfatter av merknad": "Gunnar Holte",
              "nøkkelord og egendefinert egenskap": "Bjørn Lien", "firma": "Nordfjord Rådgivning", "leder": "Astrid Vik", "filsti": "torunnm"}
    return z.save(), hidden, absent


def make_pptx() -> tuple[bytes, dict, dict]:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Cm

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Status for leveransen"
    cd = CategoryChartData()
    cd.categories = ["Kontaktperson: Silje Haugen", "Drift"]
    cd.add_series("Timer", (12, 30))
    s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Cm(2), Cm(5), Cm(12), Cm(8), cd)
    group = s.shapes.add_group_shape()
    group.shapes.add_textbox(Cm(15), Cm(5), Cm(6), Cm(2)).text_frame.text = "Prosjektleder: Ingrid Bakken"
    pic = s.shapes.add_picture(io.BytesIO(jpeg_with_author("Vidar Strand")), Cm(15), Cm(8))
    pic._element.nvPicPr.cNvPr.set("descr", "Portrett av Kristin Aasen")
    s.notes_slide.notes_text_frame.text = "Husk å takke Eirik Solberg for innsatsen."
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Kontaktperson: Hanne Solheim"
    s2._element.set("show", "0")
    # Presentasjoner uten egne maler har tekst på malen, f.eks. en fast bunntekst.
    from pptx.oxml import parse_xml

    prs.slide_master.shapes._spTree.append(parse_xml(
        '<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:nvSpPr><p:cNvPr id="99" name="Fast tekst"/>'
        "<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x=\"0\" y=\"6400000\"/><a:ext cx=\"4000000\" cy=\"400000\"/></a:xfrm>"
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr/><a:p><a:r><a:rPr lang="nb-NO" sz="1000"/>'
        "<a:t>Utarbeidet av Marte Lunde</a:t></a:r></a:p></p:txBody></p:sp>"))
    prs.core_properties.author = "Torunn Myhre"
    prs.core_properties.last_modified_by = "Sindre Fjeld"
    buf = io.BytesIO()
    prs.save(buf)
    z = Zip(buf.getvalue())
    app_props(z, "Nordfjord Rådgivning", "Astrid Vik")
    ns = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    z.add("ppt/commentAuthors.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:cmAuthorLst {ns}>'
          '<p:cmAuthor id="0" name="Gunnar Holte" initials="GH" lastIdx="1" clrIdx="0"/></p:cmAuthorLst>', CT + "presentationml.commentAuthors+xml")
    z.rel("ppt/presentation.xml", "rIdCa", "commentAuthors", "commentAuthors.xml")
    z.add("ppt/comments/comment1.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:cmLst {ns}>'
          '<p:cm authorId="0" dt="2026-01-05T10:00:00.000" idx="1"><p:pos x="10" y="10"/><p:text>Avklar med Jonas Haugland.</p:text></p:cm></p:cmLst>',
          CT + "presentationml.comments+xml")
    z.rel("ppt/slides/slide1.xml", "rIdCm", "comments", "../comments/comment1.xml")
    hidden = {"diagram og innebygd arbeidsbok": "Silje Haugen", "gruppert tekstboks": "Ingrid Bakken", "alternativ tekst": "Kristin Aasen",
              "talenotat": "Eirik Solberg", "skjult lysbilde": "Hanne Solheim", "lysbildemal": "Marte Lunde", "kommentar": "Jonas Haugland"}
    absent = {"forfatter": "Torunn Myhre", "sist endret av": "Sindre Fjeld", "forfatter av kommentar": "Gunnar Holte",
              "firma": "Nordfjord Rådgivning", "leder": "Astrid Vik", "fotograf (EXIF)": "Vidar Strand"}
    return z.save(), hidden, absent


def make_pdf() -> tuple[bytes, dict, dict]:
    from pypdf import PdfReader, PdfWriter
    from pypdf.annotations import Text
    from pypdf.generic import DecodedStreamObject, NameObject
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    def base(extra: str) -> bytes:
        buf = io.BytesIO()
        c = canvas.Canvas(buf, invariant=1)
        c.setAuthor("Torunn Myhre")
        c.setTitle("Utkast fra Torunn Myhre")
        c.drawString(72, 760, "Statusnotat")
        c.drawString(72, 740, "Leveransen er i rute, og testingen starter i uke 9.")
        c.drawString(72, 720, extra)
        c.bookmarkPage("s1")
        c.addOutlineEntry("Kontaktperson: Silje Haugen", "s1")
        c.acroForm.textfield(name="ansvarlig", value="Prosjektleder: Ingrid Bakken", x=72, y=640, width=260, height=20)
        t = c.beginText(72, 600)
        t.setTextRenderMode(3)
        t.textOut("Kontaktperson: Marte Lunde")
        c.drawText(t)
        c.beginForm("stempel")
        c.drawString(72, 560, "Godkjent av Hanne Solheim")
        c.endForm()
        c.doForm("stempel")
        c.showPage()
        # Side 2: bilde av teksten med usynlig tekstlag, slik skannere med tekstgjenkjenning lager.
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (900, 200), "white")
        ImageDraw.Draw(img).text((20, 40), "Kontaktperson: Kristin Aasen", fill="black", font_size=40)
        c.drawImage(ImageReader(img), 72, 600, 450, 100)
        t = c.beginText(82, 662)
        t.setFont("Helvetica", 20)
        t.setTextRenderMode(3)
        t.textOut("Kontaktperson: Kristin Aasen")
        c.drawText(t)
        c.showPage()
        c.save()
        return buf.getvalue()

    w = PdfWriter(clone_from=PdfReader(io.BytesIO(base("Ansvarlig er ikke avklart."))))
    note = Text(rect=(300, 700, 320, 720), text="Spør Eirik Solberg om datoen.")
    note[NameObject("/T")] = note["/Contents"].__class__("Halvard Brekke")
    w.add_annotation(0, note)
    w.add_attachment("tilbud.txt", b"Kontaktperson: Jonas Haugland")
    xmp = DecodedStreamObject()
    xmp.set_data('<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
                 'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/">'
                 "<dc:creator><rdf:Seq><rdf:li>Sindre Fjeld</rdf:li></rdf:Seq></dc:creator></rdf:Description></rdf:RDF></x:xmpmeta>"
                 '<?xpacket end="w"?>'.encode())
    xmp[NameObject("/Type")], xmp[NameObject("/Subtype")] = NameObject("/Metadata"), NameObject("/XML")
    w._root_object[NameObject("/Metadata")] = w._add_object(xmp)
    first = io.BytesIO()
    w.write(first)
    # Ny versjon lagt til på slutten av filen: den gamle siden ligger fortsatt i filen.
    inc = PdfWriter(io.BytesIO(first.getvalue()), incremental=True)
    page = inc.pages[0]
    content = page.get_contents()
    s = DecodedStreamObject()
    s.set_data(content.get_data().replace(b"Ansvarlig er ikke avklart.", b"Ansvarlig: Lars Moen"))
    page[NameObject("/Contents")] = inc._add_object(s)
    second = io.BytesIO()
    inc.write(second)
    # Enda en versjon, der navnet er tatt bort igjen. «Lars Moen» finnes nå bare i den gamle.
    inc = PdfWriter(io.BytesIO(second.getvalue()), incremental=True)
    page = inc.pages[0]
    s2 = DecodedStreamObject()
    s2.set_data(page.get_contents().get_data().replace(b"Ansvarlig: Lars Moen", b"Ansvarlig er avklart."))
    page[NameObject("/Contents")] = inc._add_object(s2)
    out = io.BytesIO()
    inc.write(out)
    hidden = {"bokmerke": "Silje Haugen", "skjemafelt": "Ingrid Bakken", "usynlig tekst": "Marte Lunde", "merknad": "Eirik Solberg",
              "tekst i gjenbrukt element": "Hanne Solheim", "tekstlag over bilde": "Kristin Aasen"}
    absent = {"forfatter og tittel": "Torunn Myhre", "XMP-metadata": "Sindre Fjeld", "forfatter av merknad": "Halvard Brekke",
              "vedlegg": "Jonas Haugland", "tidligere versjon": "Lars Moen"}
    return out.getvalue(), hidden, absent


def make_eml() -> tuple[bytes, dict, dict]:
    from email.message import EmailMessage

    m = EmailMessage()
    m["Received"] = "from pc-torunnm.fjordlys.example ([192.0.2.17]) by mail.fjordlys.example; Mon, 05 Jan 2026 10:00:00 +0100"
    m["From"] = "Silje Haugen <silje.haugen@fjordlys.example>"
    m["To"] = "Ingrid Bakken <ingrid.bakken@fjordlys.example>"
    m["Subject"] = "Status for leveransen"
    m["Date"] = "Mon, 05 Jan 2026 10:00:00 +0100"
    m["Message-ID"] = "<1234.halvardb@fjordlys.example>"
    m["X-Originating-User"] = "Halvard Brekke"
    m.set_content("Hei\n\nLeveransen er i rute.\n\nMvh\nSilje Haugen\n")
    m.add_alternative("<html><head><meta name='author' content='Torunn Myhre'></head><body><p>Hei</p><p>Leveransen er i rute.</p>"
                      "<p>Kontaktperson: <b>Eirik</b> S&oslash;rlie</p><!-- Sindre Fjeld -->"
                      '<img src="cid:x" alt="Bilde av Marte Lunde"><p>Mvh<br>Silje Haugen</p></body></html>', subtype="html")
    m.add_attachment("Kontaktperson: Jonas Haugland".encode(), maintype="text", subtype="plain", filename="notat.txt")
    raw = bytes(m)
    for i, b in enumerate(dict.fromkeys(re.findall(rb'boundary="([^"]+)"', raw))):  # faste skillelinjer: lik fil hver gang
        raw = raw.replace(b, b"=_testsett_49_%d" % i)
    hidden = {"avsender": "Silje Haugen", "mottaker": "Ingrid Bakken", "HTML-del": "Eirik Sørlie", "alternativ tekst i HTML": "Marte Lunde"}
    absent = {"tekniske hoder": "pc-torunnm", "avsenderens bruker": "Halvard Brekke", "metadata i HTML": "Torunn Myhre",
              "HTML-kommentar": "Sindre Fjeld", "vedlegg": "Jonas Haugland"}
    return raw, hidden, absent


DOCS = {
    "45_skjult_notat_nb.docx": (make_docx, "Word med kommentar, sporede endringer, tekstboks, fotnote, feltkode og metadata."),
    "46_skjult_regneark_nb.xlsx": (make_xlsx, "Excel med skjult ark og rad, merknad, valgliste, formel, arkfane og ekstern kobling."),
    "47_skjult_presentasjon_nb.pptx": (make_pptx, "PowerPoint med diagram, innebygd arbeidsbok, gruppe, notat, skjult lysbilde, mal og kommentar."),
    "48_skjult_notat_nb.pdf": (make_pdf, "PDF med bokmerke, skjemafelt, merknad, vedlegg, tekstlag over bilde og tidligere versjoner."),
    "49_skjult_epost_nb.eml": (make_eml, "E-post med HTML-del, tekniske hoder og vedlegg."),
}


def main(out: Path) -> None:
    for name, (make, description) in DOCS.items():
        data, hidden, absent = make()
        (out / "dokumenter" / name).write_bytes(data)
        stem, _, fmt = name.rpartition(".")
        cat = {"912 34 567": "phone", "lars.moen@fjordlys.example": "email"}
        fasit = {
            "schema": "xlent-light-fasit/1", "document": f"dokumenter/{name}", "format": fmt, "language": "nb", "split": "tune",
            "description": description,
            "findings": [{"category": cat.get(v, "person_name"), "text": v, "count": 1, "required": True} for v in hidden.values()],
            "must_not_flag": [], "hidden": hidden, "raw_absent": absent,
        }
        (out / "fasit" / f"{stem}.json").write_text(json.dumps(fasit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
