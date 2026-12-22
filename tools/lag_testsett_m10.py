"""Genererer dokument 45-52: særlige personopplysninger (religion, politikk, fagforening,
seksuell orientering), med rene tekster.

Kjør: uv run python tools/lag_testsett_m10.py testdata

Alt er oppdiktet. Skrevet før reglene ble laget:
- "tune": 45-49
- "holdout": 50-52 (skal ikke brukes til justering)

Få falske treff er viktigere enn å fange alt. Fellene: «Kristen» og «Christian» som fornavn,
«tro/tror», «katolsk skole», «kirken i sentrum», «julebord», parti- og fagforeningsnavn i
nyhetstekst, «fagforeningen» som tema og Pride/LHBT som tema.
"""
from __future__ import annotations

import json
import sys
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lag_testsett_m8 import write_pdf  # noqa: E402

OUT = Path(sys.argv[1])
DOCS = OUT / "dokumenter"
FASIT = OUT / "fasit"
COMPLETE = ["ethnicity", "religion", "political_opinion", "trade_union", "sexual_orientation"]


def f(category, text, count=1, required=True, note=""):
    item = {"category": category, "text": text, "count": count, "required": required}
    if note:
        item["note"] = note
    return item


def name(text, count=1):
    return f("person_name", text, count, required=False)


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


# ======================================================== 45. HR-notat nb (docx), tune
def doc45():
    from docx import Document

    d = Document()
    d.add_heading("Medarbeidersamtale – Kari Hansen", level=1)
    d.add_paragraph("Kari er muslim og ønsker fri til id-feiringen i april.")
    d.add_paragraph("Hun er medlem av Fagforbundet og vil ta opp turnusen i neste møte.")
    d.add_heading("Annet", level=2)
    d.add_paragraph("Kristen Berg overtar teamet fra mars. Vi tror leveransen er klar før julebordet.")
    d.add_paragraph("Kontoret ligger rett ved kirken i sentrum. Kunden er en katolsk skole i Bergen.")
    d.add_paragraph("Fagforeningen har bedt om et møte om turnusordningen.")
    d.save(DOCS / "45_hr_notat_saerlige_nb.docx")
    write_fasit(
        "45_hr_notat_saerlige_nb.docx", "docx", "nb", "tune",
        [
            name("Kari Hansen"), name("Kristen Berg"),
            f("religion", "muslim", note="«Kari er muslim»"),
            f("trade_union", "Fagforbundet", note="Pronomen «Hun» + medlem av"),
        ],
        [
            neg("Kristen", "religion", "Fornavn"),
            neg("tror", "religion", "Vanlig verb"),
            neg("julebordet", "religion", "Arbeidsfest"),
            neg("kirken i sentrum", "religion", "Stedsangivelse"),
            neg("katolsk skole", "religion", "Kunden, ikke en person"),
            neg("Fagforeningen", "trade_union", "Tema, ingen person"),
        ],
        "Norsk HR-notat: religion og fagforening knyttet til person, og vanlige feller.",
    )


# ======================================================== 46. Personalskjema en (pdf), tune
def doc46():
    write_pdf("46_staff_form_special_en.pdf", [
        ("h", "Staff details"),
        "Name: Hannah Reed",
        "Religion: Hindu",
        "Trade union: Unite",
        "Sexual orientation: Bisexual",
        "Political affiliation: Green Party",
        ("h", "Company"),
        "We sponsor the local Pride festival and a Christian charity shop.",
        "Christian Moore joined the sales team in May.",
        "The union negotiated a 3 percent pay rise this year.",
    ])
    write_fasit(
        "46_staff_form_special_en.pdf", "pdf", "en", "tune",
        [
            name("Hannah Reed"), name("Christian Moore"),
            f("religion", "Hindu", note="Merket felt"),
            f("trade_union", "Unite", note="Merket felt"),
            f("sexual_orientation", "Bisexual", note="Merket felt"),
            f("political_opinion", "Green Party", note="Merket felt"),
        ],
        [
            neg("Pride festival", "sexual_orientation", "Sponsing"),
            neg("Christian charity", "religion", "Organisasjon"),
            neg("Christian Moore", "religion", "Fornavn"),
            neg("union", "trade_union", "Tema"),
        ],
        "Engelsk personalskjema med merkede felt, og firmatekst som skal være ren.",
    )


# ======================================================== 47. E-post sv (eml), tune
def doc47():
    msg = EmailMessage()
    msg["From"] = "Eva Lind <eva.lind@hr.example>"
    msg["To"] = "Per Sund <per.sund@hr.example>"
    msg["Subject"] = "Samtal med Johan"
    msg["Date"] = "Fri, 13 Mar 2026 10:00:00 +0100"
    msg.set_content("""Hej Per,

Johan Ek berättade att han är medlem i Unionen och att han röstade på Miljöpartiet i valet.
Han är också gay och vill gärna vara med i nätverket.

Socialdemokraterna presenterade sin budget i går. Kyrkan i centrum har öppet hus på lördag,
och facket kräver högre löner i årets avtalsrörelse.

Hälsningar
Eva
""")
    (DOCS / "47_epost_samtal_sv.eml").write_bytes(bytes(msg))
    write_fasit(
        "47_epost_samtal_sv.eml", "eml", "sv", "tune",
        [
            name("Johan Ek"),
            f("trade_union", "Unionen"),
            f("political_opinion", "Miljöpartiet"),
            f("sexual_orientation", "gay"),
        ],
        [
            neg("Socialdemokraterna", "political_opinion", "Nyhet"),
            neg("Kyrkan", "religion", "Sted"),
            neg("facket", "trade_union", "Tema"),
        ],
        "Svensk e-post: fagforening, parti og legning knyttet til person, og nyhetsstoff som skal være rent.",
    )


# ======================================================== 48. Personalesag da (md), tune
def doc48():
    text = """# Personalesag

Mette Larsen er medlem af 3F og stemte på Enhedslisten ved sidste valg.
Hun er lesbisk og bor med sin kone i Aarhus. Mette konverterede til katolicismen i 2019.

## Baggrund

Folkekirken har mange medlemmer i Danmark. Venstre vandt valget i kommunen,
og fagforeningen afholder generalforsamling i maj. Bogen handler om den homoseksuelle
bevægelse i 1970'erne.
"""
    (DOCS / "48_personalesag_da.md").write_text(text, encoding="utf-8")
    write_fasit(
        "48_personalesag_da.md", "md", "da", "tune",
        [
            name("Mette Larsen"),
            f("trade_union", "3F"),
            f("political_opinion", "Enhedslisten"),
            f("sexual_orientation", "lesbisk"),
            f("religion", "katolicismen"),
        ],
        [
            neg("Folkekirken", "religion", "Institusjon"),
            neg("Venstre", "political_opinion", "Nyhet"),
            neg("fagforeningen", "trade_union", "Tema"),
            neg("homoseksuelle", "sexual_orientation", "Historisk tema"),
        ],
        "Dansk personalsak med alle fire typer, og tema-tekst som skal være ren.",
    )


# ======================================================== 49. Nyheter nb (txt), tune, bare feller
def doc49():
    text = """Ukens nyheter

Statsministeren møtte LO-lederen på mandag. Arbeiderpartiet og Høyre er uenige om skatten,
og Fremskrittspartiet går fram på målingene.

Fagforbundet og Fellesforbundet varsler streik fra mandag. Den katolske kirke åpner ny skole
i Oslo, og moskeen på Grønland utvides.

Oslo Pride samlet 40 000 mennesker. Skeive dager arrangeres i juni.

Mange tror at renten går ned. Til høyre for inngangen står en kirke.
Kristen Hansen ble valgt til leder i idrettslaget, og han er kristen i navnet bare.
"""
    (DOCS / "49_nyheter_nb.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "49_nyheter_nb.txt", "txt", "nb", "tune",
        [name("Kristen Hansen")],
        [
            neg("Arbeiderpartiet", "political_opinion", "Nyhet"),
            neg("Høyre", "political_opinion", "Nyhet"),
            neg("Fremskrittspartiet", "political_opinion", "Nyhet"),
            neg("Fagforbundet", "trade_union", "Nyhet"),
            neg("Fellesforbundet", "trade_union", "Nyhet"),
            neg("katolske kirke", "religion", "Nyhet"),
            neg("moskeen", "religion", "Nyhet"),
            neg("Pride", "sexual_orientation", "Arrangement"),
            neg("Skeive", "sexual_orientation", "Arrangement"),
            neg("tror", "religion", "Vanlig verb"),
            neg("kirke", "religion", "Sted"),
            neg("Kristen", "religion", "Fornavn"),
        ],
        "Nyhetstekst uten personopplysninger av særlig kategori. Siste setning er en bevisst grensefelle "
        "(«kristen i navnet bare»): den skal ikke gi funn.",
    )


# ======================================================== 50. Notat nb (docx), holdout
def doc50():
    from docx import Document

    d = Document()
    d.add_heading("Notat etter samtale", level=1)
    d.add_paragraph("Ola Nilsen er katolikk og går i messe hver søndag.")
    d.add_paragraph("Han stemte på Senterpartiet ved forrige valg, og Ola er fagorganisert i Tekna.")
    d.add_paragraph("Kirkens Bymisjon er en viktig samarbeidspartner. Tekna arrangerer frokostmøte i mai, "
                    "og Senterpartiet vil styrke distriktene.")
    d.save(DOCS / "50_notat_holdout_nb.docx")
    write_fasit(
        "50_notat_holdout_nb.docx", "docx", "nb", "holdout",
        [
            name("Ola Nilsen"),
            f("religion", "katolikk"),
            f("political_opinion", "Senterpartiet"),
            f("trade_union", "Tekna"),
        ],
        [
            neg("Kirkens Bymisjon", "religion", "Organisasjon"),
            neg("Tekna arrangerer", "trade_union", "Nyhet"),
            neg("Senterpartiet vil", "political_opinion", "Nyhet"),
        ],
        "Holdout: norsk notat med religion, parti og fagforening.",
    )


# ======================================================== 51. Notes en (md), holdout
def doc51():
    text = """# Interview notes

Mark Evans is a practising Jew and does not work on Saturdays.
He is a member of the Labour Party and a union member at UNISON.
Mark came out as gay in 2015.

## Context

The Labour government announced new rules. UNISON represents public service workers.
Our LGBT network meets monthly. Christian Brown leads finance. We believe the deadline is realistic.
"""
    (DOCS / "51_notes_holdout_en.md").write_text(text, encoding="utf-8")
    write_fasit(
        "51_notes_holdout_en.md", "md", "en", "holdout",
        [
            name("Mark Evans"), name("Christian Brown"),
            f("religion", "Jew"),
            f("political_opinion", "Labour Party"),
            f("trade_union", "UNISON"),
            {**f("sexual_orientation", "gay"), "known_gap": "«Mark» alene gjenkjennes ikke som navn, og setningen "
             "har ikke noe pronomen. Funnet i holdout-målingen 22.12; ikke justert."},
        ],
        [
            neg("Labour government", "political_opinion", "Nyhet"),
            neg("UNISON represents", "trade_union", "Beskrivelse"),
            neg("LGBT network", "sexual_orientation", "Nettverk"),
            neg("Christian", "religion", "Fornavn"),
            neg("believe", "religion", "Vanlig verb"),
        ],
        "Holdout: engelske intervjunotater med alle fire typer.",
    )


# ======================================================== 52. Notat sv/da (txt), holdout
def doc52():
    text = """Anteckningar

Sara Lund är troende muslim. Hon är med i Vänsterpartiet, och Sara är bisexuell.
Peter Holm er medlem af Dansk Metal.

Vänsterpartiet kräver mer pengar till skolan. Moskén i Malmö har öppet hus.
Dansk Metal har indgået en ny overenskomst.
"""
    (DOCS / "52_anteckningar_holdout_sv_da.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "52_anteckningar_holdout_sv_da.txt", "txt", "sv", "holdout",
        [
            name("Sara Lund"), name("Peter Holm"),
            f("religion", "muslim"),
            f("political_opinion", "Vänsterpartiet"),
            f("sexual_orientation", "bisexuell"),
            f("trade_union", "Dansk Metal"),
        ],
        [
            neg("Vänsterpartiet kräver", "political_opinion", "Nyhet"),
            neg("Moskén", "religion", "Sted"),
            neg("Dansk Metal har", "trade_union", "Nyhet"),
        ],
        "Holdout: svensk og dansk notat med alle fire typer.",
    )


if __name__ == "__main__":
    for fn in (doc45, doc46, doc47, doc48, doc49, doc50, doc51, doc52):
        fn()
    print("Skrev dokument 45-52 til", OUT)
