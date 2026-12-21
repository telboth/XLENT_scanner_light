"""Størrelsesgrense for bygget program. Feiler (kode 1) hvis en grense overskrides.

Kjør: python tools/check_size.py --dir "dist/XLENT scanner light" [--installer dist/installer/*.exe]
v1.9.20 til sammenligning: Windows-installer 271 MB.
"""
from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

MAX_DIR_MB = 150  # installert mappe
MAX_INSTALLER_MB = 60  # nedlastbar installer


def dir_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--installer")
    args = ap.parse_args()
    ok = True
    d = Path(args.dir)
    size = dir_size(d) / 2**20
    print(f"Installert mappe: {size:.1f} MB (grense {MAX_DIR_MB} MB)")
    biggest = sorted(((p.stat().st_size, p) for p in d.rglob("*") if p.is_file()), reverse=True)[:8]
    for b, p in biggest:
        print(f"  {b / 2**20:6.1f} MB  {p.relative_to(d)}")
    ok &= size <= MAX_DIR_MB
    if args.installer:
        files = glob.glob(args.installer)
        if not files:
            print("Fant ingen installer:", args.installer)
            return 1
        isize = Path(files[0]).stat().st_size / 2**20
        print(f"Installer: {isize:.1f} MB (grense {MAX_INSTALLER_MB} MB)")
        ok &= isize <= MAX_INSTALLER_MB
    print("OK" if ok else "FOR STORT")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
