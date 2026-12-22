"""Lokale innstillinger: hviteliste, svarteliste og ignorering."""
import json

from xlent_scanner_light.settings import (
    Settings,
    load_settings,
    save_settings,
    settings_path,
)


def test_defaults_when_missing():
    s = load_settings()
    assert s.allow == [] and s.deny == [] and "~$*" in s.ignore


def test_roundtrip_and_cleaning():
    s = Settings(allow=["  Delta  Lake ", "delta lake", ""], deny=["Prosjekt Ørn"], ignore=["*.tmp"])
    save_settings(s)
    t = load_settings()
    assert t.allow == ["Delta Lake"]
    assert t.deny == ["Prosjekt Ørn"] and t.ignore == ["*.tmp"]
    assert json.loads(settings_path().read_text(encoding="utf-8"))["version"] == 1


def test_corrupt_file_is_moved_aside():
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{ikke json", encoding="utf-8")
    assert load_settings().allow == []
    assert p.with_suffix(".json.bak").exists() and not p.exists()


def test_allow_is_case_and_space_insensitive():
    s = Settings(allow=["Random Forest"])
    assert s.is_allowed("random  forest") and not s.is_allowed("Random")


def test_deny_matches_whole_words_only():
    s = Settings(deny=["Ørn", "prosjekt falk"])
    text = "Prosjekt  Falk og ØRN, men ikke Ørnulf."
    assert [m[2] for m in s.deny_matches(text)] == ["Prosjekt  Falk", "ØRN"]


def test_ignore_patterns():
    s = Settings(ignore=["*.tmp", "Arkiv", "kunder/gammelt"])
    assert s.is_ignored("a/b/x.TMP")
    assert s.is_ignored("Arkiv/rapport.docx") and s.is_ignored("x/arkiv")
    assert s.is_ignored("kunder/gammelt/a.docx")
    assert not s.is_ignored("andre/gammelt/a.docx") and not s.is_ignored("rapport.docx")


def test_patterns_text_roundtrip():
    from xlent_scanner_light.settings import format_patterns_text, parse_patterns_text

    text = "# kommentar\nProsjektkode | PRJ-\\d{4} | rød\nSak | SAK-\\d+|CASE-\\d+\n\n"
    parsed = parse_patterns_text(text)
    assert parsed[0] == {"name": "Prosjektkode", "regex": "PRJ-\\d{4}", "severity": "rød", "ignore_case": True}
    assert parsed[1]["regex"] == "SAK-\\d+|CASE-\\d+" and parsed[1]["severity"] == "gul"
    s = Settings(patterns=parsed)
    assert parse_patterns_text(format_patterns_text(s.patterns)) == parsed


def test_patterns_text_errors_name_the_line():
    import pytest

    from xlent_scanner_light.settings import parse_patterns_text

    with pytest.raises(ValueError, match="Linje 2"):
        parse_patterns_text("A | a\nB | (")
    with pytest.raises(ValueError, match="Linje 1"):
        parse_patterns_text("bare navn")


def test_merge_and_version_check():
    import pytest

    from xlent_scanner_light.settings import merge

    base = Settings(allow=["A"], clients=["Kunde 1"], patterns=[{"name": "P", "regex": "x"}])
    new = Settings(allow=["a", "B"], clients=["Kunde 2"], patterns=[{"name": "p", "regex": "y"}], disabled=["url"])
    m = merge(base, new)
    assert m.allow == ["A", "B"] and m.clients == ["Kunde 1", "Kunde 2"]
    assert [p.regex for p in m.patterns] == ["y"] and m.disabled == ["url"]
    with pytest.raises(ValueError, match="nyere versjon"):
        Settings.from_dict({"version": 99})


def test_invalid_saved_pattern_falls_back_safely():
    import json

    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"patterns": [{"name": "x", "regex": "("}]}), encoding="utf-8")
    assert load_settings().patterns == []
