"""Genererer milepæl 5-testsettet (dokument 06-15) for XLENT scanner light.

Kjør: uv run python tools/lag_testsett_m5.py testdata
Krever python-docx, openpyxl, python-pptx og reportlab (kun for å lage PDF).

Alle data er syntetiske. Ikke legg inn ekte kundedata eller navngitte virksomheter.

Settet har to deler (feltet "split" i fasit):
- "tune": brukes når vektene justeres (06-12).
- "holdout": 13-15. Skrevet før justeringen startet og skal IKKE brukes til å justere
  vekter eller lister. Tallet herfra er det ærlige målet på hvor godt modellen
  generaliserer. Endres et holdout-dokument, må det erstattes av et nytt som ikke
  er sett av den som justerer.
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


def f(category, text, count=1, required=True, note=""):
    item = {"category": category, "text": text, "count": count, "required": required}
    if note:
        item["note"] = note
    return item


def name(text, count=1, required=True, note=""):
    return f("person_name", text, count, required, note)


def neg(text, as_category="person_name", reason=""):
    return {"text": text, "must_not_be": as_category, "reason": reason}


def write_fasit(file, fmt, language, split, findings, negatives, description):
    data = {
        "schema": "xlent-light-fasit/1",
        "document": f"dokumenter/{file}",
        "format": fmt,
        "language": language,
        "split": split,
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


# ======================================================== 06. CV nb (docx)
def doc06():
    from docx import Document

    d = Document()
    d.add_heading("CV – Henrik Aasland Bøe", level=1)
    d.add_paragraph("Seniorkonsulent, data og analyse")
    d.add_paragraph("E-post: henrik.boe@konsulent.example · Mobil: 916 42 873")
    d.add_heading("SAMMENDRAG", level=2)
    d.add_paragraph(
        "Henrik har tolv års erfaring med dataplattformer, maskinlæring og rådgivning. "
        "Han har bygget løsninger med Delta Lake, Apache Spark, Azure Data Factory og "
        "Databricks, og trent modeller med Random Forest, Gradient Boosting og "
        "Logistic Regression."
    )
    d.add_heading("NØKKELKOMPETANSE", level=2)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "Område"
    t.rows[0].cells[1].text = "Teknologi"
    for a, b in (
        ("Dataplattform", "Delta Lake, Unity Catalog, Data Vault"),
        ("Maskinlæring", "Random Forest, XGBoost, Neural Networks"),
        ("Skytjenester", "Azure Synapse, Event Hubs, Power BI"),
        ("Metode", "Scrum, Kanban, Domain Driven Design"),
    ):
        cells = t.add_row().cells
        cells[0].text, cells[1].text = a, b
    d.add_heading("PROSJEKTERFARING", level=2)
    d.add_paragraph(
        "2023–2025 Kunde i energisektoren, Stavanger. Rolle: Løsningsarkitekt. "
        "Prosjektleder Kristin Myhre Eide var oppdragsgiver. Henrik etablerte en "
        "Lakehouse-arkitektur med Medallion Architecture og Change Data Capture."
    )
    d.add_paragraph(
        "2021–2023 Offentlig etat, Oslo. Rolle: Dataingeniør. Arbeidet tett med "
        "Fagansvarlig Tariq Mahmood og produkteier Sunniva Lie. Innførte Great "
        "Expectations for datakvalitet og Apache Airflow for orkestrering."
    )
    d.add_paragraph(
        "2019–2021 Konsulentselskap, Bergen og Southern California. Rolle: Utvikler. "
        "Leverte prediktive modeller for vedlikehold i Western Australia og Northern Ireland."
    )
    d.add_heading("UTDANNING", level=2)
    d.add_paragraph("2012–2017 Master i informatikk, Universitetet i Bergen. Veileder: professor Marit Østby.")
    d.add_heading("REFERANSER", level=2)
    d.add_paragraph("Kristin Myhre Eide, tlf. 951 22 384")
    d.add_paragraph("JONAS WIIK, avdelingsleder")
    d.save(DOCS / "06_cv_data_nb.docx")

    write_fasit(
        "06_cv_data_nb.docx", "docx", "nb", "tune",
        [
            name("Henrik Aasland Bøe", note="Overskrift i CV"),
            name("Henrik", 2, required=False, note="Fornavn alene; fullt navn finnes"),
            name("Kristin Myhre Eide", 2, note="Tittel foran + referanse"),
            name("Tariq Mahmood", note="Tittel med stor forbokstav foran"),
            name("Sunniva Lie", note="Etternavn som også er vanlig ord"),
            name("Marit Østby", note="Etter 'professor'"),
            name("JONAS WIIK", note="STORE BOKSTAVER"),
            f("email", "henrik.boe@konsulent.example"),
            f("phone", "916 42 873"),
            f("phone", "951 22 384"),
        ],
        [
            neg("Delta Lake", reason="Teknologi"),
            neg("Random Forest", reason="Algoritme"),
            neg("Gradient Boosting", reason="Algoritme"),
            neg("Logistic Regression", reason="Algoritme"),
            neg("Apache Spark", reason="Teknologi"),
            neg("Unity Catalog", reason="Teknologi"),
            neg("Data Vault", reason="Metode"),
            neg("Neural Networks", reason="Teknologi"),
            neg("Event Hubs", reason="Teknologi"),
            neg("Domain Driven Design", reason="Metode"),
            neg("Medallion Architecture", reason="Metode"),
            neg("Change Data Capture", reason="Metode"),
            neg("Great Expectations", reason="Verktøy"),
            neg("Apache Airflow", reason="Verktøy"),
            neg("Southern California", reason="Sted"),
            neg("Western Australia", reason="Sted"),
            neg("Northern Ireland", reason="Sted"),
            neg("SAMMENDRAG", reason="Overskrift"),
            neg("NØKKELKOMPETANSE", reason="Overskrift"),
            neg("PROSJEKTERFARING", reason="Overskrift"),
            neg("Universitetet i Bergen", reason="Institusjon"),
        ],
        "Norsk CV med mange fagbegreper, overskrifter i versaler, titler foran navn og referanser.",
    )


# ======================================================== 07. CV en (pdf)
def doc07():
    lines = [
        ("h", "Curriculum Vitae - Olivia Grant"),
        "Lead Data Scientist | olivia.grant@mail.example | +44 7700 900456",
        ("h", "PROFILE"),
        "Olivia is a data scientist with experience in Natural Language Processing,",
        "Computer Vision and Time Series Forecasting.",
        "She has worked with Hugging Face Transformers, Scikit Learn and Spark Streaming.",
        "Projects across Greater London and the Midwest.",
        ("h", "EXPERIENCE"),
        "2022-2025 Retail analytics firm, Manchester.",
        "Reported to Chief Data Officer Daniel Whitfield.",
        "Built a recommender based on Matrix Factorization and Random Forest models.",
        "2019-2022 Insurance company, Leeds. Worked with Hannah Okafor and Will Thornton",
        "on fraud detection with Isolation Forest and Gradient Boosted Trees.",
        "2017-2019 Research assistant to Dr. Priya Raman, University of Edinburgh.",
        "Topic: Hidden Markov Models for speech in Northern England dialects.",
        ("h", "SKILLS"),
        "Python, Delta Lake, Power BI, Snowflake, Azure Machine Learning, Amazon Web Services.",
        ("h", "REFERENCES"),
        "Daniel Whitfield, Chief Data Officer. Available on request.",
        "Grace Lindholm-Baker, former line manager.",
    ]
    write_pdf("07_cv_ml_en.pdf", lines)
    write_fasit(
        "07_cv_ml_en.pdf", "pdf", "en", "tune",
        [
            name("Olivia Grant"),
            name("Olivia", required=False, note="Fornavn alene"),
            name("Daniel Whitfield", 2, note="Tittel foran og referanse"),
            name("Hannah Okafor"),
            name("Will Thornton", note="Fornavn som også er vanlig ord"),
            name("Priya Raman", note="Etter Dr."),
            name("Grace Lindholm-Baker"),
            f("email", "olivia.grant@mail.example"),
            f("phone", "+44 7700 900456"),
        ],
        [
            neg("Natural Language Processing", reason="Fagfelt"),
            neg("Computer Vision", reason="Fagfelt"),
            neg("Time Series Forecasting", reason="Fagfelt"),
            neg("Hugging Face Transformers", reason="Bibliotek"),
            neg("Scikit Learn", reason="Bibliotek"),
            neg("Spark Streaming", reason="Teknologi"),
            neg("Greater London", reason="Sted"),
            neg("Matrix Factorization", reason="Metode"),
            neg("Random Forest", reason="Algoritme"),
            neg("Isolation Forest", reason="Algoritme"),
            neg("Gradient Boosted Trees", reason="Algoritme"),
            neg("Hidden Markov Models", reason="Metode"),
            neg("Northern England", reason="Sted"),
            neg("Delta Lake", reason="Teknologi"),
            neg("Amazon Web Services", reason="Tjeneste"),
            neg("PROFILE", reason="Overskrift"),
            neg("EXPERIENCE", reason="Overskrift"),
        ],
        "Engelsk CV i PDF med maskinlæringsbegreper, titler foran navn og fornavn som er ord.",
    )


# ======================================================== 08. Arkitekturnotat nb (docx)
def doc08():
    from docx import Document

    d = Document()
    d.sections[0].header.paragraphs[0].text = "Arkitekturnotat – versjon 0.3 – Utarbeidet av Lars Henrik Strøm"
    d.add_heading("ARKITEKTURNOTAT: NY DATAPLATTFORM", level=1)
    d.add_heading("DEN VIKTIGE KONSEKVENSEN", level=2)
    d.add_paragraph(
        "Dagens løsning bygger på Data Warehouse med nattlige batcher. Den viktige "
        "konsekvensen er at Power BI-rapportene alltid er ett døgn gamle. Vi foreslår "
        "Event Driven Architecture med Apache Kafka og Change Data Capture."
    )
    d.add_heading("Alternativer", level=2)
    d.add_paragraph(
        "Alternativ A: Delta Lake på Azure. Alternativ B: Apache Iceberg på egen drift. "
        "Alternativ C: Snowflake. Vi anbefaler alternativ A fordi Unity Catalog gir "
        "tilgangsstyring per kolonne. Microsoft Purview vurderes senere."
    )
    d.add_heading("RISIKO OG TILTAK", level=2)
    t = d.add_table(rows=1, cols=3)
    for i, h in enumerate(("Risiko", "Tiltak", "Ansvarlig")):
        t.rows[0].cells[i].text = h
    for row in (
        ("Kompetanse på Spark", "Opplæring i Q2", "Ragnhild Furu"),
        ("Kostnader i skyen", "FinOps-rutiner", "Bo Lindqvist"),
        ("Personvern", "DPIA før produksjon", "Ahmed Yusuf Ali"),
    ):
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v
    d.add_paragraph(
        "Ragnhild bekreftet at budsjettet dekker opplæringen. Bo sier at FinOps-rutinene "
        "kan være på plass i april. Se også Clean Architecture og Twelve Factor App."
    )
    d.add_paragraph("Godkjent av: Elin Marie Haugland")
    d.save(DOCS / "08_arkitekturnotat_nb.docx")

    write_fasit(
        "08_arkitekturnotat_nb.docx", "docx", "nb", "tune",
        [
            name("Lars Henrik Strøm", note="Topptekst etter 'Utarbeidet av'"),
            name("Ragnhild Furu", note="Ansvarlig-kolonne"),
            name("Bo Lindqvist", note="Tvetydig fornavn i ansvarlig-kolonne"),
            name("Ahmed Yusuf Ali"),
            name("Elin Marie Haugland"),
            name("Ragnhild", required=False, note="Fornavn alene; fullt navn finnes"),
            name("Bo", required=False, note="Tvetydig fornavn alene; fullt navn finnes"),
        ],
        [
            neg("DEN VIKTIGE KONSEKVENSEN", reason="Overskrift i versaler"),
            neg("RISIKO OG TILTAK", reason="Overskrift i versaler"),
            neg("ARKITEKTURNOTAT", reason="Overskrift"),
            neg("Data Warehouse", reason="Begrep"),
            neg("Event Driven Architecture", reason="Begrep"),
            neg("Apache Kafka", reason="Teknologi"),
            neg("Change Data Capture", reason="Begrep"),
            neg("Delta Lake", reason="Teknologi"),
            neg("Apache Iceberg", reason="Teknologi"),
            neg("Unity Catalog", reason="Teknologi"),
            neg("Microsoft Purview", reason="Produkt"),
            neg("Clean Architecture", reason="Begrep"),
            neg("Twelve Factor App", reason="Begrep"),
            neg("Alternativ A", reason="Vanlig ord"),
        ],
        "Teknisk arkitekturnotat med få navn, mange fagbegreper og overskrifter i versaler.",
    )


# ======================================================== 09. Konsulentprofil sv (docx)
def doc09():
    from docx import Document

    d = Document()
    d.add_heading("Konsultprofil: Elsa Bergström Nyqvist", level=1)
    d.add_paragraph("Systemutvecklare · elsa.nyqvist@konsult.example · 070-123 45 67")
    d.add_heading("Om mig", level=2)
    d.add_paragraph(
        "Elsa har arbetat med integrationer och molnplattformar sedan 2015. Hon trivs "
        "i team som jobbar med Domain Driven Design och Test Driven Development."
    )
    d.add_heading("Uppdrag", level=2)
    d.add_paragraph(
        "2022–2025 Kommun i Västra Götaland. Elsa ansvarade för API-plattformen "
        "tillsammans med Johan Lindgren och Fatima Haddad. Beställare var Karin Sjöberg."
    )
    d.add_paragraph(
        "2019–2022 Logistikbolag i Norra Sverige. Byggde Event Sourcing med Azure "
        "Service Bus. Teknisk ledare: Mikael Åström."
    )
    d.add_paragraph(
        "2016–2019 Bank i Stockholm. Arbetade med Spring Boot och Apache Camel under "
        "ledning av Sara Holm. Sol Andersson och Elsa skrev tillsammans koden för betalflöden."
    )
    d.add_heading("Referenser", level=2)
    d.add_paragraph("Karin Sjöberg, beställare. Mikael Åström, teknisk ledare.")
    d.save(DOCS / "09_konsultprofil_sv.docx")

    write_fasit(
        "09_konsultprofil_sv.docx", "docx", "sv", "tune",
        [
            name("Elsa Bergström Nyqvist"),
            name("Elsa", 3, required=False, note="Fornavn alene; fullt navn finnes"),
            name("Johan Lindgren"),
            name("Fatima Haddad"),
            name("Karin Sjöberg", 2),
            name("Mikael Åström", 2, note="Kolon foran + referanse"),
            name("Sara Holm"),
            name("Sol Andersson", note="Fornavn som også er vanlig ord"),
            f("email", "elsa.nyqvist@konsult.example"),
            f("phone", "070-123 45 67"),
        ],
        [
            neg("Domain Driven Design", reason="Metode"),
            neg("Test Driven Development", reason="Metode"),
            neg("Västra Götaland", reason="Region"),
            neg("Norra Sverige", reason="Region"),
            neg("Event Sourcing", reason="Begrep"),
            neg("Azure Service Bus", reason="Tjeneste"),
            neg("Spring Boot", reason="Rammeverk"),
            neg("Apache Camel", reason="Rammeverk"),
            neg("Stockholm", reason="Sted"),
        ],
        "Svensk konsulentprofil med navn i løpende tekst, regioner og fagbegreper.",
    )


# ======================================================== 10. Prosjektstatus da (pptx)
def doc10():
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Statusmøde – migrering til skyen"
    s.placeholders[1].text = "Præsenteret af Mette Lykke Sørensen, 4. marts 2026"

    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "STATUS OG RISICI"
    s.placeholders[1].text = (
        "Migrering af Data Warehouse til Delta Lake er 60 % færdig\n"
        "Frederik Holm Kjær har ansvar for Azure DevOps-pipelines\n"
        "Risiko: Power BI-licenser i Nordjylland og Sønderjylland\n"
        "Næste skridt: test af Random Forest-modellen for churn"
    )
    s.notes_slide.notes_text_frame.text = (
        "Husk at nævne at Asger og Lærke Bach er på ferie i uge 12. "
        "Kontakt: lærke.bach@firma.example"
    )

    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Teamet"
    box = s.shapes.add_textbox(Inches(0.8), Inches(1.8), Inches(8), Inches(3)).text_frame
    box.text = "Projektleder: Mette Lykke Sørensen"
    for line in (
        "Arkitekt: Asger Thorsen",
        "Udvikler: Nadia Petersen",
        "Udvikler: Kasper Bo Madsen",
        "Tester: Ida Marie Kristensen",
    ):
        p = box.add_paragraph()
        p.text = line
        p.font.size = Pt(18)
    prs.save(DOCS / "10_projektstatus_da.pptx")

    write_fasit(
        "10_projektstatus_da.pptx", "pptx", "da", "tune",
        [
            name("Mette Lykke Sørensen", 2),
            name("Frederik Holm Kjær"),
            name("Lærke Bach", note="I talenotat"),
            name("Asger Thorsen"),
            name("Asger", required=False, note="Fornavn alene i talenotat"),
            name("Nadia Petersen"),
            name("Kasper Bo Madsen", note="Tvetydig mellomnavn"),
            name("Ida Marie Kristensen"),
            f("email", "lærke.bach@firma.example", note="Ikke-ASCII lokaldel"),
        ],
        [
            neg("STATUS OG RISICI", reason="Overskrift"),
            neg("Data Warehouse", reason="Begrep"),
            neg("Delta Lake", reason="Teknologi"),
            neg("Azure DevOps", reason="Produkt"),
            neg("Nordjylland", reason="Region"),
            neg("Sønderjylland", reason="Region"),
            neg("Random Forest", reason="Algoritme"),
        ],
        "Dansk statuspresentasjon med talenotater, roller med kolon og regioner.",
    )


# ======================================================== 11. Fagartikkel en (md)
def doc11():
    text = """# Explainable Machine Learning in Public Services

*By Sophie Lambert and Erik Johansen*

## Background

Public agencies increasingly use Machine Learning for case handling. Methods such as
Random Forest, Support Vector Machines and Bayesian Networks are common,
while Large Language Models are entering the field. Earlier work by Lambert and Johansen (2024)
showed that Shapley Additive Explanations help case workers trust a model.

## Method

We interviewed 14 case workers in Northern Sweden and Eastern Finland. Interviews were
conducted by Sophie Lambert; coding was done by Rahul Mehta. Participants are anonymised
as P1 to P14. We used Thematic Analysis as described by Clarke and Fischer (2019).

## Results

Case workers in the North Region valued Partial Dependence Plots more than raw feature
weights. One participant said: "I need to see why, not only what." Monte Carlo
simulations confirmed the effect.

## Acknowledgements

We thank Maria Gonzalez Ruiz for comments on an early draft, and the Open Science
Framework for hosting the data.

Corresponding author: Sophie Lambert, sophie.lambert@uni.example
"""
    (DOCS / "11_fagartikkel_en.md").write_text(text, encoding="utf-8")
    write_fasit(
        "11_fagartikkel_en.md", "md", "en", "tune",
        [
            name("Sophie Lambert", 3),
            name("Erik Johansen"),
            name("Rahul Mehta"),
            name("Maria Gonzalez Ruiz"),
            name("Lambert", required=False, note="Etternavn i referanse"),
            name("Clarke", required=False, note="Forfatter i referanse"),
            f("email", "sophie.lambert@uni.example"),
        ],
        [
            neg("Machine Learning", reason="Fagfelt"),
            neg("Random Forest", reason="Algoritme"),
            neg("Support Vector Machines", reason="Algoritme"),
            neg("Bayesian Networks", reason="Algoritme"),
            neg("Large Language Models", reason="Begrep"),
            neg("Shapley Additive Explanations", reason="Metode, oppkalt etter person"),
            neg("Northern Sweden", reason="Region"),
            neg("Eastern Finland", reason="Region"),
            neg("Thematic Analysis", reason="Metode"),
            neg("North Region", reason="Region"),
            neg("Partial Dependence Plots", reason="Metode"),
            neg("Monte Carlo", reason="Metode/sted"),
            neg("Open Science", reason="Begrep"),
        ],
        "Engelsk fagartikkel i Markdown med forfattere, referanser og metodebegreper.",
    )


# ======================================================== 12. Ressursplan (xlsx)
def doc12():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Ressurser"
    ws.append(["Konsulent", "Rolle", "Kompetanse", "Lokasjon", "Timer"])
    for r in (
        ("Marius Dahle", "Arkitekt", "Delta Lake", "Trondheim", 120),
        ("Hope Nwosu", "Data Engineer", "Apache Spark", "Oslo", 160),
        ("Lindqvist, Petra", "Analytiker", "Power BI", "Göteborg", 80),
        ("Wojciech Nowak", "Utvikler", "Random Forest", "Gdansk", 140),
        ("Thi Mai Pham", "Tester", "Robot Framework", "Bergen", 100),
        ("Mark Olsen", "Prosjektleder", "Prince Two", "Silicon Valley", 60),
    ):
        ws.append(list(r))
    ws2 = wb.create_sheet("Kompetanse")
    ws2.append(["Teknologi", "Nivå", "Kommentar"])
    for r in (
        ("Delta Lake", "Høy", "Brukt i tre prosjekter"),
        ("Random Forest", "Middels", "Trenger flere eksempler"),
        ("Azure Data Factory", "Høy", ""),
        ("Great Expectations", "Lav", "Kurs i mai"),
    ):
        ws2.append(list(r))
    wb.save(DOCS / "12_ressursplan.xlsx")
    write_fasit(
        "12_ressursplan.xlsx", "xlsx", "nb", "tune",
        [
            name("Marius Dahle"),
            name("Hope Nwosu", note="Fornavn som også er ord"),
            name("Lindqvist, Petra", note="Etternavn, fornavn"),
            name("Wojciech Nowak"),
            name("Thi Mai Pham"),
            name("Mark Olsen"),
        ],
        [
            neg("Delta Lake", reason="Teknologi i kompetansekolonne"),
            neg("Apache Spark", reason="Teknologi"),
            neg("Random Forest", reason="Algoritme"),
            neg("Robot Framework", reason="Verktøy"),
            neg("Prince Two", reason="Metode"),
            neg("Silicon Valley", reason="Sted"),
            neg("Azure Data Factory", reason="Tjeneste"),
            neg("Great Expectations", reason="Verktøy"),
            neg("Trondheim", reason="Sted"),
            neg("Göteborg", reason="Sted"),
        ],
        "Ressursplan i regneark: navn i konsulentkolonnen, teknologier og steder i andre kolonner.",
    )


# ======================================================== 13. HOLDOUT: CV sv/en (docx)
def doc13():
    from docx import Document

    d = Document()
    d.add_heading("CV – Amira Hassan Lindblad", level=1)
    d.add_paragraph("Data Engineer · amira.lindblad@cv.example · +46 70 987 65 43")
    d.add_heading("PROFIL", level=2)
    d.add_paragraph(
        "Amira bygger dataplattformar med Apache Flink, Delta Lake och Kubernetes. "
        "Hon har lett team i Southern Norway och Central Europe."
    )
    d.add_heading("ERFARENHET", level=2)
    d.add_paragraph(
        "2021–2025 Energibolag i Malmö. Chef: Gustav Ek. Byggde Stream Processing med "
        "Kafka Connect och Schema Registry. Samarbetade med Linnea Hägg och Omar Saleh."
    )
    d.add_paragraph(
        "2018–2021 Consultancy in Dublin. Worked for Senior Manager Ciara Byrne on "
        "Random Forest models and Survival Analysis for customer churn."
    )
    d.add_heading("KOMPETENS", level=2)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "Område"
    t.rows[0].cells[1].text = "Verktyg"
    for a, b in (
        ("Streaming", "Apache Flink, Kafka Streams"),
        ("Lagring", "Delta Lake, Iceberg Tables"),
        ("Drift", "Infrastructure as Code, Azure Monitor"),
    ):
        cells = t.add_row().cells
        cells[0].text, cells[1].text = a, b
    d.add_heading("REFERENSER", level=2)
    d.add_paragraph("Gustav Ek, chef. Ciara Byrne, Senior Manager.")
    d.add_paragraph("PATRIK SUNDBERG, tidigare kollega")
    d.save(DOCS / "13_cv_holdout_sv_en.docx")
    write_fasit(
        "13_cv_holdout_sv_en.docx", "docx", "sv+en", "holdout",
        [
            name("Amira Hassan Lindblad"),
            name("Amira", required=False),
            name("Gustav Ek", 2, note="Kort etternavn"),
            name("Linnea Hägg"),
            name("Omar Saleh"),
            name("Ciara Byrne", 2),
            name("PATRIK SUNDBERG"),
            f("email", "amira.lindblad@cv.example"),
            f("phone", "+46 70 987 65 43"),
        ],
        [
            neg("Apache Flink", reason="Teknologi"),
            neg("Delta Lake", reason="Teknologi"),
            neg("Southern Norway", reason="Region"),
            neg("Central Europe", reason="Region"),
            neg("Stream Processing", reason="Begrep"),
            neg("Kafka Connect", reason="Teknologi"),
            neg("Schema Registry", reason="Teknologi"),
            neg("Random Forest", reason="Algoritme"),
            neg("Survival Analysis", reason="Metode"),
            neg("Kafka Streams", reason="Teknologi"),
            neg("Iceberg Tables", reason="Teknologi"),
            neg("Infrastructure as Code", reason="Begrep"),
            neg("Azure Monitor", reason="Tjeneste"),
            neg("PROFIL", reason="Overskrift"),
            neg("ERFARENHET", reason="Overskrift"),
        ],
        "HOLDOUT. Svensk/engelsk CV. Ikke bruk til justering.",
    )


# ======================================================== 14. HOLDOUT: e-post nb/en (eml)
def doc14():
    msg = EmailMessage()
    msg["From"] = "Torunn Vatne <torunn.vatne@drift.example>"
    msg["To"] = "Kevin O'Brien <kevin.obrien@vendor.example>"
    msg["Cc"] = "Jørgen Hauge <jorgen.hauge@drift.example>"
    msg["Subject"] = "RE: Incident i Delta Lake-jobben"
    msg["Date"] = "Tue, 10 Mar 2026 08:30:00 +0100"
    msg.set_content(
        """Hi Kevin,

The nightly job failed again. Root Cause Analysis points to Schema Evolution in the
Bronze Layer. Jørgen restarted the job at 06:15. Could Aisha Rahman from your team
look at the Spark Structured Streaming checkpoint?

We also see warnings from Azure Key Vault. NB: Siv Moe i sikkerhetsteamet ba om at
ingen nøkler sendes på e-post.

DEN STORE FEILEN i mars skyldtes samme problem.

Best regards,
Torunn Vatne
Driftsleder

-----Original Message-----
From: Kevin O'Brien <kevin.obrien@vendor.example>
Sent: 9 March 2026 17:40

Hei Torunn,

We rolled out the new Gradient Boosting model on Monday. Talk to Bjarne Sveen
if the Power BI report looks odd.

Kevin
"""
    )
    (DOCS / "14_epost_holdout_nb_en.eml").write_bytes(bytes(msg))
    write_fasit(
        "14_epost_holdout_nb_en.eml", "eml", "en+nb", "holdout",
        [
            name("Torunn Vatne", 2),
            name("Kevin O'Brien", 2),
            name("Jørgen Hauge"),
            name("Aisha Rahman"),
            name("Siv Moe"),
            name("Bjarne Sveen"),
            name("Kevin", 2, required=False),
            name("Jørgen", required=False),
            name("Torunn", required=False),
            f("email", "torunn.vatne@drift.example"),
            f("email", "kevin.obrien@vendor.example", 2),
            f("email", "jorgen.hauge@drift.example"),
        ],
        [
            neg("Delta Lake", reason="Teknologi"),
            neg("Root Cause Analysis", reason="Begrep"),
            neg("Schema Evolution", reason="Begrep"),
            neg("Bronze Layer", reason="Begrep"),
            neg("Spark Structured Streaming", reason="Teknologi"),
            neg("Azure Key Vault", reason="Tjeneste"),
            neg("DEN STORE FEILEN", reason="Versaler"),
            neg("Gradient Boosting", reason="Algoritme"),
        ],
        "HOLDOUT. E-posttråd om driftshendelse med headere og fagbegreper. Ikke bruk til justering.",
    )


# ======================================================== 15. HOLDOUT: workshop da/nb (pdf)
def doc15():
    lines = [
        ("h", "Workshop-referat: Datastrategi 2027"),
        "Dato: 3. februar 2026. Facilitator: Nikolaj Brandt Juhl.",
        ("h", "DELTAGERE"),
        "Signe Dalgaard, Troels Vinther, Hilde Marie Rønning og Arvid Solheim.",
        ("h", "HOVEDPUNKTER"),
        "Signe præsenterede tre scenarier: Data Mesh, Central Platform og Hybrid Model.",
        "Troels mente at Data Mesh passer bedst i Region Midtjylland.",
        "Hilde pekte på erfaringer fra Vestlandet og Nord-Norge.",
        "Arvid Solheim viste en demo af Large Language Models.",
        "Han viste også Retrieval Augmented Generation. DEN NÆSTE FASE starter i maj.",
        ("h", "BESLUTNINGER"),
        "Vi går videre med Hybrid Model. Ansvarlig: Hilde Marie Rønning.",
        "Referent: Troels Vinther",
    ]
    write_pdf("15_workshop_holdout_da_nb.pdf", lines)
    write_fasit(
        "15_workshop_holdout_da_nb.pdf", "pdf", "da+nb", "holdout",
        [
            name("Nikolaj Brandt Juhl"),
            name("Signe Dalgaard"),
            name("Troels Vinther", 2),
            name("Hilde Marie Rønning", 2),
            name("Arvid Solheim", 2),
            name("Signe", required=False),
            name("Troels", required=False),
            name("Hilde", required=False),
        ],
        [
            neg("DELTAGERE", reason="Overskrift"),
            neg("HOVEDPUNKTER", reason="Overskrift"),
            neg("Data Mesh", reason="Begrep"),
            neg("Central Platform", reason="Begrep"),
            neg("Hybrid Model", reason="Begrep"),
            neg("Region Midtjylland", reason="Region"),
            neg("Vestlandet", reason="Region"),
            neg("Nord-Norge", reason="Region"),
            neg("Large Language Models", reason="Begrep"),
            neg("Retrieval Augmented Generation", reason="Begrep"),
            neg("DEN NÆSTE FASE", reason="Versaler"),
        ],
        "HOLDOUT. Dansk/norsk workshop-referat i PDF. Ikke bruk til justering.",
    )


for fn in (doc06, doc07, doc08, doc09, doc10, doc11, doc12, doc13, doc14, doc15):
    fn()
print("OK", OUT)
