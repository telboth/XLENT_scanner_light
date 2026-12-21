"""Sikrer at testsettet og fasit henger sammen før detektorer bygges."""
import json
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTDATA = ROOT / "testdata"


def test_fasit_matches_documents():
    verifier = runpy.run_path(str(ROOT / "tools" / "verifiser_fasit.py"))
    assert verifier["main"](TESTDATA) == 0


def test_fasit_schema_basics():
    files = sorted((TESTDATA / "fasit").glob("*.json"))
    assert len(files) == 15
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
    assert splits.count("holdout") == 3
