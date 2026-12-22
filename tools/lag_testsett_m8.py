"""Genererer dokument 33-38: fødselsdato og etnisitet, med rene fagtekster.

Kjør: uv run python tools/lag_testsett_m8.py testdata

Alt er oppdiktet. Skrevet før reglene ble laget:
- "tune": 33-35 og 38
- "holdout": 36-37 (skal ikke brukes til justering)

Bruker 22.12: få falske treff er viktigere enn å fange alt. Datoer uten ledetekst og
nasjonaliteter eller språk i vanlig forretningstekst skal ikke gi funn.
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
COMPLETE = ["birth_date", "ethnicity"]


def f(category, text, count=1, required=True, note=""):
    item = {"category": category, "text": text, "count": count, "required": required}
    if note:
        item["note"] = note
    return item


def bd(text, count=1, note=""):
    return f("birth_date", text, count, note=note)


def eth(text, count=1, note=""):
    return f("ethnicity", text, count, note=note)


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
    (FASIT / (Path(file).stem + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                                     encoding="utf-8")


def write_pdf(file, lines):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(DOCS / file), pagesize=A4, invariant=1)
    y = 800
    for line in lines:
        style, text = line if isinstance(line, tuple) else ("p", line)
        c.setFont("Helvetica-Bold" if style == "h" else "Helvetica", 14 if style == "h" else 10.5)
        for w in ([text] if style == "h" else textwrap.wrap(text, 95) or [""]):
            c.drawString(56, y, w)
            y -= 18 if style == "h" else 14
        y -= 6
    c.save()


# ======================================================== 33. CV nb (docx), tune
def doc33():
    from docx import Document

    d = Document()
    d.add_heading("CV – Ola Nordli", level=1)
    d.add_paragraph("Ola Nordli, f. 12.07.1979, Trondheim")
    d.add_paragraph("Ola er av somalisk opprinnelse og snakker somali, norsk og engelsk.")
    d.add_heading("Erfaring", level=2)
    d.add_paragraph("Prosjektet startet 14.03.2024 og leveransen var 01.06.2025.")
    d.add_paragraph("Kunden er et norsk selskap med kontorer i Bergen og Stavanger.")
    d.add_paragraph("Andelen med innvandrerbakgrunn i Norge er rundt 20 prosent, ifølge statistikken.")
    d.add_paragraph("Tjenesten ble født ut av et behov for raskere rapportering.")
    d.save(DOCS / "33_cv_fodt_nb.docx")
    write_fasit(
        "33_cv_fodt_nb.docx", "docx", "nb", "tune",
        [
            f("person_name", "Ola Nordli", 2, required=False),
            bd("12.07.1979", note="«f.» foran dato"),
            eth("somalisk opprinnelse"),
        ],
        [
            neg("14.03.2024", "birth_date", "Prosjektdato"),
            neg("norsk selskap", "ethnicity", "Selskapets nasjonalitet"),
            neg("innvandrerbakgrunn", "ethnicity", "Statistikk, ingen person"),
            neg("somali, norsk og engelsk", "ethnicity", "Språk"),
        ],
        "Norsk CV: «f.» + dato, opprinnelse knyttet til person, datoer og nasjonalitet som skal være rene.",
    )


# ======================================================== 34. Personalskjema en (pdf), tune
def doc34():
    write_pdf("34_staff_form_en.pdf", [
        ("h", "Staff details"),
        "Name: Hannah Price",
        "Date of birth: 02/11/1988",
        "Ethnic origin: Kurdish",
        "Emergency contact: Leo Price, born on 21 May 1972.",
        "I am an ethnic Norwegian and moved to London in 2015.",
        ("h", "Company"),
        "We serve Norwegian and Swedish clients. The report is in English.",
        "Release date: 02/11/2025. The office opened on 21 May 2019.",
        "Our ethnic diversity statistics show that 23 percent of staff were born outside the UK.",
    ])
    write_fasit(
        "34_staff_form_en.pdf", "pdf", "en", "tune",
        [
            f("person_name", "Hannah Price", required=False),
            bd("02/11/1988"),
            bd("21 May 1972"),
            eth("Kurdish", note="Merket felt"),
            eth("ethnic Norwegian", note="Første person"),
        ],
        [
            neg("02/11/2025", "birth_date", "Utgivelsesdato"),
            neg("21 May 2019", "birth_date", "Kontoråpning"),
            neg("Norwegian and Swedish clients", "ethnicity", "Kundenes nasjonalitet"),
            neg("ethnic diversity", "ethnicity", "Statistikk"),
            neg("English", "ethnicity", "Språk"),
        ],
        "Engelsk personalskjema: merkede felt og «born on», med datoer og nasjonaliteter som skal være rene.",
    )


# ======================================================== 35. E-post sv (eml), tune
def doc35():
    msg = EmailMessage()
    msg["From"] = "Eva Lind <eva.lind@hr.example>"
    msg["To"] = "Per Sund <per.sund@hr.example>"
    msg["Subject"] = "Ny medarbetare"
    msg["Date"] = "Fri, 13 Mar 2026 10:00:00 +0100"
    msg.set_content("""Hej Per,

Vår nya kollega Amira Holm är född 1992-04-18 och börjar den 2026-04-20.
Hon har romsk bakgrund och vill gärna bidra i nätverket för mångfald.

Mötet med kunden hålls 2026-04-18. Rapporten finns i svensk och finsk version,
och vi har många finska kunder.

Hälsningar
Eva
""")
    (DOCS / "35_epost_ny_kollega_sv.eml").write_bytes(bytes(msg))
    write_fasit(
        "35_epost_ny_kollega_sv.eml", "eml", "sv", "tune",
        [
            f("person_name", "Amira Holm", required=False),
            bd("1992-04-18", note="«född»"),
            eth("romsk bakgrund", note="Pronomen «Hon»"),
        ],
        [
            neg("2026-04-20", "birth_date", "Startdato"),
            neg("finska kunder", "ethnicity", "Kunder"),
            neg("svensk och finsk version", "ethnicity", "Språkversjon"),
        ],
        "Svensk e-post: «född» + dato, bakgrunn knyttet til person, datoer og språk som skal være rene.",
    )


# ======================================================== 36. Notat da (txt), holdout
def doc36():
    text = """Personalenotat

Jens Mølgaard er født den 5. august 1981 i Aalborg.
Han er af tyrkisk herkomst og taler tyrkisk og dansk.

Leveringsdato: 05.08.2026. Vi har både danske og norske kunder, og
manualen findes på tysk.
"""
    (DOCS / "36_personalenotat_da.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "36_personalenotat_da.txt", "txt", "da", "holdout",
        [
            f("person_name", "Jens Mølgaard", required=False),
            bd("5. august 1981"),
            eth("tyrkisk herkomst"),
        ],
        [
            neg("05.08.2026", "birth_date", "Leveringsdato"),
            neg("danske og norske kunder", "ethnicity", "Kunder"),
        ],
        "Holdout: dansk notat med fødselsdato og herkomst.",
    )


# ======================================================== 37. Kandidat en (md), holdout
def doc37():
    text = """# Candidate summary

Name: Samuel Okafor
DOB: 1990-02-03

Samuel is of Nigerian descent and grew up in Leeds.

Our Nigerian subsidiary was founded on 3 February 2001. French and German translations of the
handbook are available, and the onboarding date is 2026-05-04.
"""
    (DOCS / "37_candidate_en.md").write_text(text, encoding="utf-8")
    write_fasit(
        "37_candidate_en.md", "md", "en", "holdout",
        [
            f("person_name", "Samuel Okafor", required=False),
            bd("1990-02-03"),
            eth("Nigerian descent"),
        ],
        [
            neg("Nigerian subsidiary", "ethnicity", "Datterselskap"),
            neg("3 February 2001", "birth_date", "Stiftelsesdato"),
            neg("2026-05-04", "birth_date", "Oppstartsdato"),
        ],
        "Holdout: engelsk kandidatsammendrag med DOB og herkomst.",
    )


# ======================================================== 38. Personalliste (xlsx), tune
def doc38():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Ansatte"
    ws.append(["Navn", "Fødselsdato", "Startdato", "Avdeling"])
    ws.append(["Kari Myhre", "03.09.1984", "01.02.2020", "Analyse"])
    ws.append(["Jonas Lie", "17.12.1991", "15.08.2022", "Utvikling"])
    wb.save(DOCS / "38_personalliste.xlsx")
    write_fasit(
        "38_personalliste.xlsx", "xlsx", "nb", "tune",
        [
            bd("03.09.1984", note="Kolonne «Fødselsdato»"),
            bd("17.12.1991"),
        ],
        [
            neg("01.02.2020", "birth_date", "Startdato-kolonne"),
            neg("15.08.2022", "birth_date", "Startdato-kolonne"),
        ],
        "Regneark med kolonnene Fødselsdato og Startdato.",
    )


if __name__ == "__main__":
    for fn in (doc33, doc34, doc35, doc36, doc37, doc38):
        fn()
    print("Skrev dokument 33-38 til", OUT)
