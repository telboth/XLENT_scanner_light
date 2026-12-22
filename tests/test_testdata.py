"""Sikrer at testsettet og fasit henger sammen før detektorer bygges."""
import json
import runpy
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTDATA = ROOT / "testdata"


def test_fasit_matches_documents():
    verifier = runpy.run_path(str(ROOT / "tools" / "verifiser_fasit.py"))
    assert verifier["main"](TESTDATA) == 0


def test_fasit_schema_basics():
    files = sorted((TESTDATA / "fasit").glob("*.json"))
    assert len(files) == 57
    splits = []
    for fp in files:
        data = json.loads(fp.read_text(encoding="utf-8"))
        assert data["schema"] == "xlent-light-fasit/1"
        splits.append(data.get("split", "tune"))
        assert splits[-1] in {"tune", "holdout"}
        assert (TESTDATA / data["document"]).is_file()
        for item in data["findings"]:
            assert {"category", "text", "count", "required"} <= item.keys()
        for item in data["must_not_flag"]:
            assert {"text", "must_not_be", "reason"} <= item.keys()
    assert splits.count("holdout") == 17


def test_firma_adresser_helse_mot_fasit(capsys):
    """Alle påkrevde funn for firma, adresser og helse, og ingen sikre falske treff."""
    measure = runpy.run_path(str(ROOT / "tools" / "measure_categories.py"))["measure"]
    for split in ("tune", "holdout"):
        r = measure(TESTDATA, split=split)
        gaps = Counter()
        for fp in (TESTDATA / "fasit").glob("*.json"):
            data = json.loads(fp.read_text(encoding="utf-8"))
            if data.get("split", "tune") == split:
                gaps.update(i["category"] for i in data["findings"] if "known_gap" in i)
        for cat, n in r["expected"].items():
            assert r["found"].get(cat, 0) >= n - gaps[cat], (split, cat, r)
        assert all(v.get("sure", 0) == 0 for v in r["fp"].values()), (split, r)
