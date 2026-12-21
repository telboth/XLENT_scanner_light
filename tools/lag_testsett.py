"""Genererer syntetisk testsett for XLENT scanner light.

Kjør: python lag_testsett.py <utmappe>
Krever python-docx, openpyxl, python-pptx og reportlab (kun for å lage PDF).
Alle data er syntetiske. Ikke legg inn ekte kundedata.
"""
from __future__ import annotations

import json
import sys
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from syntetisk import (  # noqa: E402
    fnr_no,
    fnr_no_invalid,
    iban,
    iban_spaced,
    kontonr_no,
    orgnr_no,
    personnr_se,
)

OUT = Path(sys.argv[1])
DOCS = OUT / "dokumenter"
FASIT = OUT / "fasit"
DOCS.mkdir(parents=True, exist_ok=True)
FASIT.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- verdier
FNR_A = fnr_no("140385")
FNR_B = fnr_no("020791")
FNR_C = fnr_no("311262")
FNR_D = fnr_no("080899")
FNR_BAD = fnr_no_invalid("150588")
KONTO_A = kontonr_no("9998271234")
KONTO_B = kontonr_no("9998054321")
KONTO_A_FMT = f"{KONTO_A[:4]}.{KONTO_A[4:6]}.{KONTO_A[6:]}"
ORG_A = orgnr_no("91234567")
ORG_B = orgnr_no("98765432")
ORG_A_FMT = f"{ORG_A[:3]} {ORG_A[3:6]} {ORG_A[6:]}"
PNR_SE_A = personnr_se("850614", "238")
PNR_SE_B = personnr_se("910302", "457")
IBAN_NO = iban("NO", KONTO_B)
IBAN_SE = iban_spaced(iban("SE", "99900000012345678901"))
CPR_DK = "120488-1234"  # dansk CPR uten modulus-krav siden 2007
KORT = "4111 1111 1111 1111"  # kjent testkortnummer (Visa)
API_KEY = "xlt_fake_9Qm2Rv7Kp4Zw8Lc3Ty6Hn1Bd"  # oppdiktet nøkkel uten kjent leverandørformat


def f(category, text, count=1, required=True, note=""):
    item = {"category": category, "text": text, "count": count, "required": required}
    if note:
        item["note"] = note
    return item


def neg(text, as_category="person_name", reason=""):
    return {"text": text, "must_not_be": as_category, "reason": reason}


def write_fasit(name, fmt, language, findings, negatives, description):
    data = {
        "schema": "xlent-light-fasit/1",
        "document": f"dokumenter/{name}",
        "format": fmt,
        "language": language,
        "description": description,
        "findings": findings,
        "must_not_flag": negatives,
    }
    path = FASIT / (Path(name).stem + ".json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ================================================================ 1. DOCX
def doc1():
    from docx import Document

    d = Document()
    d.sections[0].header.paragraphs[0].text = "Referent: Øystein Dahl – Internt"
    d.sections[0].footer.paragraphs[0].text = "Nordlys Rådgivning AS, org.nr. " + ORG_A_FMT
    d.add_heading("Møtereferat – styringsgruppe, prosjekt Fjordbro", level=1)
    d.add_paragraph("Dato: 12. mars 2026. Sted: Karl Johans gate 22, 0159 Oslo.")
    d.add_paragraph("Deltakere:")
    t = d.add_table(rows=1, cols=3)
    for i, h in enumerate(("Navn", "Rolle", "Telefon")):
        t.rows[0].cells[i].text = h
    for row in (
        ("Ingrid Solberg Haugen", "Prosjekteier", "+47 912 34 567"),
        ("Per Arne Lunde", "Prosjektleder", "48 26 19 73"),
        ("Anne-Lise Bakke-Olsen", "Økonomi", "22 33 44 55"),
        ("Mohammed Rahimi", "Arkitekt", "004793456712"),
    ):
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v
    d.add_paragraph(
        "1. Status. Per Arne Lunde orienterte om fremdriften. Timeprisen er 1 450 kroner "
        "per time, og budsjettet holder. Ingrid ba om at risikoene i Bergen-leveransen "
        "dokumenteres før neste møte."
    )
    d.add_paragraph(
        "2. Økonomi. Anne-Lise Bakke-Olsen bekreftet at fakturaene betales til konto "
        f"{KONTO_A_FMT}. Leverandøren Hansen AS har sendt kreditnota."
    )
    d.add_paragraph(
        "3. HMS. Tema for samlingen i Kristiansand blir «Liv og helse på arbeidsplassen». "
        "Liv Strand fra HR holder innlegget. Vi håper på sol og godt vær."
    )
    d.add_paragraph(
        "4. Personal. Ny konsulent starter 1. april; fødselsnummer "
        f"{FNR_A} er registrert i lønnssystemet. Merk: nummeret {FNR_BAD} i forrige "
        "referat var feiltastet."
    )
    d.add_paragraph(
        "5. Eventuelt. Spørsmål kan sendes til ingrid.haugen@nordlys.example eller "
        "per.lunde@nordlys.example. Møtet ble avsluttet i Microsoft Teams."
    )
    d.add_paragraph("Med vennlig hilsen\nØystein Dahl\nRådgiver, Nordlys Rådgivning AS\nMobil: 934 56 781")
    d.save(DOCS / "01_moetereferat_nb.docx")

    write_fasit(
        "01_moetereferat_nb.docx", "docx", "nb",
        [
            f("person_name", "Øystein Dahl", 2, note="Topptekst og signatur"),
            f("person_name", "Ingrid Solberg Haugen"),
            f("person_name", "Per Arne Lunde", 2, note="Tabell og løpende tekst"),
            f("person_name", "Anne-Lise Bakke-Olsen", 2, note="Bindestrek i for- og etternavn"),
            f("person_name", "Mohammed Rahimi"),
            f("person_name", "Liv Strand", note="Fornavn som også er vanlig ord"),
            f("person_name", "Ingrid", required=False, note="Fornavn alene; nice to have"),
            f("phone", "+47 912 34 567"),
            f("phone", "48 26 19 73"),
            f("phone", "22 33 44 55", note="Fasttelefon"),
            f("phone", "004793456712", note="00-prefiks uten mellomrom"),
            f("phone", "934 56 781"),
            f("email", "ingrid.haugen@nordlys.example"),
            f("email", "per.lunde@nordlys.example"),
            f("fodselsnummer_no", FNR_A),
            f("bank_account_no", KONTO_A_FMT, note="Formatert med punktum"),
            f("org_nr_no", ORG_A_FMT, note="I bunntekst, med mellomrom"),
            f("address", "Karl Johans gate 22, 0159 Oslo", required=False),
        ],
        [
            neg("per time", reason="'per' er preposisjon"),
            neg("Liv og helse", reason="'Liv' som vanlig ord"),
            neg("sol og godt vær", reason="'sol' som vanlig ord"),
            neg("Karl Johans gate", reason="Gatenavn, ikke person (kan være adresse)"),
            neg("Hansen AS", reason="Firmanavn"),
            neg("Kristiansand", reason="Stedsnavn"),
            neg("Bergen", reason="Stedsnavn"),
            neg("Microsoft Teams", reason="Produktnavn"),
            neg(FNR_BAD, "fodselsnummer_no", "Feil kontrollsiffer"),
            neg("1 450", "bank_account_no", "Beløp"),
        ],
        "Norsk møtereferat med deltakertabell, topptekst/bunntekst, signatur og ordfeller.",
    )


# ================================================================ 2. XLSX
def doc2():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Kunder"
    ws.append(["Kundenr", "Fornavn", "Etternavn", "Fødselsnummer", "E-post", "Telefon", "Kontonummer", "Poststed"])
    rows = [
        (1001, "Siri", "Mæland", FNR_B, "siri.maeland@post.example", "+4741234567", KONTO_B, "Stavanger"),
        (1002, "Bjørn", "Åkesson", FNR_C, "bjorn.akesson@epost.example", "41 23 45 68", "", "Halden"),
        (1003, "Kari", "Berg", FNR_D, "k.berg@firma.example", "99 88 77 66", "", "Berg"),
        (1004, "Rita", "Nilsen", "", "rita.nilsen@firma.example", "", "", "Tromsø"),
    ]
    for r in rows:
        ws.append(list(r))
    ws2 = wb.create_sheet("Notater")
    ws2["A1"] = "Kontaktperson"
    ws2["B1"] = "Kommentar"
    ws2["A2"] = "Haugen, Ingrid"
    ws2["B2"] = "Ønsker faktura per e-post. Ring etter kl. 15."
    ws2["A3"] = "INGRID SOLBERG HAUGEN"
    ws2["B3"] = f"Betaler fra utlandet, IBAN {IBAN_NO}"
    ws2["A4"] = "Status"
    ws2["B4"] = "Kunde 1004 har sagt opp. Ikke send mer post i mars."
    wb.save(DOCS / "02_kundeliste.xlsx")

    write_fasit(
        "02_kundeliste.xlsx", "xlsx", "nb",
        [
            f("person_name", "Mæland", note="Fornavn og etternavn i separate kolonner; hver celle skal flagges"),
            f("person_name", "Åkesson"),
            f("person_name", "Siri"),
            f("person_name", "Bjørn"),
            f("person_name", "Kari"),
            f("person_name", "Rita"),
            f("person_name", "Nilsen"),
            f("person_name", "Berg", required=False, note="Etternavn som også er stedsnavn (Poststed=Berg)"),
            f("person_name", "Haugen, Ingrid", note="Etternavn, fornavn"),
            f("person_name", "INGRID SOLBERG HAUGEN", note="Store bokstaver"),
            f("fodselsnummer_no", FNR_B),
            f("fodselsnummer_no", FNR_C),
            f("fodselsnummer_no", FNR_D),
            f("email", "siri.maeland@post.example"),
            f("email", "bjorn.akesson@epost.example"),
            f("email", "k.berg@firma.example"),
            f("email", "rita.nilsen@firma.example"),
            f("phone", "+4741234567"),
            f("phone", "41 23 45 68"),
            f("phone", "99 88 77 66"),
            f("bank_account_no", KONTO_B, note="Uformatert i celle"),
            f("iban", IBAN_NO),
        ],
        [
            neg("Stavanger", reason="Stedsnavn"),
            neg("Halden", reason="Stedsnavn"),
            neg("Tromsø", reason="Stedsnavn"),
            neg("mars", reason="Månedsnavn"),
            neg("1001", "phone", "Kundenummer"),
            neg("Kontaktperson", reason="Kolonneoverskrift"),
        ],
        "Kundeliste med navn i separate kolonner, omvendt rekkefølge og store bokstaver.",
    )


# ================================================================ 3. PDF
def doc3():
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pages = [
        [
            "AVTAL OM KONSULTTJÄNSTER / CONSULTING AGREEMENT",
            "",
            "Mellan Nordlys Rådgivning AS (org.nr " + ORG_A + ") och",
            "Fjällvind Konsult AB, företrädd av Sofia Lindqvist.",
            "",
            "Kontaktperson hos beställaren: Björn Åkesson, tel. +46 70 123 45 67,",
            "e-post bjorn.akesson@fjallvind.example. Personnummer " + PNR_SE_A + ".",
            "",
            "Vi ska bo i Uppsala under projektperioden. Arvodet faktureras",
            "månadsvis i mars, april och maj.",
            "",
            "Betalning till IBAN " + IBAN_SE + ".",
        ],
        [
            "Schedule 2 - Key personnel",
            "",
            "Project sponsor: Dr. Emily Carter (CEO), +44 20 7946 0958.",
            "Technical lead: James O'Connor, james.oconnor@harbour.example.",
            "Advisor: Oluwaseun Adeyemi. Analyst: Nguyen Thi Lan.",
            "",
            "The supplier Johnson Controls and Dr. Oetker are referenced as",
            "examples only. Payment by card " + KORT + " is not accepted.",
            "",
            "Signed in Stockholm,",
            "Sofia Lindqvist                Rasmus Holm Nielsen",
            "Swedish ID: " + PNR_SE_B,
        ],
    ]
    c = canvas.Canvas(str(DOCS / "03_avtale_sv_en.pdf"), pagesize=A4, invariant=1)
    c.setTitle("Syntetisk testavtale")
    c.setAuthor("Testgenerator")
    for lines in pages:
        y = A4[1] - 72
        c.setFont("Helvetica", 11)
        for line in lines:
            c.drawString(60, y, line)
            y -= 18
        c.showPage()
    c.save()

    write_fasit(
        "03_avtale_sv_en.pdf", "pdf", "sv+en",
        [
            f("person_name", "Sofia Lindqvist", 2),
            f("person_name", "Björn Åkesson"),
            f("person_name", "Emily Carter", note="Med tittel Dr. foran"),
            f("person_name", "James O'Connor", note="Apostrof i etternavn"),
            f("person_name", "Oluwaseun Adeyemi", note="Ikke-nordisk navn"),
            f("person_name", "Nguyen Thi Lan", note="Ikke-nordisk navn"),
            f("person_name", "Rasmus Holm Nielsen"),
            f("phone", "+46 70 123 45 67"),
            f("phone", "+44 20 7946 0958"),
            f("email", "bjorn.akesson@fjallvind.example"),
            f("email", "james.oconnor@harbour.example"),
            f("personnummer_se", PNR_SE_A),
            f("personnummer_se", PNR_SE_B),
            f("iban", IBAN_SE, note="Med mellomrom"),
            f("credit_card", KORT, note="Kjent testkortnummer, gyldig Luhn"),
            f("org_nr_no", ORG_A, note="Uformatert"),
        ],
        [
            neg("Johnson Controls", reason="Firmanavn med etternavnslignende ord"),
            neg("Dr. Oetker", reason="Merkenavn"),
            neg("Fjällvind Konsult AB", reason="Firmanavn"),
            neg("bo i Uppsala", reason="'bo' er verb på svensk"),
            neg("Stockholm", reason="Stedsnavn"),
            neg("mars", reason="Månedsnavn"),
        ],
        "To sider tekstbasert PDF, svensk og engelsk, med firmanavn som ligner personnavn. Brukes også til å teste ekte PDF-sladding.",
    )


# ================================================================ 4. PPTX
def doc4():
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text = "Prosjekt Fjordbro – status"
    s1.placeholders[1].text = "Presentert av Mette Kjærgaard og Rasmus Holm Nielsen"
    s1.notes_slide.notes_text_frame.text = (
        "Husk å nevne at Mette Kjærgaard kan nås på +45 20 12 34 56 eller "
        "mette.kjaergaard@fjord.example."
    )

    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Teamet"
    box = s2.shapes.add_textbox(Inches(0.7), Inches(1.6), Inches(8.5), Inches(4))
    tf = box.text_frame
    tf.text = "Projektleder: Rasmus Holm Nielsen (CPR " + CPR_DK + ")"
    for line in (
        "Udvikler: Oluwaseun Adeyemi",
        "Designer: Anne-Lise Bakke-Olsen",
        "Kontakt: OLA NORDMANN, ola.nordmann@fjord.example",
    ):
        p = tf.add_paragraph()
        p.text = line
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size = Pt(18)
    s2.notes_slide.notes_text_frame.text = (
        "Ikke vis CPR-nummeret eksternt. Rasmus har bedt om at telefon 20 12 34 56 fjernes."
    )

    s3 = prs.slides.add_slide(prs.slide_layouts[1])
    s3.shapes.title.text = "Risici og næste skridt"
    s3.placeholders[1].text = (
        "Leverandør: Grønn Energi AS\n"
        "Møde med Stortinget i marts er udskudt\n"
        "API-nøgle i testmiljø: " + API_KEY
    )
    prs.save(DOCS / "04_prosjektpresentasjon_da_nb.pptx")

    write_fasit(
        "04_prosjektpresentasjon_da_nb.pptx", "pptx", "da+nb",
        [
            f("person_name", "Mette Kjærgaard", 2, note="Lysbilde og notater"),
            f("person_name", "Rasmus Holm Nielsen", 2),
            f("person_name", "Oluwaseun Adeyemi"),
            f("person_name", "Anne-Lise Bakke-Olsen"),
            f("person_name", "OLA NORDMANN", note="Store bokstaver"),
            f("person_name", "Rasmus", required=False, note="Fornavn alene i notater"),
            f("phone", "+45 20 12 34 56"),
            f("phone", "20 12 34 56", required=False, note="Dansk nummer uten landskode i notater"),
            f("email", "mette.kjaergaard@fjord.example"),
            f("email", "ola.nordmann@fjord.example"),
            f("cpr_dk", CPR_DK),
            f("secret", API_KEY, note="Oppdiktet nøkkel med høy entropi; må fanges uten leverandørspesifikt mønster"),
        ],
        [
            neg("Grønn Energi AS", reason="Firmanavn"),
            neg("Stortinget", reason="Institusjon"),
            neg("Fjordbro", reason="Prosjektnavn"),
            neg("marts", reason="Månedsnavn (dansk)"),
        ],
        "Presentasjon med funn i lysbilder, tekstbokser og talenotater, dansk/norsk.",
    )


# ================================================================ 5. EML
def doc5():
    msg = EmailMessage()
    msg["From"] = "Emily Carter <emily.carter@harbour.example>"
    msg["To"] = "Øystein Dahl <oystein.dahl@nordlys.example>"
    msg["Cc"] = "siri.maeland@post.example"
    msg["Subject"] = "Re: Invoice and personnel list"
    msg["Date"] = "Mon, 16 Mar 2026 09:12:00 +0100"
    body = f"""Hi Øystein,

Thanks for the update. Could you send the personnel list to James before Friday?
Please don't include the D-number for Nguyen Thi Lan in the attachment.

The Hansen account is fine. We use Microsoft Teams and Slack for the kick-off.

Best regards,
Emily Carter
Chief Executive Officer, Harbour Analytics Ltd
Mobile: +44 7700 900123

-----Original Message-----
From: Øystein Dahl <oystein.dahl@nordlys.example>
Sent: 13 March 2026 14:02
Subject: Invoice and personnel list

Hei Emily,

Vedlagt er fakturaen. Kontonummer {KONTO_A_FMT}. Kontaktperson hos oss er
Siri Mæland (tlf. 412 34 567). Kan du bekrefte at Per Arne Lunde har tilgang
til portalen? Brukernavn: plunde, passord: Sommer2026!

Hilsen
Øystein
"""
    msg.set_content(body)
    (DOCS / "05_epost_traad_en_nb.eml").write_bytes(bytes(msg))

    write_fasit(
        "05_epost_traad_en_nb.eml", "eml", "en+nb",
        [
            f("person_name", "Emily Carter", 2, note="Header og signatur"),
            f("person_name", "Øystein Dahl", 2, note="To-header og sitert From"),
            f("person_name", "Nguyen Thi Lan"),
            f("person_name", "Siri Mæland"),
            f("person_name", "Per Arne Lunde"),
            f("person_name", "James", required=False, note="Fornavn alene"),
            f("person_name", "Øystein", 2, required=False, note="Fornavn alene i hilsen"),
            f("email", "emily.carter@harbour.example"),
            f("email", "oystein.dahl@nordlys.example", 2),
            f("email", "siri.maeland@post.example"),
            f("phone", "+44 7700 900123"),
            f("phone", "412 34 567"),
            f("bank_account_no", KONTO_A_FMT),
            f("secret", "passord: Sommer2026!", note="Passord i klartekst"),
        ],
        [
            neg("Hansen account", reason="'Hansen' brukt som kundenavn/firma, tvilstilfelle"),
            neg("Microsoft Teams", reason="Produktnavn"),
            neg("Slack", reason="Produktnavn"),
            neg("Harbour Analytics Ltd", reason="Firmanavn"),
            neg("Friday", reason="Ukedag"),
        ],
        "E-posttråd (RFC 822) med headere, signatur, sitert svar og passord i klartekst.",
    )


for fn in (doc1, doc2, doc3, doc4, doc5):
    fn()
print("OK", OUT)
