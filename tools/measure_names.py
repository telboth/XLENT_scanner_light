"""Måler navnegjenkjenningen mot fasit i testdata/.

Kjør: uv run python tools/measure_names.py [--verbose] [--holdout]
Skriver treff/bom per dokument og en samlet linje. Brukes også av testene.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from xlent_scanner_light.extract import extract
from xlent_scanner_light.names import detect_names

ROOT = Path(__file__).resolve().parents[1]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def _covers(finding: str, expected: str) -> bool:
    f, e = _norm(finding), _norm(expected)
    if f == e or e in f:
        return True
    # Et funn som dekker nesten hele et langt navn (3+ ledd) godtas.
    return f in e and len(e.split()) >= 3 and len(f.split()) >= len(e.split()) - 1


def measure(testdata: Path = ROOT / "testdata", verbose: bool = False, split: str = "tune") -> dict:
    """Måler ett delsett: "tune" (brukes til justering) eller "holdout" (bare måling).
    Fasit uten "split" regnes som "tune"."""
    total = {"required": 0, "required_found": 0, "optional": 0, "optional_found": 0, "false_positives": 0}
    report = []
    for fp in sorted((testdata / "fasit").glob("*.json")):
        fasit = json.loads(fp.read_text(encoding="utf-8"))
        if fasit.get("split", "tune") != split:
            continue
        doc = extract(testdata / fasit["document"])
        found = detect_names(doc)
        texts = [f.text for f in found]
        misses, fps = [], []
        for item in fasit["findings"]:
            if item["category"] != "person_name":
                continue
            key = "required" if item["required"] else "optional"
            total[key] += 1
            if any(_covers(t, item["text"]) for t in texts):
                total[key + "_found"] += 1
            else:
                misses.append(item["text"] + ("" if item["required"] else " (valgfri)"))
        for neg in fasit["must_not_flag"]:
            if neg["must_not_be"] != "person_name":
                continue
            n = _norm(neg["text"])
            hit = [t for t in texts if _norm(t) in n or n in _norm(t)]
            if hit:
                fps.append(f"{neg['text']} <- {hit}")
        total["false_positives"] += len(fps)
        report.append((fp.stem, misses, fps, found))
    if verbose:
        for stem, misses, fps, found in report:
            print(f"== {stem}")
            for m in misses:
                print(f"  BOM   {m}")
            for f in fps:
                print(f"  FALSK {f}")
            for f in found:
                print(f"  funn  [{f.level} {f.score:g}] {f.text!r}: {f.explain()}")
    print(
        f"[{split}] Påkrevde navn: {total['required_found']} av {total['required']}. "
        f"Valgfrie: {total['optional_found']} av {total['optional']}. "
        f"Falske treff på negativlisten: {total['false_positives']}."
    )
    return total


if __name__ == "__main__":
    # Holdout skal bare måles, ikke brukes til å justere vekter. Vis detaljer kun for tune.
    measure(verbose="--verbose" in sys.argv, split="tune")
    if "--holdout" in sys.argv:
        measure(split="holdout")
