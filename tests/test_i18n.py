"""Språk: alle tekster er oversatt, og språket påvirker aldri hva som blir funnet. All tekst er oppdiktet.

Feiler test_every_text_is_translated: legg inn teksten i src/xlent_scanner_light/lang/. Hele listen får du med
``uv run python tools/i18n_tekster.py``.
"""
import ast
import json
import re
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import i18n_tekster as collect  # noqa: E402

from xlent_scanner_light import i18n, match, pseudonym, scan, testpage  # noqa: E402
from xlent_scanner_light.extract import extract, extract_text  # noqa: E402
from xlent_scanner_light.i18n import (  # noqa: E402
    LANGUAGES,
    Msg,
    join,
    msg,
    plural,
    set_language,
    table,
    tr,
    tr_deep,
)
from xlent_scanner_light.redact import redact, targets_from_findings  # noqa: E402
from xlent_scanner_light.report import to_csv, to_html, to_json  # noqa: E402
from xlent_scanner_light.scan import find_all, scan_path  # noqa: E402
from xlent_scanner_light.settings import (  # noqa: E402
    Settings,
    format_patterns_text,
    load_settings,
    parse_patterns_text,
    save_settings,
)

DOCS = sorted((ROOT / "testdata" / "dokumenter").iterdir())
OTHERS = [lang for lang in LANGUAGES if lang != "nb"]
FIELD = re.compile(r"\{\w+\}")
MIXED = ("Ansatt: Kari Nordmann, født 14.03.1985, fødselsnummer 14038540069, tlf. 912 34 567, kari@example.org.\n"
         "Kari Nordmann er sykmeldt og medlem av Fagforbundet.\nKonto 1234.56.78903. Timepris 1450 kr. Adresse: Storgata 5, 0155 Oslo.\n")


# ------------------------------------------------------------------ tekstene
def test_every_text_is_translated():
    assert collect.missing() == {}


def test_no_unused_translations():
    assert set(table()) - collect.all_texts() == set()


def test_translations_have_same_fields_and_no_norwegian_quotes():
    for nb, t in table().items():
        assert set(t) == set(OTHERS), nb
        for lang, text in t.items():
            assert sorted(FIELD.findall(text)) == sorted(FIELD.findall(nb)), (nb, lang)
            assert text.strip() == text and not re.search("[«»]", text), (nb, lang)


def test_letters_belong_to_the_language():
    """Fanger tekst som er havnet i feil kolonne. Navn på norske kilder og eksempler på funn er unntatt."""
    foreign = {"sv": "[æøÆØ]", "da": "[äöÄÖ]", "en": "[æøåäöÆØÅÄÖ]"}
    for nb, t in table().items():
        for lang, text in t.items():
            plain = re.sub(r"[“”][^“”]*[“”]|Statistisk sentralbyrå|Statistiska centralbyrån", "", text)
            assert not re.search(foreign[lang], plain), (nb, lang, text)


def test_python_fields_are_given_by_the_code():
    for text, given in collect.python_calls().items():
        assert {f[1:-1] for f in FIELD.findall(text)} <= given, text


def test_product_name_is_never_translated():
    from xlent_scanner_light import APP_NAME

    assert not any(APP_NAME in text for t in table().items() for text in (t[0], *t[1].values()))


def test_no_hard_coded_text_in_page_script():
    """Synlig tekst i skriptet skal stå i T(), H() eller plural()."""
    js = re.sub(r"^\s*//.*$|/\*.*?\*/", "", collect.script(), flags=re.M | re.S)
    js = collect._JS_CALL.sub("", js)
    # Tekst mellom tagger i en mal: >Noe tekst<
    between = [t.strip() for t in re.findall(r">([^<>{}`$;=()]*[^\W\d_]{3,}[^<>{}`$;=()]*)<", js)]
    assert between == []
    # Hele setninger i vanlige strenger, og ord med norske bokstaver
    strings = [s for s in re.findall(r'"((?:[^"\\\n]|\\.)*)"', js) if re.match(r"[A-ZÆØÅ«][^\W\d_]+ [^\W\d_]", s) or re.search("[æøåÆØÅ]", s)]
    allowed = {"rød", "Rød", "risiko.rød", "mønster.om", "mønster.prøv"}
    assert [s for s in strings if s not in allowed and not re.fullmatch(r"[\w.]+", s)] == []


def test_no_hard_coded_messages_in_python():
    """Feilmeldinger som når brukeren, må gå gjennom msg()."""
    bad = []
    for path in sorted(collect.SRC.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args:
                a = node.exc.args[0]
                if isinstance(a, ast.JoinedStr) or isinstance(a, ast.Constant) and isinstance(a.value, str) and " " in a.value:
                    bad.append((path.name, node.lineno))
            if isinstance(node, ast.Dict) and path.name != "feedback.py":  # eksporten til utviklerne er på norsk
                for k, v in zip(node.keys, node.values, strict=True):
                    if isinstance(k, ast.Constant) and k.value in ("error", "message", "note") and isinstance(v, (ast.JoinedStr, ast.Constant)) \
                            and (isinstance(v, ast.JoinedStr) or isinstance(v.value, str) and v.value):
                        bad.append((path.name, v.lineno))
    assert bad == []


def test_labels_stay_apart_in_every_language():
    """To typer med ulikt navn må ikke få samme navn på et annet språk: da ville tellingen og kodene blandes."""
    for labels in (scan.LABELS, pseudonym.LABELS):
        for lang in OTHERS:
            nb = set(labels.values())
            assert len({tr(msg(x), lang).casefold() for x in nb}) == len(nb), lang


# ------------------------------------------------------------------ Msg
def test_msg_is_plain_norwegian_until_translated():
    m = plural(2, "{n} fil", "{n} filer")
    assert m == "2 filer" and isinstance(m, str) and tr(m, "en") == "2 files" and tr(m, "nb") == "2 filer"
    assert tr("2 filer", "en") == "2 filer"  # vanlig tekst, f.eks. fra et dokument, røres ikke
    nested = msg("Ikke lagret: {error}", error=msg("Ukjent fil."))
    assert tr(nested, "sv") == "Inte sparat: Okänd fil."
    assert tr(join([msg("gul"), msg("rød")]), "da") == "gul, rød"
    assert tr_deep({msg("Navn"): [msg("gul")], "Fil": "Fil"}, "en") == {"Name": ["yellow"], "Fil": "Fil"}
    # En verdi som selv ligner en plassholder, blir ikke tolket.
    assert tr(msg("Leser {name} ...", name="{error}"), "en") == "Reading {error} ..."


def test_language_is_remembered_and_falls_back(isolated_settings):
    assert i18n.language() == "nb"
    set_language("sv")
    assert json.loads((isolated_settings / "sprak.json").read_text(encoding="utf-8")) == {"language": "sv"}
    i18n._current = None
    assert i18n.language() == "sv"
    with pytest.raises(ValueError):
        set_language("de")
    for broken in ("", "[]", '{"language": ["sv"]}', '{"language": "xx"}'):
        (isolated_settings / "sprak.json").write_text(broken, encoding="utf-8")
        i18n._current = None
        assert i18n.language() == "nb"


# ------------------------------------------------------------------ språket endrer ikke funnene
@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.stem)
def test_findings_do_not_depend_on_language(path):
    doc = extract(path)
    base = [(f.category, f.text, f.level, f.severity) for f in find_all(doc)]
    for lang in ("da", "en"):
        set_language(lang)
        found = find_all(extract(path))
        assert [(f.category, f.text, f.level, f.severity) for f in found] == base
        for f in found:  # det brukeren ser om et funn, kan oversettes
            assert isinstance(f.label, Msg) and (not f.reason or isinstance(f.reason, Msg)), (f.label, f.reason)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_redacted_copy_has_labels_in_language_and_no_new_findings(lang, tmp_path):
    set_language(lang)
    src = tmp_path / "a.txt"
    src.write_text(MIXED, encoding="utf-8")
    found = find_all(extract(src))
    out = tmp_path / "ut.txt"
    rep = redact(src, out, targets_from_findings(found))
    assert rep.ok
    text = out.read_text(encoding="utf-8")
    assert f"[{tr(msg('NAVN'))}]" in text and "Nordmann" not in text
    assert [f.text for f in find_all(extract(out)) if "[" in f.text or "]" in f.text] == []


@pytest.mark.parametrize("lang", LANGUAGES)
def test_labels_alone_are_never_findings(lang):
    labels = [tr(msg(x), lang) for x in dict.fromkeys(match.LABELS.values())]
    text = "\n".join(f"Dette gjelder [{x}] og [{x}] i saken." for x in labels)
    assert find_all(extract_text(text)) == []


@pytest.mark.parametrize("lang", LANGUAGES)
def test_codes_made_in_one_language_are_restored_in_another(lang):
    set_language(lang)
    m = pseudonym.Mapping()
    r = m.pseudonymize(MIXED, find_all(extract_text(MIXED)))
    assert "Nordmann" not in r.text and tr(msg("Telefon")) + " 1" in r.text
    for other in LANGUAGES:
        set_language(other)
        assert m.restore(r.text).text == MIXED
    # Samme person har samme nummer etter byttet, med det nye ordet.
    set_language("en")
    assert "Phone 1" in m.pseudonymize(MIXED, find_all(extract_text(MIXED))).text


# ------------------------------------------------------------------ rapporter og innstillinger
def test_reports(tmp_path):
    (tmp_path / "liste.csv").write_text("Diagnose Hansen;Navn\nDiabetes;Kari Nordmann\n", encoding="utf-8")
    (tmp_path / "a.txt").write_text(MIXED, encoding="utf-8")
    batch = scan_path(tmp_path)
    data = {k: v for k, v in json.loads(to_json(batch)).items() if k != "created"}
    for lang in LANGUAGES:
        set_language(lang)
        page, table_ = to_html(batch), to_csv(batch)
        assert f'lang="{lang}"' in page
        assert tr(msg("Skannerapport")) in page and tr(msg("Navn")) in table_
        # Maskert rapport siterer aldri dokumentet, heller ikke kolonneoverskrifter.
        for shown in (page, table_):
            assert not re.search("Nordmann|14038540069|Diagnose Hansen", shown), lang
        # JSON er for andre programmer og er lik uansett språk.
        assert {k: v for k, v in json.loads(to_json(batch)).items() if k != "created"} == data
        if lang == "en":
            left = re.sub(r"<style.*?</style>|<[^>]+>", " ", page, flags=re.S)
            assert not re.search("[æøåÆØÅ]", left.replace("født/born", "")), left


def test_settings_file_is_the_same_in_every_language(isolated_settings):
    set_language("en")
    s = Settings(patterns=parse_patterns_text("Case | SAK-\\d{4} | red\nSag | SAG-\\d{4} | sort"))
    assert [p.severity for p in s.patterns] == ["rød", "svart"]
    assert format_patterns_text(s.patterns).splitlines()[0] == "Case | SAK-\\d{4} | red"
    save_settings(s)
    raw = (isolated_settings / "innstillinger.json").read_text(encoding="utf-8")
    set_language("sv")
    assert [p.severity for p in load_settings().patterns] == ["rød", "svart"]
    save_settings(load_settings())
    assert (isolated_settings / "innstillinger.json").read_text(encoding="utf-8") == raw
    assert "sprak" not in raw and "language" not in raw


# ------------------------------------------------------------------ siden
@pytest.fixture()
def server():
    s = testpage.serve(0, open_browser=False)
    token = s.RequestHandlerClass.token
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s, token
    s.shutdown()
    s.server_close()


def call(server, path, body):
    s, token = server
    req = urllib.request.Request(f"http://127.0.0.1:{s.server_port}{path}", json.dumps(body).encode(),
                                 {"X-Token": token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def test_switch_translates_answers_from_the_program(server):
    nb = call(server, "/analyze-text", {"text": MIXED})
    d = call(server, "/language-set", {"language": "en"})
    assert d["language"] == "en" and d["strings"]["Innstillinger"] == "Settings"
    en = call(server, "/analyze-text", {"text": MIXED})
    assert [f["key"] for f in nb["findings"]] == [f["key"] for f in en["findings"]]
    assert {f["category"] for f in nb["findings"]} != {f["category"] for f in en["findings"]}
    text = json.dumps([{k: v for k, v in f.items() if k not in ("text", "feedback", "level", "severity")} for f in en["findings"]], ensure_ascii=False)
    assert not re.search("[æøå]", text.replace("født/born", "").replace("Storgata", "")), text


# ------------------------------------------------------------------ «ingenting sendes ut»
def test_program_has_no_code_for_calling_out():
    """Siden «Om programmet» sier at dokumentene ikke forlater maskinen, og at det eneste programmet sender ut, er
    spørsmålet til GitHub om ny versjon. Ellers er eneste klient den som leverer en fil til vinduet som alt kjører,
    på samme maskin."""
    clients = {"urllib.request", "http.client", "requests", "httpx", "aiohttp", "ftplib", "smtplib", "socket", "ssl", "websocket"}
    for path in sorted(collect.SRC.glob("*.py")):
        used = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                used |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                used |= {node.module, *(f"{node.module}.{a.name}" for a in node.names)}
        if path.name == "update.py":
            assert used & clients <= {"urllib.request", "ssl"}, used & clients
        elif path.name != "instance.py":
            assert not used & clients, (path.name, used & clients)
    instance = (collect.SRC / "instance.py").read_text(encoding="utf-8")
    assert set(re.findall(r"https?://([^/:\"'{]+)", instance)) <= {"127.0.0.1"}
    upd = (collect.SRC / "update.py").read_text(encoding="utf-8")
    assert set(re.findall(r"https://([^/:\"'{]+)", upd)) == {"api.github.com", "github.com"}
    assert upd.count("urlopen(") == 1 and "RELEASES_URL" in upd.split("urlopen(")[0].rsplit("def ", 1)[1]
