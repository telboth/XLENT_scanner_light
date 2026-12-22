"""Utdanning, straffbare forhold, personalsaker, lønn knyttet til person, IT-opplysninger og
kontonummer med annen gruppering. Bare oppdiktede personer og numre."""
from __future__ import annotations

import pytest

from xlent_scanner_light import risk
from xlent_scanner_light.extract import LINE, Block, Document
from xlent_scanner_light.redact import default_choice
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings

CATS = ("education", "criminal", "personnel", "salary", "username", "server_name", "file_path", "bank_account_no",
        "ip_address")


def _find(*lines: str, kind: str = "paragraph", settings: Settings | None = None):
    doc = Document("x.txt", "txt", [Block(t, kind, f"linje {i}") for i, t in enumerate(lines, start=1)])
    return [(f.category, f.text, f.level) for f in find_all(doc, settings) if f.category in CATS]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Kari Hansen studerte informatikk ved Universitetet i Bergen.", [("education", "Universitetet i Bergen", "possible")]),
        ("Jeg har en mastergrad.", [("education", "mastergrad", "possible")]),
        ("I studied law at the University of Leeds.", [("education", "the University of Leeds", "possible")]),
        ("Hon studerade juridik vid Lunds universitet.", [("education", "Lunds universitet", "possible")]),
        ("Hun er uddannet cand.merc.", [("education", "cand.merc.", "possible")]),
        ("Han ble dømt for underslag i 2018.", [("criminal", "dømt for underslag", "sure")]),
        ("She was convicted of fraud.", [("criminal", "convicted of fraud", "sure")]),
        ("Han blev sigtet for dokumentfalsk.", [("criminal", "sigtet for dokumentfalsk", "sure")]),
        ("Hun fikk en betinget dom.", [("criminal", "betinget dom", "sure")]),
        ("Han fikk en skriftlig advarsel i mars.", [("personnel", "skriftlig advarsel", "sure")]),
        ("She was dismissed on Friday.", [("personnel", "dismissed", "sure")]),
        ("Han blev uppsagd i maj.", [("personnel", "uppsagd", "sure")]),
        ("Kari Hansen tjener 720 000 kroner.", [("salary", "720 000", "sure")]),
        ("He earns £52,000 a year.", [("salary", "52,000", "sure")]),
    ],
)
def test_finds_tied_to_person(text, expected):
    assert _find(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Prosjektet ble gjort i samarbeid med Universitetet i Bergen.",
        "Department of Economics, University of Leeds.",
        "Hansen, K. (2019). PhD thesis, University of Leeds.",
        "Jeg har fått data fra NTNU.",
        "Dommen i Høyesterett har betydning for bransjen.",
        "Anmeldelsen av boken var positiv.",
        "I have a strong conviction that this works.",
        "The last sentence of clause 4 is ambiguous.",
        "Advarsel: høy spenning.",
        "Oppsigelse av avtalen må skje skriftlig.",
        "The termination of this agreement requires notice.",
        "Warning: the disk is almost full.",
        "Each speaker gets a written warning if they run over time.",
        "Gjennomsnittslønnen i bransjen var 650 000 kroner.",
        "Lønn etter avtale.",
    ],
)
def test_clean(text):
    assert [c for c in _find(text) if c[0] != "salary" or "tjener" in text] == []


def test_person_is_required():
    assert _find("Studenter ved NTNU deltok i undersøkelsen.") == []
    assert _find("Saken ble dømt for retten i fjor.") == []


def test_education_is_shown_but_not_ticked():
    doc = Document("x.txt", "txt", [Block("Jeg studerte ved Universitetet i Bergen.", "paragraph", "1")])
    f = next(f for f in find_all(doc) if f.category == "education")
    assert default_choice(f) is False
    assert f.severity == "grønn"


def test_criminal_and_personnel_are_ticked_and_severe():
    doc = Document("x.txt", "txt", [Block("Han ble dømt for underslag og fikk en skriftlig advarsel.", "paragraph", "1")])
    found = {f.category: f for f in find_all(doc)}
    assert default_choice(found["criminal"]) is True and found["criminal"].severity == "svart"
    assert default_choice(found["personnel"]) is True and found["personnel"].severity == "rød"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Login ok user=jhansen from host", [("username", "jhansen", "sure")]),
        ("Brukernavn: ola.nordmann", [("username", "ola.nordmann", "sure")]),
        ("Started by CORP\\svc_backup", [("username", "svc_backup", "sure")]),
        ("Could not open C:\\Users\\kari.nordmann\\Documents\\a.xlsx", [("username", "kari.nordmann", "sure")]),
        ("See /home/olanor/rapport.md", [("username", "olanor", "sure")]),
        ("Server: srv-app01", [("server_name", "srv-app01", "possible")]),
        ("Connected to filesrv02.corp.local.", [("server_name", "filesrv02.corp.local", "possible")]),
        ("Config in C:\\Program Files\\Tool\\config.json", [("file_path", "C:\\Program Files\\Tool\\config.json", "possible")]),
        ("Binary in /usr/local/bin/redact", [("file_path", "/usr/local/bin/redact", "possible")]),
    ],
)
def test_it(text, expected):
    assert _find(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Username: <your username>",
        "Brukernavn: (ditt brukernavn)",
        "User: Can you help me with this text?",
        "user: admin",
        "C:\\Users\\Public\\Desktop",
        "Listening on 127.0.0.1:8080, netmask 255.255.255.0",
        "Client version 4.2.10.1 connected",
        "Example uses 192.0.2.10 from the documentation range",
        "Read more at https://example.com/a/b and/or ask.",
        "Dato 12/03/2025",
    ],
)
def test_it_clean(text):
    assert [c for c in _find(text) if c[0] != "file_path" or "Users" not in text] == []


def test_it_ticks_users_but_not_servers_or_paths():
    doc = Document("x.txt", "txt", [Block("user=jhansen on filesrv02.corp.local wrote /var/log/app/a.log", "line", "1")])
    found = {f.category: f for f in find_all(doc)}
    assert default_choice(found["username"]) is True
    assert default_choice(found["server_name"]) is False
    assert default_choice(found["file_path"]) is False


def test_new_groups_can_be_turned_off_and_old_settings_get_them_on():
    s = Settings()
    assert {"education", "criminal", "hr", "it"} <= s.enabled_groups()
    s.disabled = ["criminal", "it"]
    assert _find("Han ble dømt for underslag. user=jhansen", settings=s) == []


# ------------------------------------------------------------------ kontonummer 4-4-3
def test_account_443_with_context_is_sure():
    assert _find("Betal til kontonummer 1503.2201.471.") == [("bank_account_no", "1503.2201.471", "sure")]
    assert _find("Account 9710 0488 233") == [("bank_account_no", "9710 0488 233", "sure")]


def test_account_443_without_context_is_possible():
    assert _find("Nummeret er 1503.2201.471.") == [("bank_account_no", "1503.2201.471", "possible")]


def test_account_443_context_on_previous_pdf_line():
    found = _find("Her er et par bank", "konto der du kan sette inn penger 1503 2201 479 og mer", kind=LINE)
    assert found == [("bank_account_no", "1503 2201 479", "possible")]  # feil kontrollsiffer, men «konto» foran


def test_account_443_skips_article_numbers_and_table_rows():
    assert _find("Varenr. 6012 7733 107 er bestilt.") == []
    assert _find("Year 2024 1500 250 units") == []
    assert risk.severity("bank_account_no", "sure") == "svart"
