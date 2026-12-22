"""Måler firma, adresser og helseopplysninger mot fasit i testdata/.

Kjør: uv run python tools/measure_categories.py [--holdout] [--verbose]

Per kategori: funnet av forventet, og falske treff. Et falskt treff er et funn i en
kategori som fasit sier er fullstendig («complete»), men som ikke står i fasit, eller et
funn på negativlisten. Falske treff telles både som sikre og mulige.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from xlent_scanner_light.extract import extract
from xlent_scanner_light.scan import find_all
from xlent_scanner_light.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
CATS = ("company", "address", "medical", "birth_date", "ethnicity", "religion", "political_opinion", "trade_union",
        "education", "criminal", "personnel", "username", "server_name", "file_path",
        "sexual_orientation")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def _match(a: str, b: str) -> bool:
    a, b = _norm(a), _norm(b)
    return a in b or b in a


def measure(testdata: Path = ROOT / "testdata", split: str = "tune", verbose: bool = False) -> dict:
    found = Counter()
    expected = Counter()
    fp = defaultdict(Counter)
    lines: list[str] = []
    for path in sorted((testdata / "fasit").glob("*.json")):
        fasit = json.loads(path.read_text(encoding="utf-8"))
        if fasit.get("split", "tune") != split:
            continue
        complete = set(fasit.get("complete", ()))
        hits = [h for h in find_all(extract(testdata / fasit["document"]), Settings()) if h.category in CATS]
        for item in fasit["findings"]:
            if item["category"] not in CATS or not item["required"]:
                continue
            expected[item["category"]] += 1
            if any(h.category == item["category"] and _match(h.text, item["text"]) for h in hits):
                found[item["category"]] += 1
            else:
                lines.append(f"BOM   {path.stem}: {item['category']} {item['text']!r}")
        # Hvert fasit-funn kan forklare så mange treff som «count» sier; flere treff på samme tekst
        # (for eksempel et partinavn både i en personsetning og i en nyhetssetning) teller som falske.
        left = [dict(i) for i in fasit["findings"]]
        for h in hits:
            item = next((i for i in left if i["category"] == h.category and i["count"] > 0
                         and _match(h.text, i["text"])), None)
            if item:
                item["count"] -= 1
            known = item is not None
            negative = any(n["must_not_be"] == h.category and _match(h.text, n["text"]) for n in fasit["must_not_flag"])
            if not known and (negative or h.category in complete):
                fp[h.category][h.level] += 1
                lines.append(f"FALSK {path.stem}: {h.category} [{h.level}] {h.text!r} ({h.reason})")
            elif verbose:
                lines.append(f"  ok  {path.stem}: {h.category} [{h.level}] {h.text!r}")
    for line in lines:
        print(line)
    for cat in CATS:
        print(f"[{split}] {cat:8} funnet {found[cat]} av {expected[cat]}. "
              f"Falske treff: {fp[cat]['sure']} sikre, {fp[cat]['possible']} mulige.")
    return {"found": dict(found), "expected": dict(expected), "fp": {k: dict(v) for k, v in fp.items()}}


if __name__ == "__main__":
    measure(split="holdout" if "--holdout" in sys.argv else "tune", verbose="--verbose" in sys.argv)
