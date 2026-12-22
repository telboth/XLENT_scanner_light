"""Genererer dokument 39-44: navn i genitiv, med rene tekster.

Kjør: uv run python tools/lag_testsett_m9.py testdata

Alt er oppdiktet. Skrevet før reglene ble laget:
- "tune": 39-41
- "holdout": 42-44 (skal ikke brukes til justering)

Få falske treff er viktigere enn å fange alt: flertall på -s, gatenavn, firma og etternavn
som selv ender på -s, er med som feller. Fasit har navnet uten genitivs-s.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1])


def name(text, count=1):
    return {"category": "person_name", "text": text, "count": count, "required": True}


def neg(text, reason):
    return {"text": text, "must_not_be": "person_name", "reason": reason}


def write(stem, fmt, language, split, text, findings, negatives, description):
    (OUT / "dokumenter" / f"{stem}.{fmt}").write_text(text, encoding="utf-8")
    data = {
        "schema": "xlent-light-fasit/1",
        "document": f"dokumenter/{stem}.{fmt}",
        "format": fmt,
        "language": language,
        "split": split,
        "complete": ["person_name"],
        "description": description,
        "findings": findings,
        "must_not_flag": negatives,
    }
    (OUT / "fasit" / f"{stem}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    write("39_genitiv_nb", "txt", "nb", "tune", """Status for uke 12

Ola Nordmanns team er ferdig med første leveranse.
Vi venter på Silje Haugens godkjenning, og Eirik Dahls rapport kommer fredag.
Ingrid Bakken overtar kundemøtet. Ingrids kalender er oppdatert.
Vi bruker Jonas Moss' mal, og Lars Fossnes sitt oppsett.
Marte Lunds Tesla står i garasjen.
""", [name("Ola Nordmann"), name("Silje Haugen"), name("Eirik Dahl"), name("Ingrid Bakken"), name("Ingrid"),
      name("Jonas Moss"), name("Lars Fossnes"), name("Marte Lund")],
          [neg("Tesla", "Bilmerke etter navn i genitiv")],
          "Norske navn som bare står i genitiv, og etternavn som selv ender på -s.")
    write("40_genitiv_sv_en", "txt", "mixed", "tune", """Projektanteckningar

Karin Lindqvists förslag godkändes, och Erik Bergströms kommentarer är införda.
Vi följer Nils Holmgrens plan.

Emily Carter's review is done. We also need Michael Evans' approval.
Please use Sarah Williams’s template and Thomas Adams’ notes.
""", [name("Karin Lindqvist"), name("Erik Bergström"), name("Nils Holmgren"), name("Emily Carter"),
      name("Michael Evans"), name("Sarah Williams"), name("Thomas Adams")], [],
          "Svensk genitiv og engelsk 's og s', også med typografisk apostrof.")
    write("41_uten_navn_nb_en", "md", "mixed", "tune", """# Teknisk notat

Dagens møte holdes i Henrik Ibsens gate 4. Kontoret ligger ved Carl Berners plass.
Kundens krav og leverandørens svar ligger i mappen. Norges største miljø bruker Microsofts plattform.
Random Forests og Decision Trees ga best resultat. Feature Stores og Data Lakes er vurdert.

## Notes

Today's build uses Python's standard library. Let's review the Mission Statements and Access Rights.
The team compared Hidden Markov Models with Support Vector Machines. It's Monday's top item.
Grant Rights only to admins. Mark Tasks as done. Bill Hours weekly. The vendor's Terms apply.
Johnson Controls' product sheet is attached. Summer Camps and Rose Gardens are test data sets.
""", [], [neg(t, r) for t, r in [
        ("Henrik Ibsens", "Gatenavn"), ("Carl Berners", "Plassnavn"), ("Random Forests", "Fagbegrep i flertall"),
        ("Grant Rights", "Verb og flertall"), ("Mark Tasks", "Verb og flertall"), ("Bill Hours", "Verb og flertall"),
        ("Johnson Controls", "Firma"), ("Summer Camps", "Vanlige ord i flertall"), ("Rose Gardens", "Vanlige ord i flertall")]],
          "Bare negative: flertall på -s, gatenavn, firma og 's etter vanlige ord.")
    write("42_genitiv_holdout_da_nb", "txt", "mixed", "holdout", """Referat

Mette Kjærgaards oplæg blev godkendt. Søren Vestergaards tal mangler stadig.
Vi bruger Jens Madsens skabelon.

Hanne Solbergs forslag ble vedtatt. Kristian Aas' innspill tas neste gang.
Kontaktperson: Tone Myhre. Tones telefon er avslått.
""", [name("Mette Kjærgaard"), name("Søren Vestergaard"), name("Jens Madsen"), name("Hanne Solberg"),
      name("Kristian Aas"), name("Tone Myhre"), name("Tone")], [],
          "Holdout: dansk og norsk genitiv.")
    write("43_genitiv_holdout_en_sv", "txt", "mixed", "holdout", """Handover

Laura Mitchell's access expires in June. Daniel Hughes' laptop was returned.
We agreed on James Parker’s plan.

Anna Sandströms rapport är klar. Johan Ekdahls schema gäller från måndag.
""", [name("Laura Mitchell"), name("Daniel Hughes"), name("James Parker"), name("Anna Sandström"), name("Johan Ekdahl")],
          [], "Holdout: engelsk og svensk genitiv.")
    write("44_uten_navn_holdout", "md", "mixed", "holdout", """# Release checklist

Yesterday's incident affected Google's API. Don't share Access Tokens or Service Accounts.
Frank Discussions were held about Page Views, Miles Points and Dean Lists.
Norway's market and Sweden's rules differ. The Holy Grails of testing are Unit Tests.

## Sjekkliste

Kontoret i Fridtjof Nansens vei er stengt. Gårsdagens feil skyldtes Oracles driver.
Prosjektets mål og Kommunens krav er uendret. Vi følger Scrum Masters råd om Sprint Goals.
""", [], [neg(t, r) for t, r in [
        ("Frank Discussions", "Adjektiv og flertall"), ("Page Views", "Fagbegrep"), ("Dean Lists", "Vanlige ord"),
        ("Miles Points", "Vanlige ord"), ("Fridtjof Nansens", "Gatenavn"), ("Scrum Masters", "Rolle")]],
          "Holdout, bare negative: flertall på -s, gatenavn og 's etter vanlige ord.")
    print("Skrev dokument 39-44 til", OUT)


if __name__ == "__main__":
    main()
