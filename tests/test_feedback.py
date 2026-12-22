"""Tilbakemelding om feiltreff skal aldri inneholde teksten fra dokumentet."""
import json

from xlent_scanner_light import feedback


def test_shape():
    assert feedback.shape("Kari Nordmann") == "Aaaa Aaaaaaaa"
    assert feedback.shape("com/file/d/1Ab-x9") == "aaa/aaaa/a/9Aa-a9"
    assert feedback.shape("Ærlig  Øst") == "Aaaaa Aaa"
    assert len(feedback.shape("x" * 500)) <= feedback.MAX_SHAPE + 1


def test_record_and_export_without_text():
    f = {"key": "person_name", "level": "mulig", "score": 2.5, "reason": "",
         "signals": [{"name": "fornavn i liste", "weight": 2}], "location": "Side 3, linje 4", "format": "pdf"}
    feedback.record({**f, "text": "Delta Lake"})
    feedback.record({**f, "key": "secret", "text": "Hemmelig Prosjekt"})
    raw = feedback.feedback_path().read_text(encoding="utf-8")
    assert "Delta" not in raw and "Lake" not in raw and "Prosjekt" not in raw
    assert "Side 3" not in raw  # bare typen plassering
    data = json.loads(feedback.export())
    assert data["count"] == 2
    e = data["false_positives"][0]
    assert e["shape"] == "Aaaaa Aaaa" and e["length"] == 10 and e["location_kind"] == "Side"
    assert e["signals"][0]["name"] == "fornavn i liste" and e["format"] == "pdf"
    feedback.clear()
    assert feedback.entries() == []


def test_entries_are_capped(monkeypatch):
    monkeypatch.setattr(feedback, "MAX_ENTRIES", 3)
    for i in range(5):
        feedback.record({"key": "x", "text": f"t{i}"})
    assert len(feedback.entries()) == 3
