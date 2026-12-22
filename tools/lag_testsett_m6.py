"""Genererer testsettet for firma, adresser og helseopplysninger (dokument 16-27).

Kjør: uv run python tools/lag_testsett_m6.py testdata
Krever python-docx, openpyxl, python-pptx og reportlab (kun for å lage PDF).

Alle personer, virksomheter, adresser og helseopplysninger er oppdiktet.

Dokumentene og fasit ble skrevet før reglene ble justert mot dem:
- "tune" (16-23): kan brukes når reglene justeres.
- "holdout" (24-27): skal IKKE brukes til justering. Endres et holdout-dokument, må det
  erstattes av et nytt som ikke er sett av den som justerer.

Feltet "complete" lister kategoriene der fasit er fullstendig: alle andre funn i de
kategoriene regnes som falske treff i tools/measure_categories.py. Navn i disse
dokumentene er valgfrie i fasit (navnemålingen har sitt eget testsett).
"""
from __future__ import annotations

import json
import sys
import textwrap
from email.message import EmailMessage
from pathlib import Path

OUT = Path(sys.argv[1])
DOCS = OUT / "dokumenter"
FASIT = OUT / "fasit"
DOCS.mkdir(parents=True, exist_ok=True)
FASIT.mkdir(parents=True, exist_ok=True)

COMPLETE = ["company", "address", "medical"]


def f(category, text, count=1, required=True, note=""):
    item = {"category": category, "text": text, "count": count, "required": required}
    if note:
        item["note"] = note
    return item


def name(text, count=1):
    return f("person_name", text, count, required=False)


def co(text, count=1, note=""):
    return f("company", text, count, note=note)


def addr(text, count=1, note=""):
    return f("address", text, count, note=note)


def med(text, count=1, note=""):
    return f("medical", text, count, note=note)


def neg(text, as_category, reason):
    return {"text": text, "must_not_be": as_category, "reason": reason}


def write_fasit(file, fmt, language, split, findings, negatives, description):
    data = {
        "schema": "xlent-light-fasit/1",
        "document": f"dokumenter/{file}",
        "format": fmt,
        "language": language,
        "split": split,
        "complete": COMPLETE,
        "description": description,
        "findings": findings,
        "must_not_flag": negatives,
    }
    path = FASIT / (Path(file).stem + ".json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_pdf(file, lines):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(DOCS / file), pagesize=A4, invariant=1)
    y = 800
    for line in lines:
        style, text = line if isinstance(line, tuple) else ("p", line)
        if style == "h":
            c.setFont("Helvetica-Bold", 14)
            wrapped = [text]
        else:
            c.setFont("Helvetica", 10.5)
            wrapped = textwrap.wrap(text, 95) or [""]
        for w in wrapped:
            if y < 60:
                c.showPage()
                y = 800
                c.setFont("Helvetica", 10.5)
            c.drawString(56, y, w)
            y -= 18 if style == "h" else 14
        y -= 6
    c.save()


def write_eml(file, sender, to, subject, body):
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = "Wed, 11 Mar 2026 09:12:00 +0100"
    msg.set_content(body)
    (DOCS / file).write_bytes(bytes(msg))


# ======================================================== 16. HR-notat nb (docx), tune
def doc16():
    from docx import Document

    d = Document()
    d.add_heading("Oppfølgingsnotat – sykefravær", level=1)
    d.add_paragraph("Ansatt: Ingrid Solheim Berg")
    d.add_paragraph("Adresse: Lindeveien 14, 1412 Sofiemyr")
    d.add_paragraph("Ingrid Solheim Berg har vært sykmeldt siden 3. februar. Leder og ansatt møttes 2. mars.")
    d.add_paragraph("Diagnose: Utbrenthet og søvnvansker")
    d.add_paragraph("Hun bruker Sobril ved behov, ifølge fastlegen.")
    d.add_paragraph(
        "Bedriftshelsetjenesten er Helsevakt Bedrift AS, Postboks 230 Skøyen, 0213 Oslo. "
        "Neste møte holdes i Lysakerveien 40, 1366 Lysaker."
    )
    d.add_heading("Om avdelingen", level=2)
    d.add_paragraph("Avdelingen har et mål om sykefravær under fire prosent i 2026.")
    d.add_paragraph("Vi har innført fast frokost hver fredag og flyttet til nye lokaler i Strandgata.")
    d.save(DOCS / "16_hr_sykefravaer_nb.docx")
    write_fasit(
        "16_hr_sykefravaer_nb.docx", "docx", "nb", "tune",
        [
            name("Ingrid Solheim Berg", 2),
            addr("Lindeveien 14, 1412 Sofiemyr"),
            addr("Postboks 230 Skøyen, 0213 Oslo", note="Firmaadresse: mulig er nok"),
            addr("Lysakerveien 40, 1366 Lysaker"),
            med("sykmeldt"),
            med("Utbrenthet og søvnvansker"),
            med("Sobril", note="Legemiddel, personord «Hun»"),
            co("Helsevakt Bedrift AS"),
        ],
        [
            neg("sykefravær under fire prosent", "medical", "Statistikk for avdelingen, ingen person"),
            neg("Strandgata", "address", "Gate uten husnummer"),
        ],
        "HR-notat om sykefravær: merkede felt, legemiddel, privat- og firmaadresse.",
    )


# ======================================================== 17. CV en (pdf), tune
def doc17():
    write_pdf("17_cv_health_tech_en.pdf", [
        ("h", "Curriculum Vitae - Daniel Whitmore"),
        "Senior Data Engineer | 14 Harbour Road, Bristol BS1 5TY",
        ("h", "PROFILE"),
        "I build data platforms for hospitals and public health services. I led the cancer screening "
        "data pipeline for a regional health trust and designed a diabetes prediction model with "
        "anonymised registry data.",
        ("h", "EXPERIENCE"),
        "2022-2025 Northwind Analytics Ltd, Bristol. Built the patient flow dashboard and a medication "
        "tracking service for ward pharmacists.",
        "2018-2022 Bluefjord Consulting AS, Oslo. Data engineer on a dementia research platform.",
        ("h", "CAREER BREAK"),
        "In 2021 I took six months off after knee surgery and returned to full-time work in 2022.",
        ("h", "REFERENCES"),
        "Available on request. Office: Building 4, Level 2, Temple Quay.",
    ])
    write_fasit(
        "17_cv_health_tech_en.pdf", "pdf", "en", "tune",
        [
            name("Daniel Whitmore"),
            addr("14 Harbour Road, Bristol BS1 5TY"),
            co("Northwind Analytics Ltd"),
            co("Bluefjord Consulting AS"),
            med("surgery", note="Første person om egen helse"),
        ],
        [
            neg("cancer screening", "medical", "Fagtema"),
            neg("diabetes prediction", "medical", "Fagtema"),
            neg("medication", "medical", "Produkt («medication tracking service»)"),
            neg("dementia", "medical", "Forskningsplattform"),
            neg("Building 4, Level 2", "address", "Bygning og etasje, ikke postadresse"),
        ],
        "Engelsk CV fra helse-IT: mange helseord som fagtema, én egen helseopplysning.",
    )


# ======================================================== 18. E-post sv (eml), tune
def doc18():
    write_eml(
        "18_epost_sjukskrivning_sv.eml",
        "Maria Lund <maria.lund@konsult.example>",
        "Anders Berg <anders.berg@konsult.example>",
        "Bemanning vecka 12",
        """Hej Anders,

Johan Ek är sjukskriven resten av veckan, så vi behöver en ersättare i projektet.
Läkemedel: Alvedon
Han har bett om att vi inte sprider detta.

Fakturan ska skickas till Fjällbris Konsult AB, Storgatan 8, 252 21 Helsingborg.
Vi ses på kontoret på Kungsgatan på torsdag.

Sjukfrånvaron i branschen ökar enligt den senaste rapporten.

Hälsningar
Maria Lund
""",
    )
    write_fasit(
        "18_epost_sjukskrivning_sv.eml", "eml", "sv", "tune",
        [
            name("Johan Ek"),
            name("Maria Lund", 2),
            med("sjukskriven"),
            med("Alvedon"),
            co("Fjällbris Konsult AB"),
            addr("Storgatan 8, 252 21 Helsingborg", note="Firmaadresse"),
        ],
        [
            neg("Kungsgatan", "address", "Gate uten husnummer"),
            neg("Sjukfrånvaron", "medical", "Statistikk, ingen person"),
        ],
        "Svensk e-post: sykmelding, merket legemiddel, firmaadresse.",
    )


# ======================================================== 19. Prosjektstatus da (txt), tune
def doc19():
    text = """Projektstatus uge 11

Leverandør: Havbris Rådgivning ApS, CVR-nr. 29145377
Kontor: Nørregade 21, 3. th, 8000 Aarhus C

Mads Kjeldsen er sygemeldt med stress og vender tilbage efter påske.
Vi brugte Kafka Streams 3 og Spark 4 i løsningen, og sprint 7 blev afsluttet.
Kapitel 2 i rapporten beskriver arkitekturen.
Workshoppen holdes hos Kystnet A/S i Søndergade 5, 7100 Vejle.
"""
    (DOCS / "19_projektstatus_da.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "19_projektstatus_da.txt", "txt", "da", "tune",
        [
            name("Mads Kjeldsen"),
            co("Havbris Rådgivning ApS"),
            f("cvr_dk", "29145377"),
            co("Kystnet A/S"),
            addr("Nørregade 21, 3. th, 8000 Aarhus C"),
            addr("Søndergade 5, 7100 Vejle"),
            med("sygemeldt"),
        ],
        [
            neg("Kafka Streams 3", "address", "Teknologi og versjon"),
            neg("Kapitel 2", "address", "Kapittel"),
        ],
        "Dansk statusrapport: ApS, A/S, CVR, adresser med etasje, sygemelding.",
    )


# ======================================================== 20. Leverandørliste (xlsx), tune
def doc20():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Leverandører"
    ws.append(["Leverandør", "Adresse", "Kontaktperson", "Merknad"])
    for r in (
        ("Fjordlys Konsult AS", "Industriveien 8, 4033 Stavanger", "Siri Haugland", "Rammeavtale"),
        ("Granberg Data AB", "Drottninggatan 33, 111 51 Stockholm", "Erik Granberg", ""),
        ("Sundhavn IT ApS", "Vesterbrogade 14, 1620 København V", "Mette Lauridsen", "Ny 2026"),
        ("Ironbridge Software Ltd", "12 Mill Lane, Leeds LS1 4AB", "Paul Hughes", ""),
    ):
        ws.append(list(r))
    ws2 = wb.create_sheet("Fravær")
    ws2.append(["Ansatt", "Periode", "Diagnose"])
    for r in (
        ("Siri Haugland", "Uke 4-6", "Migrene"),
        ("Tor Aune", "Uke 9", "Ryggsmerter"),
    ):
        ws2.append(list(r))
    ws3 = wb.create_sheet("Versjoner")
    ws3.append(["Komponent", "Versjon"])
    ws3.append(["Gateway", "2"])
    ws3.append(["Allé-modulen", "3"])
    wb.save(DOCS / "20_leverandorliste.xlsx")
    write_fasit(
        "20_leverandorliste.xlsx", "xlsx", "nb", "tune",
        [
            co("Fjordlys Konsult AS"),
            co("Granberg Data AB"),
            co("Sundhavn IT ApS"),
            co("Ironbridge Software Ltd"),
            addr("Industriveien 8, 4033 Stavanger"),
            addr("Drottninggatan 33, 111 51 Stockholm"),
            addr("Vesterbrogade 14, 1620 København V"),
            addr("12 Mill Lane, Leeds LS1 4AB"),
            med("Migrene", note="Kolonne «Diagnose»"),
            med("Ryggsmerter", note="Kolonne «Diagnose»"),
            name("Siri Haugland", 2),
        ],
        [
            neg("Gateway", "address", "Komponentnavn"),
        ],
        "Regneark: leverandører med adresser i egne celler og fravær med diagnosekolonne.",
    )


# ======================================================== 21. Fagnotat nb (md), tune
def doc21():
    text = """# Erfaringsnotat: pasientflyt på sykehus

Løsningen gir sykehuset bedre oversikt over pasientflyt og ventetid. Modellen predikerer
risiko for diabetes basert på anonymiserte registerdata.

Kari Lunde ledet arbeidet med kreftregisteret, og Ola Brekke testet medisinering-modulen
i fase 2. Teamet holdt workshop om helse og arbeidsmiljø i Storgata-bygget.

## Teknisk

- API Gateway 2 og Kafka Streams 3
- Kapittel 4 beskriver integrasjonen mot journalsystemet
- Versjon 2.1 av pasientportalen ble levert i sprint 14
"""
    (DOCS / "21_fagnotat_helse_nb.md").write_text(text, encoding="utf-8")
    write_fasit(
        "21_fagnotat_helse_nb.md", "md", "nb", "tune",
        [name("Kari Lunde"), name("Ola Brekke")],
        [
            neg("diabetes", "medical", "Fagtema"),
            neg("medisinering", "medical", "Del av et produktnavn"),
            neg("API Gateway 2", "address", "Teknologi"),
            neg("Kapittel 4", "address", "Kapittel"),
        ],
        "Norsk fagnotat om helse-IT med navn: ingen helseopplysninger, adresser eller firma.",
    )


# ======================================================== 22. E-post en (eml), tune
def doc22():
    write_eml(
        "22_email_sick_leave_en.eml",
        "Rachel Owens <rachel.owens@delivery.example>",
        "Team <team@delivery.example>",
        "Cover for next week",
        """Hi all,

Sarah Mitchell is on sick leave until Friday after her surgery, so Tom will cover the
stand-ups.

Please send the March invoice to Greyhaven Data Ltd, PO Box 455, Leeds LS2 7HJ.

Reminders:
- The patient journey workshop is at 10:00 in room 3.
- Our hospital client wants the medication tracking dashboard by Q3.
- 5 Data Way is the name of our new reference architecture.

Thanks,
Rachel
""",
    )
    write_fasit(
        "22_email_sick_leave_en.eml", "eml", "en", "tune",
        [
            name("Sarah Mitchell"),
            med("sick leave"),
            med("surgery"),
            co("Greyhaven Data Ltd"),
            addr("PO Box 455, Leeds LS2 7HJ"),
        ],
        [
            neg("medication", "medical", "Produkt («medication tracking dashboard»)"),
            neg("5 Data Way", "address", "Navn på arkitektur"),
        ],
        "Engelsk e-post: sykefravær, firmaadresse med PO Box, helseord som produkt.",
    )


# ======================================================== 23. Presentasjon nb (pptx), tune
def doc23():
    from pptx import Presentation

    p = Presentation()
    for title, body in (
        ("Prosjekt Nordlys – status", "Kunde: Nordkyst Energi AS\nMøtested: Rådhusgata 5, 9008 Tromsø"),
        ("Fremdrift", "Fase 2 ferdig. Sprint 12 pågår. Kapittel 3 i leveransen er levert."),
        ("Bemanning", "Line Strand er gravid og går ut i permisjon i mai.\nErstatter: Even Moe"),
        ("Tjenester", "Hjemmesykepleie, legevakt og psykisk helse er med i kartleggingen."),
    ):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text = title
        s.placeholders[1].text = body
    p.save(DOCS / "23_presentasjon_nb.pptx")
    write_fasit(
        "23_presentasjon_nb.pptx", "pptx", "nb", "tune",
        [
            co("Nordkyst Energi AS"),
            addr("Rådhusgata 5, 9008 Tromsø"),
            med("gravid"),
            name("Line Strand"),
        ],
        [
            neg("Sprint 12", "address", "Sprint"),
            neg("Hjemmesykepleie", "medical", "Tjenesteområde, ingen person"),
        ],
        "Presentasjon: firma og møteadresse, graviditet, helsetjenester som tema.",
    )


# ======================================================== 24. Medarbeidersamtale nb (docx), holdout
def doc24():
    from docx import Document

    d = Document()
    d.add_heading("Referat fra medarbeidersamtale", level=1)
    d.add_paragraph("Medarbeider: Tore Vik. Leder: Hanne Aasen. Firma: Vestlandsdata AS")
    d.add_paragraph("Bosted: Fjellveien 3B, 5019 Bergen")
    d.add_paragraph("Tore Vik fortalte at han har fått diagnosen diabetes type 1 og bruker insulin.")
    d.add_paragraph("Teamet diskuterte diagnosen av ytelsesproblemene i API-et.")
    d.add_paragraph("Vi flytter til nye lokaler i Kanalveien i august.")
    d.save(DOCS / "24_medarbeidersamtale_nb.docx")
    write_fasit(
        "24_medarbeidersamtale_nb.docx", "docx", "nb", "holdout",
        [
            name("Tore Vik", 2),
            co("Vestlandsdata AS"),
            addr("Fjellveien 3B, 5019 Bergen"),
            med("diabetes"),
            med("insulin"),
        ],
        [
            neg("diagnosen av ytelsesproblemene", "medical", "IT-feilsøking"),
            neg("Kanalveien", "address", "Gate uten husnummer"),
        ],
        "Holdout: helse i medarbeidersamtale, bosted, firma, IT-bruk av «diagnose».",
    )


# ======================================================== 25. Legeerklæring sv (pdf), holdout
def doc25():
    write_pdf("25_intyg_sv.pdf", [
        ("h", "Intyg för arbetsgivare"),
        "Patient: Lena Holm",
        "Adress: Vasagatan 12, 411 24 Göteborg",
        "Diagnos: Lunginflammation",
        "Läkemedel: Kåvepenin",
        "Arbetsgivare: Göteborgs Hälsodata AB",
        "Rapporten om folkhälsa i Västra Götaland visar att diabetes ökar bland unga vuxna.",
    ])
    write_fasit(
        "25_intyg_sv.pdf", "pdf", "sv", "holdout",
        [
            name("Lena Holm"),
            addr("Vasagatan 12, 411 24 Göteborg"),
            med("Lunginflammation"),
            med("Kåvepenin"),
            co("Göteborgs Hälsodata AB"),
        ],
        [neg("diabetes", "medical", "Folkehelsestatistikk")],
        "Holdout: svensk legeerklæring med merkede felt.",
    )


# ======================================================== 26. Relocation note en (docx), holdout
def doc26():
    from docx import Document

    d = Document()
    d.add_heading("Relocation note", level=1)
    d.add_paragraph("Employee: Tom Parker, 27 Elm Avenue, Cambridge CB1 2AB")
    d.add_paragraph("Employer: Fernhill Software Ltd")
    d.add_paragraph("Tom Parker mentioned that he has asthma and carries an inhaler.")
    d.add_paragraph("I recovered from long covid in 2022 and can travel again.")
    d.add_paragraph("I led the cancer detection workstream for a research hospital.")
    d.add_paragraph("We migrated to Azure in 2024; region West Europe, Zone 2.")
    d.save(DOCS / "26_relocation_en.docx")
    write_fasit(
        "26_relocation_en.docx", "docx", "en", "holdout",
        [
            name("Tom Parker", 2),
            addr("27 Elm Avenue, Cambridge CB1 2AB"),
            co("Fernhill Software Ltd"),
            med("asthma"),
            med("long covid"),
        ],
        [
            neg("cancer detection", "medical", "Fagtema"),
            neg("Zone 2", "address", "Skysone"),
        ],
        "Holdout: engelsk notat med astma, egen helse i første person, fagtema.",
    )


# ======================================================== 27. E-post da (eml), holdout
def doc27():
    write_eml(
        "27_mail_indlagt_da.eml",
        "Jonas Friis <jonas.friis@team.example>",
        "Lene Dam <lene.dam@team.example>",
        "Peter",
        """Kære Lene,

Peter Holm er indlagt på hospital efter et uheld og er væk resten af måneden.
Lægemiddel: Panodil

Blomster kan sendes til Vestergade 7, 1456 København K.
Fakturaer går stadig til Kystlys IT ApS.

Sygefraværet i afdelingen er faldet siden sidste år.

Hilsen
Jonas
""",
    )
    write_fasit(
        "27_mail_indlagt_da.eml", "eml", "da", "holdout",
        [
            name("Peter Holm"),
            med("indlagt på hospital"),
            med("Panodil"),
            addr("Vestergade 7, 1456 København K"),
            co("Kystlys IT ApS"),
        ],
        [neg("Sygefraværet", "medical", "Statistikk, ingen person")],
        "Holdout: dansk e-post med innleggelse, legemiddel, adresse og firma.",
    )


if __name__ == "__main__":
    for fn in (doc16, doc17, doc18, doc19, doc20, doc21, doc22, doc23, doc24, doc25, doc26, doc27):
        fn()
    print("Skrev dokument 16-27 til", OUT)
