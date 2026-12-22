"""Genererer dokument 58-69: kontonummer med annen gruppering, utdanning, straffbare forhold,
lønn og personalsaker, og IT-opplysninger (brukernavn, servernavn, filstier), med rene tekster.

Kjør: uv run python tools/lag_testsett_m12.py testdata

Alt er oppdiktet, også kontonumrene (gyldig kontrollsiffer, men ingen ekte konto). Skrevet
før reglene ble laget:
- "tune": 58-65
- "holdout": 66-69 (skal ikke brukes til justering)

Få falske treff er viktigere enn å fange alt. Fellene: «dom», «advarsel» og «anmeldelse» (også
bokanmeldelse), «conviction», «sentence», «warning» og «termination» i vanlig, teknisk og
juridisk språk; lønnsstatistikk og stillingsannonser; universitet som samarbeidspartner, kilde
eller sted; versjonsnumre som ligner IP-adresser, dokumentasjons-, loopback- og nettmaskeadresser;
plassholdere som «<brukernavn>»; artikkelnumre som ligner kontonumre.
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
COMPLETE = ["education", "criminal", "personnel", "username", "server_name", "file_path", "bank_account_no"]


def f(category, text, count=1, required=True, note=""):
    item = {"category": category, "text": text, "count": count, "required": required}
    if note:
        item["note"] = note
    return item


def name(text, count=1):
    return f("person_name", text, count, required=False)


def opt(category, text, count=1, note=""):
    return f(category, text, count, required=False, note=note)


def neg(text, as_category, reason):
    return {"text": text, "must_not_be": as_category, "reason": reason}


def write_fasit(file, fmt, language, split, findings, negatives, description, complete=COMPLETE):
    data = {
        "schema": "xlent-light-fasit/1",
        "document": f"dokumenter/{file}",
        "format": fmt,
        "language": language,
        "split": split,
        "complete": list(complete),
        "description": description,
        "findings": findings,
        "must_not_flag": negatives,
    }
    (FASIT / (Path(file).stem + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                                     encoding="utf-8")


# ======================================================== 58. CV nb (docx), tune
def doc58():
    from docx import Document

    d = Document()
    d.add_heading("CV – Ingrid Moe", level=1)
    d.add_heading("Utdanning", level=2)
    d.add_paragraph("Ingrid studerte informatikk ved Universitetet i Bergen fra 2008 til 2013.")
    d.add_paragraph("Hun har en mastergrad fra NTNU og tok doktorgraden i 2019.")
    d.add_heading("Erfaring", level=2)
    d.add_paragraph("Prosjektet ble gjort i samarbeid med Universitetet i Bergen og Høgskolen i Molde.")
    d.add_paragraph("NTNU publiserte i fjor en rapport om datadeling i helsesektoren.")
    d.add_paragraph("Kurset «Datasikkerhet» holdes ved Universitetet i Bergen hver høst.")
    d.add_heading("Utbetaling", level=2)
    d.add_paragraph("Honoraret betales til kontonummer 1503.2201.471.")
    d.add_paragraph("Varenr. 6012 7733 107 er bestilt til kontoret.")
    d.save(DOCS / "58_cv_utdanning_nb.docx")
    write_fasit(
        "58_cv_utdanning_nb.docx", "docx", "nb", "tune",
        [
            name("Ingrid Moe"),
            f("education", "Universitetet i Bergen", note="«Ingrid studerte … ved»"),
            f("education", "mastergrad", note="«Hun har en mastergrad fra NTNU»"),
            opt("education", "NTNU"),
            opt("education", "doktorgraden"),
            f("bank_account_no", "1503.2201.471", note="4-4-3 med punktum, gyldig mod 11"),
        ],
        [
            neg("Høgskolen i Molde", "education", "Samarbeidspartner"),
            neg("NTNU publiserte", "education", "Kilde"),
            neg("6012 7733 107", "bank_account_no", "Varenummer"),
        ],
        "Norsk CV med utdanning knyttet til person, kontonummer 4-4-3, og universitet som partner og kilde.",
    )


# ======================================================== 59. Personal statement en (pdf), tune
def doc59():
    write_pdf("59_personal_statement_en.pdf", [
        ("h", "Personal statement - Daniel Shaw"),
        "I studied economics at the University of Leeds and graduated in 2012 with a master's degree, "
        "after which I joined the bank as an analyst.",
        "Please transfer the reimbursement to my account, which has the number 9710 0488 233.",
        ("h", "References"),
        "Shaw, D. and Patel, R. (2019). Household savings in Norway. PhD thesis, University of Leeds.",
        "Department of Economics, University of Leeds, Leeds LS2 9JT.",
        ("h", "Budget"),
        "Year 2024 1500 250 units",
        "Year 2025 1800 300 units",
    ])
    write_fasit(
        "59_personal_statement_en.pdf", "pdf", "en", "tune",
        [
            name("Daniel Shaw"),
            f("education", "University of Leeds", note="«I studied economics at the University of Leeds»"),
            opt("education", "master's degree", note="Står på neste linje i PDF-en"),
            f("bank_account_no", "9710 0488 233", note="4-4-3 med mellomrom; «account» står på samme linje"),
        ],
        [
            neg("PhD thesis", "education", "Litteraturliste"),
            neg("Department of Economics", "education", "Tilknytning"),
            neg("2024 1500 250", "bank_account_no", "Tabellrad"),
            neg("2025 1800 300", "bank_account_no", "Tabellrad"),
        ],
        "Engelsk PDF med utdanning og konto, og litteraturliste og tilknytning som skal være rene.",
    )


# ======================================================== 60. HR-notat nb (docx), tune
def doc60():
    from docx import Document

    d = Document()
    d.add_heading("Personalnotat – Lars Vik", level=1)
    d.add_paragraph("Lars fikk en skriftlig advarsel i mars etter gjentatte brudd på rutinene.")
    d.add_paragraph("Han ble oppsagt med virkning fra 1. juni.")
    d.add_paragraph("Lars tjener 720 000 kroner i året.")
    d.add_paragraph("Han ble dømt for underslag i 2018 og har sonet straffen.")
    d.add_heading("Annet", level=2)
    d.add_paragraph("Advarsel: høy spenning i rommet bak kantinen.")
    d.add_paragraph("Oppsigelse av avtalen må skje skriftlig med tre måneders varsel.")
    d.add_paragraph("Gjennomsnittslønnen i bransjen var 650 000 kroner i 2024.")
    d.add_paragraph("Lønn etter avtale. Søknadsfrist 1. februar.")
    d.add_paragraph("Dommen i Høyesterett har betydning for alle leverandører i bransjen.")
    d.add_paragraph("Anmeldelsen av boken i Aftenposten var positiv.")
    d.save(DOCS / "60_personalnotat_nb.docx")
    write_fasit(
        "60_personalnotat_nb.docx", "docx", "nb", "tune",
        [
            name("Lars Vik"),
            f("personnel", "skriftlig advarsel"),
            f("personnel", "oppsagt"),
            f("salary", "720 000", note="«Lars tjener 720 000»"),
            f("criminal", "dømt for underslag"),
            opt("criminal", "sonet straffen"),
        ],
        [
            neg("Advarsel: høy spenning", "personnel", "Skilt"),
            neg("Oppsigelse av avtalen", "personnel", "Kontrakt"),
            neg("Dommen i Høyesterett", "criminal", "Nyhet"),
            neg("Anmeldelsen av boken", "criminal", "Bokanmeldelse"),
        ],
        "Norsk personalnotat med advarsel, oppsigelse, lønn og dom, og vanlige feller.",
        complete=["education", "criminal", "personnel", "username", "server_name", "file_path"],
    )


# ======================================================== 61. E-post en (eml), tune
def doc61():
    m = EmailMessage()
    m["From"] = "Helen Price <helen.price@hr.example>"
    m["To"] = "Tom Baker <tom.baker@hr.example>"
    m["Subject"] = "Case notes"
    m["Date"] = "Mon, 16 Mar 2026 09:00:00 +0000"
    m.set_content("""Hi Tom,

Mark Allen received a final written warning last week. He was dismissed on Friday after the
disciplinary hearing. Mark earns £52,000 a year according to the payroll file.
Sarah Cole was convicted of fraud in 2017, so the background check needs a second look.

Unrelated: the termination of this agreement requires 30 days' notice. Warning: the disk is
almost full on the test machine. I have a strong conviction that the plan will work, but the
last sentence of clause 4 is ambiguous. The review of the new crime novel was excellent.

Helen
""")
    (DOCS / "61_case_notes_en.eml").write_bytes(bytes(m))
    write_fasit(
        "61_case_notes_en.eml", "eml", "en", "tune",
        [
            name("Mark Allen"), name("Sarah Cole"), name("Helen Price"), name("Tom Baker"),
            f("personnel", "final written warning"),
            f("personnel", "dismissed"),
            opt("personnel", "disciplinary hearing"),
            f("salary", "52,000", note="«Mark earns £52,000»"),
            f("criminal", "convicted of fraud"),
        ],
        [
            neg("termination of this agreement", "personnel", "Kontrakt"),
            neg("Warning: the disk", "personnel", "Teknisk"),
            neg("strong conviction", "criminal", "Mening"),
            neg("last sentence", "criminal", "Tekst"),
            neg("crime novel", "criminal", "Bokanmeldelse"),
        ],
        "Engelsk e-post med personalsak, lønn og dom, og vanlige feller.",
        complete=["education", "criminal", "personnel", "username", "server_name", "file_path"],
    )


# ======================================================== 62. Anteckningar sv (txt), tune
def doc62():
    text = """Anteckningar från samtalet

Erik Holm fick en skriftlig varning i januari och blev uppsagd i maj.
Han tjänar 45 000 kr i månaden.
Erik dömdes för misshandel 2015 enligt belastningsregistret.
Han studerade juridik vid Lunds universitet.

Övrigt: Lunds universitet är partner i projektet. Varning: hal golv vid entrén.
Uppsägning av avtalet ska ske skriftligt. Domen i hovrätten kom i går.
Medellönen för systemutvecklare var 52 000 kr i fjol.
"""
    (DOCS / "62_anteckningar_sv.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "62_anteckningar_sv.txt", "txt", "sv", "tune",
        [
            name("Erik Holm"),
            f("personnel", "skriftlig varning"),
            f("personnel", "uppsagd"),
            f("salary", "45 000", note="«Han tjänar 45 000 kr»"),
            f("criminal", "dömdes för misshandel"),
            f("education", "Lunds universitet", count=2, note="Bare den første forekomsten er knyttet til person"),
        ],
        [
            neg("Varning: hal golv", "personnel", "Skylt"),
            neg("Uppsägning av avtalet", "personnel", "Kontrakt"),
            neg("Domen i hovrätten", "criminal", "Nyhet"),
        ],
        "Svenske samtalenotater med varning, uppsägning, lön, dom og utdanning.",
        complete=["criminal", "personnel", "username", "server_name", "file_path"],
    )


# ======================================================== 63. Notat da (docx), tune
def doc63():
    from docx import Document

    d = Document()
    d.add_heading("Notat om Mette Lund", level=1)
    d.add_paragraph("Mette læste jura på Københavns Universitet og er uddannet cand.merc. fra CBS.")
    d.add_paragraph("Hun blev sigtet for dokumentfalsk i 2021, men sagen blev henlagt.")
    d.add_paragraph("Mette fik en advarsel i 2022 og blev opsagt i 2023.")
    d.add_heading("Andet", level=2)
    d.add_paragraph("Aarhus Universitet deltager i projektet som partner.")
    d.add_paragraph("Advarsel: maskinen må kun betjenes af uddannet personale.")
    d.add_paragraph("Opsigelse af kontrakten skal ske skriftligt.")
    d.save(DOCS / "63_notat_da.docx")
    write_fasit(
        "63_notat_da.docx", "docx", "da", "tune",
        [
            name("Mette Lund"),
            f("education", "Københavns Universitet"),
            f("education", "cand.merc."),
            opt("education", "CBS"),
            f("criminal", "sigtet for dokumentfalsk"),
            f("personnel", "opsagt"),
            opt("personnel", "advarsel"),
        ],
        [
            neg("Aarhus Universitet", "education", "Partner"),
            neg("Advarsel: maskinen", "personnel", "Skilt"),
            neg("Opsigelse af kontrakten", "personnel", "Kontrakt"),
        ],
        "Dansk notat med utdanning, siktelse og oppsigelse, og vanlige feller.",
    )


# ======================================================== 64. Logg en (txt), tune
def doc64():
    text = """2026-03-02 08:14:11 INFO  Login ok user=jhansen from 10.20.4.17
2026-03-02 08:14:12 WARN  Share \\\\filesrv02\\hr\\lonn is slow (server filesrv02.corp.local)
2026-03-02 08:15:40 ERROR Could not open C:\\Users\\kari.nordmann\\Documents\\budsjett.xlsx
2026-03-02 08:16:02 INFO  Service account CORP\\svc_backup started backup job
2026-03-02 08:16:05 INFO  Loaded config from C:\\Program Files\\Redaction Scanner\\config.json
2026-03-02 08:16:07 DEBUG Listening on 127.0.0.1:8080, netmask 255.255.255.0
2026-03-02 08:16:09 INFO  Client version 4.2.10.1 connected
2026-03-02 08:16:11 INFO  Docs example uses 192.0.2.10 (documentation range)
2026-03-02 08:16:12 INFO  Username: <your username>
2026-03-02 08:16:13 INFO  Update check https://downloads.example.com/latest
"""
    (DOCS / "64_server_log_en.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "64_server_log_en.txt", "txt", "en", "tune",
        [
            f("username", "jhansen"),
            f("username", "kari.nordmann", note="Brukernavn i sti"),
            f("username", "svc_backup", note="DOMENE\\bruker"),
            f("ip_address", "10.20.4.17"),
            f("server_name", "filesrv02.corp.local"),
            opt("server_name", "filesrv02", count=2),
            opt("file_path", "\\\\filesrv02\\hr\\lonn"),
            opt("file_path", "C:\\Program Files\\Redaction Scanner\\config.json"),
        ],
        [
            neg("127.0.0.1", "ip_address", "Loopback"),
            neg("255.255.255.0", "ip_address", "Nettmaske"),
            neg("4.2.10.1", "ip_address", "Versjonsnummer"),
            neg("192.0.2.10", "ip_address", "Dokumentasjonsadresse"),
            neg("<your username>", "username", "Plassholder"),
            neg("Program Files", "username", "Systemmappe"),
        ],
        "Engelsk serverlogg med brukernavn, IP, servernavn og stier, og feller.",
        complete=["education", "criminal", "personnel", "username", "server_name", "bank_account_no"],
    )


# ======================================================== 65. Feilmelding nb (md), tune
def doc65():
    text = """# Feil ved innlogging

Brukernavn: ola.nordmann
Server: srv-app01
Sti: /home/olanor/prosjekter/rapport.md

Feilen oppstod etter oppgradering til versjon 2.3.0.1. Se også /usr/local/bin/redact
og dokumentasjonen på https://docs.example.org/feil.

Skriv inn brukernavn og passord på vanlig måte. Brukernavn: (ditt brukernavn)
"""
    (DOCS / "65_feilmelding_nb.md").write_text(text, encoding="utf-8")
    write_fasit(
        "65_feilmelding_nb.md", "md", "nb", "tune",
        [
            f("username", "ola.nordmann"),
            f("username", "olanor", note="Brukernavn i sti"),
            f("server_name", "srv-app01"),
            opt("file_path", "/usr/local/bin/redact"),
        ],
        [
            neg("2.3.0.1", "ip_address", "Versjonsnummer"),
            neg("(ditt brukernavn)", "username", "Plassholder"),
            neg("usr", "username", "Systemmappe"),
        ],
        "Norsk feilmelding med merkede felt og sti med brukernavn.",
        complete=["education", "criminal", "personnel", "username", "server_name", "bank_account_no"],
    )


# ======================================================== 66. Saksnotat nb (pdf), holdout
def doc66():
    write_pdf("66_saksnotat_holdout_nb.pdf", [
        ("h", "Saksnotat - Per Strand"),
        "Per ble siktet for innbrudd i 2020 og fikk en betinget dom. Han fikk en advarsel av lederen sin i "
        "fjor, og han ble sagt opp i januar. Per er utdannet sivilingeniør fra NTNU.",
        "Sluttoppgjøret betales til konto 3208 5519 068.",
        ("h", "Annet"),
        "Dommen i lagmannsretten ble anket. Oppsigelse av leieavtalen skjer skriftlig.",
        "NTNU og Universitetet i Oslo har felles kurs i maskinlæring.",
        "Artikkelnummer 1822 9044 377 er utgått.",
    ])
    write_fasit(
        "66_saksnotat_holdout_nb.pdf", "pdf", "nb", "holdout",
        [
            name("Per Strand"),
            {**f("criminal", "siktet for innbrudd"), "known_gap": "«Per» alene gjenkjennes ikke som navn, og "
             "setningen har ikke pronomen. Funnet i holdout-målingen 22.12; ikke justert."},
            opt("criminal", "betinget dom"),
            f("personnel", "sagt opp"),
            opt("personnel", "advarsel"),
            opt("education", "sivilingeniør"),
            opt("education", "NTNU", count=2),
            f("bank_account_no", "3208 5519 068"),
        ],
        [
            neg("Dommen i lagmannsretten", "criminal", "Nyhet"),
            neg("Oppsigelse av leieavtalen", "personnel", "Kontrakt"),
            neg("Universitetet i Oslo", "education", "Kurs"),
            neg("1822 9044 377", "bank_account_no", "Artikkelnummer"),
        ],
        "Holdout: norsk saksnotat i PDF med alle nye typer.",
    )


# ======================================================== 67. Bio en (docx), holdout
def doc67():
    from docx import Document

    d = Document()
    d.add_heading("Speaker biography", level=1)
    d.add_paragraph("Anna Grey holds a PhD from the University of Edinburgh and studied physics at Imperial College London.")
    d.add_paragraph("She was arrested for shoplifting in 2016 and was later fired from her first job.")
    d.add_paragraph("Her laptop logs in as agrey on host lab-ws07.research.internal.")
    d.add_heading("About the event", level=2)
    d.add_paragraph("The University of Edinburgh hosts the conference this year.")
    d.add_paragraph("Termination of employment contracts is covered in session 3.")
    d.add_paragraph("Each speaker gets a written warning if they exceed the time limit.")
    d.save(DOCS / "67_speaker_bio_holdout_en.docx")
    write_fasit(
        "67_speaker_bio_holdout_en.docx", "docx", "en", "holdout",
        [
            name("Anna Grey"),
            f("education", "PhD"),
            f("education", "Imperial College London"),
            opt("education", "University of Edinburgh", count=2),
            f("criminal", "arrested for shoplifting"),
            f("personnel", "fired"),
            opt("username", "agrey"),
            f("server_name", "lab-ws07.research.internal"),
        ],
        [
            neg("hosts the conference", "education", "Arrangør"),
            neg("Termination of employment contracts", "personnel", "Tema"),
            neg("written warning if", "personnel", "Regel, ikke person"),
        ],
        "Holdout: engelsk foredragsholderbiografi.",
        complete=["criminal", "personnel", "server_name", "file_path", "bank_account_no"],
    )


# ======================================================== 68. E-post sv/da (eml), holdout
def doc68():
    m = EmailMessage()
    m["From"] = "Karin Berg <karin.berg@firma.example>"
    m["To"] = "Jens Holm <jens.holm@firma.example>"
    m["Subject"] = "Ärendet"
    m["Date"] = "Tue, 17 Mar 2026 14:00:00 +0100"
    m.set_content("""Hej Jens,

Sofia Ek blev avskedad i februari. Hon har tidigare dömts till villkorlig dom för stöld.
Hon har en masterexamen från KTH.

Peter Dahl er blevet tiltalt for bedrageri og fik en skriftlig advarsel i 2024.

Varning för halt väglag i dag. KTH meddelar nya kurser i höst.

Karin
""")
    (DOCS / "68_arende_holdout_sv_da.eml").write_bytes(bytes(m))
    write_fasit(
        "68_arende_holdout_sv_da.eml", "eml", "sv", "holdout",
        [
            name("Sofia Ek"), name("Peter Dahl"), name("Karin Berg"), name("Jens Holm"),
            f("personnel", "avskedad"),
            f("criminal", "dömts till villkorlig dom"),
            f("education", "masterexamen"),
            opt("education", "KTH", count=2),
            f("criminal", "tiltalt for bedrageri"),
            f("personnel", "skriftlig advarsel"),
        ],
        [
            neg("Varning för halt väglag", "personnel", "Vær"),
            neg("KTH meddelar", "education", "Nyhet"),
        ],
        "Holdout: svensk og dansk e-post.",
    )


# ======================================================== 69. Fagtekst nb (txt), holdout
def doc69():
    text = """Om studiet av lønnsdannelse

Forfatter: Nina Aas, Institutt for økonomi, Universitetet i Bergen.

Artikkelen bygger på data fra SSB og Universitetet i Oslo. Gjennomsnittslønnen for ingeniører
økte med 4 prosent. Studenter ved NTNU har deltatt i spørreundersøkelsen.
Dommen i Borgarting lagmannsrett fra 2019 drøftes i kapittel 3. Advarsel: tabell 2 bygger på
foreløpige tall. Oppsigelser i offentlig sektor økte i 2023. Serveren som lagret dataene, er slettet.

Nina tok mastergraden ved Universitetet i Bergen.
"""
    (DOCS / "69_fagtekst_holdout_nb.txt").write_text(text, encoding="utf-8")
    write_fasit(
        "69_fagtekst_holdout_nb.txt", "txt", "nb", "holdout",
        [
            name("Nina Aas"),
            f("education", "mastergraden"),
            opt("education", "Universitetet i Bergen", count=2),
        ],
        [
            neg("Universitetet i Oslo", "education", "Kilde"),
            neg("Studenter ved NTNU", "education", "Ikke en navngitt person"),
            neg("Dommen i Borgarting", "criminal", "Rettspraksis"),
            neg("Advarsel: tabell 2", "personnel", "Forbehold"),
            neg("Oppsigelser i offentlig sektor", "personnel", "Statistikk"),
        ],
        "Holdout: norsk fagtekst som nesten bare skal være ren.",
    )


if __name__ == "__main__":
    for fn in (doc58, doc59, doc60, doc61, doc62, doc63, doc64, doc65, doc66, doc67, doc68, doc69):
        fn()
    print("Skrev dokument 58-69 til", OUT)
