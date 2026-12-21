"""Kjør dagens XLENT Scanner (v1.9.20) mot testsettet og mål mot fasit."""
import json
import re
import sys
from pathlib import Path

from xlent_scanner.scanner import scan_file

root = Path(sys.argv[1])
NAME_CATS = re.compile(r"(?i)person")


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


summary = {}
for fp in sorted((root / "fasit").glob("*.json")):
    fa = json.loads(fp.read_text(encoding="utf-8"))
    res = scan_file(root / fa["document"], include_purview_classification=False)
    if res.error:
        print(fp.stem, "FEIL:", res.error)
        continue
    found = [(f.category, norm(f.raw_text or f.text)) for f in res.findings]
    names = [t for c, t in found if NAME_CATS.search(c)]
    alltexts = [t for _, t in found]
    rows = []
    for item in fa["findings"]:
        exp = norm(item["text"])
        pool = names if item["category"] == "person_name" else alltexts
        hit = any(exp == t or exp in t or (len(t) >= 4 and t in exp) for t in pool)
        rows.append((item["category"], item["text"], item["required"], hit))
    fps = []
    for n in fa["must_not_flag"]:
        exp = norm(n["text"])
        pool = names if n["must_not_be"] == "person_name" else alltexts
        if any(t and (t in exp or exp in t) and len(t) >= 3 for t in pool):
            fps.append(n["text"])
    summary[fp.stem] = (rows, fps, sorted(set(c for c, _ in found)))
    print(f"\n== {fp.stem}  kategorier: {sorted(set(c for c, _ in found))}")
    for c, t, req, hit in rows:
        if not hit:
            print(f"  BOM  [{c}{'' if req else ', valgfri'}] {t}")
    for t in fps:
        print(f"  FALSK POSITIV  {t}")

tot = {"name": [0, 0], "other": [0, 0]}
fp_total = 0
for rows, fps, _ in summary.values():
    fp_total += len(fps)
    for c, _, req, hit in rows:
        if not req:
            continue
        k = "name" if c == "person_name" else "other"
        tot[k][0] += hit
        tot[k][1] += 1
print("\nPÅKREVDE TREFF: navn %d/%d, øvrige %d/%d; falske positive (negativliste): %d"
      % (tot["name"][0], tot["name"][1], tot["other"][0], tot["other"][1], fp_total))
