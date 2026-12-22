"""Koder til AI og tilbake. All tekst er oppdiktet."""
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

import pytest

from xlent_scanner_light import testpage
from xlent_scanner_light.business import SHOW_ONLY
from xlent_scanner_light.extract import extract, extract_text
from xlent_scanner_light.pseudonym import CODE_RE, LABELS, Mapping, document_text
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings

DOCS = sorted((Path(__file__).resolve().parents[1] / "testdata" / "dokumenter").iterdir())


def encode(m, text, settings=None, skip=frozenset()):
    return m.pseudonymize(text, find_all(extract_text(text), settings), settings, skip)


@pytest.fixture()
def two():
    """Person 1 = Kari Hansen, Person 2 = Jonas Nilsen, E-post 1, Telefon 1."""
    m = Mapping()
    r = encode(m, "Kari Hansen og Jonas Nilsen møttes. E-post: jonas.nilsen@example.org, tlf. 912 34 567.")
    assert r.text == "Person 1 og Person 2 møttes. E-post: E-post 1, tlf. Telefon 1."
    return m


def test_name_variants_get_one_code():
    m = Mapping()
    r = encode(m, "Vi snakket med Kari Hansen. Kari ringte. KARI HANSEN, K. Hansen og kari hansen. "
                  "Kari Hansens rapport, Karis bil. Kari\nHansen signerte.")
    assert "ari" not in r.text.replace("Vi snakket", "") and "ansen" not in r.text.lower()
    assert {c for c, _ in r.codes} == {"Person 1"} and r.codes[0][1] == "Kari Hansen"
    assert "Person 1s rapport, Person 1s bil" in r.text
    assert r.remaining == []


def test_name_found_only_in_genitive():
    m = Mapping()
    r = encode(m, "Vi venter på Ola Nordmanns svar. Emily Carter's plan er klar.")
    assert r.text == "Vi venter på Person 1s svar. Person 2's plan er klar."
    assert m.restore(r.text).text == "Vi venter på Ola Nordmanns svar. Emily Carter's plan er klar."


def test_ambiguous_single_names_are_not_guessed():
    m = Mapping()
    r = encode(m, "Deltakere: Ola Hansen og Kari Hansen. Hansen kom sent.")
    assert dict(r.codes) == {"Person 1": "Ola Hansen", "Person 2": "Kari Hansen", "Person 3": "Hansen"}
    r = encode(Mapping(), "Deltakere: Kari Nordmann og Kari Hansen. Kari kom sent.")
    assert dict(r.codes)["Person 3"] == "Kari"


def test_middle_name_left_out_is_same_person():
    r = encode(Mapping(), "Ingrid Solberg Haugen leder arbeidet. Ingrid Haugen er på ferie.")
    assert dict(r.codes) == {"Person 1": "Ingrid Solberg Haugen"}


def test_same_phone_in_two_formats_gets_one_code():
    r = encode(Mapping(), "Ring 912 34 567 eller +47 91234567.")
    assert dict(r.codes) == {"Telefon 1": "912 34 567"}


def test_company_names_follow_the_setting():
    text = "Hansen Konsult AS leverer. Kari Hansen leder. Hansen er i ferie."
    r = encode(Mapping(), text)
    assert r.text == "Hansen Konsult AS leverer. Person 1 leder. Person 1 er i ferie."
    assert r.kept == ["Hansen Konsult AS"] and r.remaining == []
    r = encode(Mapping(), text, Settings(redact_companies=True))
    assert r.text.startswith("Firma 1 leverer.") and r.kept == []


def test_possible_findings_follow_the_setting():
    text = "Adressen er Storgata 5."
    assert "Adresse 1" in encode(Mapping(), text).text
    assert encode(Mapping(), text, Settings(redact_possible=False)).text == text


def test_kinds_can_be_left_in_the_text():
    text = "Kari Hansen, timepris: 1 450 kr/time."
    m = Mapping()
    r = encode(m, text, skip={"Beløp"})
    assert r.text == "Person 1, timepris: 1 450 kr/time." and r.counts == {"Person": 1, "Beløp": 1}
    assert "Beløp 1" in encode(m, text).text


def test_codes_already_in_the_original_are_not_reused():
    m = Mapping()
    r = encode(m, "Person 1 er anonym. Kari Hansen er ikke det.")
    assert r.text == "Person 1 er anonym. Person 2 er ikke det."
    back = m.restore(r.text)
    assert back.text == "Person 1 er anonym. Kari Hansen er ikke det." and back.unknown == []


def test_codes_are_stable_through_a_conversation(two):
    r = encode(two, "Skriv til Jonas om møtet med Kari. Person 1 er enig.")
    assert r.text == "Skriv til Person 2 om møtet med Person 1. Person 1 er enig."
    assert r.already == ["Person 1"]
    r = encode(two, "Referent: Kari Nordmann. Kari skrev referatet.")
    assert r.text == "Referent: Person 3. Person 3 skrev referatet."


@pytest.mark.parametrize(("answer", "expected"), [
    ("Person 1s rapport", "Kari Hansens rapport"),
    ("Person 1's report", "Kari Hansen's report"),
    ("PERSON 1, person 2", "Kari Hansen, Jonas Nilsen"),
    ("**Person 1** og Person **2**", "**Kari Hansen** og **Jonas Nilsen**"),
    ("[Person 1], `Person_2`, Person-1", "[Kari Hansen], `Jonas Nilsen`, Kari Hansen"),
    ("Person\u00a01.", "Kari Hansen."),
    ("Email 1, email address 1, phone 1", "jonas.nilsen@example.org, jonas.nilsen@example.org, 912 34 567"),
    ("| Person 1 | Telefon 1 |", "| Kari Hansen | 912 34 567 |"),
    ("Person\n1. Første punkt", "Person\n1. Første punkt"),
    ("Kontaktperson 1", "Kontaktperson 1"),
])
def test_restore_survives_rewriting(two, answer, expected):
    assert two.restore(answer).text == expected


def test_genitive_of_name_ending_in_s():
    m = Mapping()
    encode(m, "Kontaktperson: Kari Moss")
    assert m.restore("Person 1s bil").text == "Kari Moss' bil"


def test_person_10_is_not_person_1(two):
    r = two.restore("Person 10 og Person 1")
    assert r.text == "Person 10 og Kari Hansen" and r.unknown == ["Person 10"]
    assert '<mark class="missing">Person 10</mark>' in r.html


@pytest.mark.parametrize("answer", ["Det tar per person 1 time", "Sett av person 1 time", "Persons 1 and 2 agree"])
def test_doubtful_codes_are_shown_not_replaced(two, answer):
    r = two.restore(answer)
    assert r.text == answer and r.uncertain


def test_enumeration_without_code_word_is_flagged(two):
    r = two.restore("Person 1 og 2 er enige")
    assert r.text == "Kari Hansen og 2 er enige" and r.uncertain == ["Person 1 og 2"]


def test_unused_codes_are_listed(two):
    assert two.restore("Person 1 er enig").unused == ["Person 2", "E-post 1", "Telefon 1"]


def test_ordinary_numbers_are_not_reported_as_unknown_codes(two):
    r = two.restore("Telefon 912 34 567, konto 5")
    assert r.unknown == [] and r.uncertain == []


def test_restored_html_is_escaped():
    m = Mapping()
    encode(m, "Kari Hansen kom.")
    assert m.restore("<b>Person 1</b>").html == '&lt;b&gt;<mark class="name">Kari Hansen</mark>&lt;/b&gt;'


def test_every_label_is_recognised_as_a_code():
    assert all(CODE_RE.fullmatch(f"{label} 12") for label in LABELS.values())


def test_clear_forgets_and_repr_hides_values(two):
    assert "Hansen" not in repr(two)
    two.clear()
    assert len(two) == 0 and two.restore("Person 1").text == "Person 1"


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_documents_round_trip(path):
    """Ingen utbyttet verdi står igjen, og alle koder kan føres tilbake."""
    doc = extract(path)
    m, text = Mapping(), document_text(doc)
    r = m.pseudonymize(text, find_all(doc))
    for f in find_all(doc):
        if f.category not in {"company", "confidential", *SHOW_ONLY} and f.category != "person_name":
            assert f.text not in r.text, f.category
    back = m.restore(r.text)
    assert back.unknown == [] and back.unused == []
    assert not [c for c, _ in r.codes if c in back.text and c not in text]


def test_table_rows_are_kept_together():
    doc = extract(next(p for p in DOCS if p.name == "02_kundeliste.xlsx"))
    assert " | " in document_text(doc).splitlines()[0]


def test_first_name_column_is_not_tied_to_someone_else():
    m = Mapping()
    encode(m, "Kari Hansen kom.")
    doc = extract(next(p for p in DOCS if p.name == "02_kundeliste.xlsx"))
    text = document_text(doc)
    r = m.pseudonymize(text, find_all(doc))
    back = m.restore(r.text).text.splitlines()
    assert [x for x in back if x.startswith("100")] == [x for x in text.splitlines() if x.startswith("100")]


# ---------------------------------------------------------------- serveren
@pytest.fixture()
def server():
    srv = testpage.serve(0, open_browser=False)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _post(srv, path, body, **headers):
    if isinstance(body, dict):
        body, headers = json.dumps(body).encode(), {"Content-Type": "application/json"}
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", data=body,
                                 headers={"X-Token": srv.RequestHandlerClass.token, **headers})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_server_round_trip_writes_nothing(server, capsys, isolated_settings):
    status, d = _post(server, "/ai-encode", {"text": "Kari Hansen har tlf. 912 34 567."})
    assert status == 200 and d["text"] == "Person 1 har tlf. Telefon 1."
    status, d = _post(server, "/ai-restore", {"text": "Ring Person 1."})
    assert status == 200 and d["text"] == "Ring Kari Hansen."
    _post(server, "/ai-clear", {})
    status, d = _post(server, "/ai-restore", {"text": "Ring Person 1."})
    assert status == 400 and "ingen koder" in d["error"]
    out = capsys.readouterr()
    assert "Kari" not in out.out + out.err and "912" not in out.out + out.err
    assert not any(isolated_settings.rglob("*"))


def test_server_encodes_file(server):
    path = next(p for p in DOCS if p.name == "02_kundeliste.xlsx")
    head = {"Content-Type": "application/octet-stream", "X-File-Name": quote(path.name)}
    status, d = _post(server, "/ai-encode-file", path.read_bytes(), **head)
    assert status == 200 and "Person 1" in d["text"] and d["remaining"] == []
    status, d = _post(server, "/ai-encode-file", path.read_bytes(), **head, **{"X-Skip": "Person"})
    assert "Person 1" not in d["text"] and "Telefon 1" in d["text"]
