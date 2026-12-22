"""Genererer dokument 28-32: personlig tekst med fornavn alene, gate uten husnummer og
firmanavn uten selskapsform, og en fagtekst som skal være ren.

Kjør: uv run python tools/lag_testsett_m7.py testdata

Alt er oppdiktet. Skrevet etter brukertest 22.12 og før reglene ble laget:
- "tune": 28-30
- "holdout": 31-32 (skal ikke brukes til justering)

Firmanavn uten selskapsform er valgfrie i fasit: brukeren valgte 22.12 at slike navn skal
legges i kundelisten eller svartelisten i stedet for å gjettes fra kontekst (for mange
falske treff).
"""
from __future__ import annotations

import json
import sys
from email.message import EmailMessage
from pathlib import Path

OUT = Path(sys.argv[1])
DOCS = OUT / "dokumenter"
FASIT = OUT / "fasit"
COMPLETE = ["company", "address", "medical"]


def f(category, text, count=1, required=True, note=""):
    item = {"category": category, "text": text, "count": count, "required": required}
    if note:
        item["note"] = note
    return item


def gap(item, why):
    """Kjent hull: telles som bom i målingen, men hoppes over i sladdetesten."""
    item["known_gap"] = why
    return item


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


# ======================================================== 28. Personlig tekst en (txt), tune
def doc28():
    text = """About me

I live with my wife Hilde and our two kids, Sander and Maja. My brother Torstein lives in
Bjerkeveien in Drammen, and our parents moved to the coast last year.

I work as a geologist at Seabright, a small survey company. Before that I was employed by
Kestrel Marine for six years. Our client Northgate asked for a new seabed report in May.
"""
    (DOCS / "28_about_me_en.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "28_about_me_en.txt", "txt", "en", "tune",
        [
            f("person_name", "Hilde", note="Fornavn etter «my wife»"),
            gap(f("person_name", "Sander", note="Fornavn i liste etter «kids»; også et engelsk ord"),
                "Også et norsk stedsnavn; stedsstraffen veier tyngre enn slektsordet"),
            f("person_name", "Maja"),
            f("person_name", "Torstein", note="Fornavn etter «my brother»"),
            f("address", "Bjerkeveien", note="Gate uten husnummer etter «lives in», sted etter"),
            f("company", "Seabright", required=False, note="Uten selskapsform: dekkes av kundeliste/svarteliste; «work at» + navn"),
            f("company", "Kestrel Marine", required=False, note="Uten selskapsform: dekkes av kundeliste/svarteliste; «employed by»"),
            f("company", "Northgate", required=False, note="Uten selskapsform: dekkes av kundeliste/svarteliste; «Our client»"),
        ],
        [neg("Drammen", "address", "Bare stedsnavn")],
        "Engelsk personlig tekst: fornavn alene med slektsord, gate uten nummer, firma uten AS.",
    )


# ======================================================== 29. Om familien nb (docx), tune
def doc29():
    from docx import Document

    d = Document()
    d.add_heading("Litt om meg", level=1)
    d.add_paragraph("Jeg har tre barn: Ingrid, Jonas og Emil. Kona mi, Kristin, jobber hos Fjellvent.")
    d.add_paragraph("Broren min Øyvind bor i Granåsvegen i Trondheim. Søsteren min heter Liv.")
    d.add_paragraph("Vi bor i nærheten av Storgata, og kontoret ligger rett ved Torget.")
    d.add_paragraph("Selv jobber jeg i Tindra, et lite rådgivningsselskap med tolv ansatte.")
    d.save(DOCS / "29_om_familien_nb.docx")
    write_fasit(
        "29_om_familien_nb.docx", "docx", "nb", "tune",
        [
            f("person_name", "Ingrid"),
            f("person_name", "Jonas"),
            f("person_name", "Emil"),
            f("person_name", "Kristin"),
            f("person_name", "Øyvind"),
            f("person_name", "Liv", note="«heter» + fornavn som også er et ord"),
            f("address", "Granåsvegen"),
            f("company", "Fjellvent", required=False, note="Uten selskapsform: dekkes av kundeliste/svarteliste; «jobber hos»"),
            f("company", "Tindra", required=False, note="Uten selskapsform: dekkes av kundeliste/svarteliste; «jobber i» + «rådgivningsselskap»"),
        ],
        [
            neg("Storgata", "address", "«i nærheten av», ikke bosted"),
            neg("Torget", "address", "Plass uten bosted"),
            neg("Trondheim", "address", "Bare stedsnavn"),
        ],
        "Norsk personlig tekst: barn, ektefelle og søsken med fornavn, bosted uten husnummer.",
    )


# ======================================================== 30. Fagtekst en (md), tune, negativ
def doc30():
    text = """# Release notes 4.2

The child process Worker now restarts automatically, and the parent repository Atlas
was archived. Our sister team Phoenix owns the public API.

My team migrated from Jenkins to GitHub Actions, and I lead the Data Mesh guild.
The ingestion service lives in Westgate, our main Kubernetes cluster.
We work at the Lakeside office on Tuesdays. Our client portal now supports single sign-on.
Contact my colleague Marit Lunde for access to the Atlas archive.
"""
    (DOCS / "30_release_notes_en.md").write_text(text, encoding="utf-8")
    write_fasit(
        "30_release_notes_en.md", "md", "en", "tune",
        [f("person_name", "Marit Lunde")],
        [
            neg("Worker", "person_name", "Prosessnavn etter «child process»"),
            neg("Atlas", "person_name", "Repositorium"),
            neg("Phoenix", "person_name", "Teamnavn etter «sister team»"),
            neg("Westgate", "address", "Klyngenavn etter «lives in»"),
            neg("Lakeside", "company", "Kontor, ikke virksomhet"),
            neg("Jenkins", "person_name", "Verktøy"),
        ],
        "Engelsk fagtekst med slektsord brukt om ting («child process», «sister team»): skal være ren.",
    )


# ======================================================== 31. E-post sv (eml), holdout
def doc31():
    msg = EmailMessage()
    msg["From"] = "Karin Ek <karin.ek@post.example>"
    msg["To"] = "Lisa Berg <lisa.berg@post.example>"
    msg["Subject"] = "Hösten"
    msg["Date"] = "Thu, 12 Mar 2026 19:40:00 +0100"
    msg.set_content("""Hej Lisa!

Min dotter Elsa börjar skolan i augusti, och sonen Viktor går fortfarande på förskola.
Min mamma bor på Ekvägen i Uppsala nu.

Jag jobbar på Solvik, ett litet konsultbolag, sedan i våras.
Vi flyttade kontoret till Kungsgatan förra månaden.

Kram
Karin
""")
    (DOCS / "31_epost_familj_sv.eml").write_bytes(bytes(msg))
    write_fasit(
        "31_epost_familj_sv.eml", "eml", "sv", "holdout",
        [
            f("person_name", "Elsa"),
            f("person_name", "Viktor"),
            f("address", "Ekvägen"),
            f("company", "Solvik", required=False, note="Uten selskapsform: dekkes av kundeliste/svarteliste"),
        ],
        [neg("Kungsgatan", "address", "Kontor, ikke bosted")],
        "Holdout: svensk e-post med barn, bosted uten nummer og arbeidsgiver uten AB.",
    )


# ======================================================== 32. Tekst da (txt), holdout
def doc32():
    text = """Nyt fra familien

Min søster Freja bor på Lindevej i Odense, og hendes mand Rasmus arbejder hos Havtorn,
et lille rederi. Vores kunde Nordlyn har bestilt en ny rapport.

Dataene ligger i Kafka-klyngen, og sprint 9 sluttede i går.
"""
    (DOCS / "32_familie_da.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "32_familie_da.txt", "txt", "da", "holdout",
        [
            f("person_name", "Freja"),
            f("person_name", "Rasmus"),
            gap(f("address", "Lindevej"), "Danske steder (Odense) mangler i stedslisten"),
            f("company", "Havtorn", required=False, note="Uten selskapsform: dekkes av kundeliste/svarteliste"),
            f("company", "Nordlyn", required=False, note="Uten selskapsform: dekkes av kundeliste/svarteliste"),
        ],
        [neg("Odense", "address", "Bare stedsnavn")],
        "Holdout: dansk tekst med søster og ektefelle, bosted uten nummer, firma uten ApS.",
    )


if __name__ == "__main__":
    for fn in (doc28, doc29, doc30, doc31, doc32):
        fn()
    print("Skrev dokument 28-32 til", OUT)
