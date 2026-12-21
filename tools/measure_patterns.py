"""Måler mønsterdetektorene (alt unntatt navn) mot fasit i testdata/.

Kjør: uv run python tools/measure_patterns.py [--verbose]
Kategorier uten detektor (f.eks. address) telles som ikke dekket.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

from xlent_scanner_light.extract import extract
from xlent_scanner_light.patterns import CATEGORIES, detect_patterns

ROOT = Path(__file__).resolve().parents[1]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def measure(testdata: Path = ROOT / "testdata", verbose: bool = False) -> dict:
    total = Counter()
    misses: list[str] = []
    fps: list[str] = []
    for fp in sorted((testdata / "fasit").glob("*.json")):
        fasit = json.loads(fp.read_text(encoding="utf-8"))
        found = detect_patterns(extract(testdata / fasit["document"]))
        for item in fasit["findings"]:
            cat = item["category"]
            if cat == "person_name" or cat not in CATEGORIES:
                continue
            key = "required" if item["required"] else "optional"
            total[key] += 1
            e = _norm(item["text"])
            n = sum(1 for f in found if f.category == cat and (e in _norm(f.text) or _norm(f.text) in e))
            if n >= 1:
                total[key + "_found"] += 1
            else:
                misses.append(f"{fp.stem}: {cat} {item['text']!r}" + ("" if item["required"] else " (valgfri)"))
        for neg in fasit["must_not_flag"]:
            cat = neg["must_not_be"]
            if cat not in CATEGORIES:
                continue
            n = _norm(neg["text"])
            hit = [f.text for f in found if f.category == cat and f.level == "sure" and (n in _norm(f.text) or _norm(f.text) in n)]
            if hit:
                fps.append(f"{fp.stem}: {cat} {neg['text']!r} <- {hit}")
        total["false_positives"] = len(fps)
        if verbose:
            print(f"== {fp.stem}")
            for f in found:
                print(f"  [{f.level}] {f.category}: {f.text!r} ({f.reason})")
    for m in misses:
        print("BOM  ", m)
    for f in fps:
        print("FALSK", f)
    print(
        f"Påkrevde: {total['required_found']} av {total['required']}. "
        f"Valgfrie: {total['optional_found']} av {total['optional']}. "
        f"Falske (sikre) treff på negativlisten: {total['false_positives']}."
    )
    return dict(total)


if __name__ == "__main__":
    measure(verbose="--verbose" in sys.argv)
