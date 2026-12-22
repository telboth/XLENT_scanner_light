"""Samler lisenstekstene for alle Python-pakker i miljøet til én fil som følger med programmet.

Kjør i byggemiljøet (windows.yml): uv run python tools/samle_lisenser.py <utfil>

Tar med navn, versjon, lisens og alle lisensfiler pakken selv legger ved (også de som følger med
innebygde biblioteker, som PDFium i pypdfium2). Pakker uten lisensfil listes med lisensfeltet.
"""
from __future__ import annotations

import re
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

ROOT_PACKAGE = "xlent-scanner-light"
EXTRAS = {"app"}
# PyInstaller legger sin oppstartskode (bootloader) i exe-filen, så lisensen følger med.
ALSO = ["pyinstaller"]

HEADER = """Redaction Scanner – lisenser for tredjepartskomponenter

Redaction Scanner er lisensiert under Apache License 2.0 (se LICENSE i kildekoden). XLENT-navnet og
-logoen er varemerker og omfattes ikke av lisensen. Programmet inneholder disse komponentene, hver
med sin egen lisens. Teksten under er hentet fra pakkene selv.
"""


def _license_name(meta) -> str:
    expr = meta.get("License-Expression")
    if expr:
        return expr
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    lic = (meta.get("License") or "").strip()
    return ", ".join(classifiers) or (lic.splitlines()[0][:120] if lic else "ikke oppgitt")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def runtime_packages() -> list:
    """Pakkene programmet faktisk bruker: avhengighetene til xlent-scanner-light (med «app»), rekursivt."""
    found: dict[str, object] = {}
    todo = [(ROOT_PACKAGE, EXTRAS)] + [(n, set()) for n in ALSO]
    while todo:
        name, extras = todo.pop()
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            continue
        key = _norm(dist.metadata["Name"])
        if key in found:
            continue
        found[key] = dist
        for req in dist.requires or []:
            req_name, _, marker = req.partition(";")
            m = re.search(r"extra\s*==\s*['\"]([^'\"]+)", marker)
            if m and m.group(1) not in extras:
                continue
            todo.append((re.split(r"[\s\[<>=!~(]", req_name.strip(), maxsplit=1)[0], set()))
    found.pop(_norm(ROOT_PACKAGE), None)
    return sorted(found.values(), key=lambda d: _norm(d.metadata["Name"]))


def collect() -> str:
    parts = [HEADER]
    for dist in runtime_packages():
        name = dist.metadata["Name"]
        parts.append("=" * 78 + f"\n{name} {dist.version}\nLisens: {_license_name(dist.metadata)}\n")
        files = [f for f in dist.files or [] if "/licenses/" in f"/{f.as_posix()}".lower()
                 or any(k in f.name.upper() for k in ("LICEN", "COPYING", "NOTICE"))]
        for f in sorted(files, key=str):
            try:
                text = Path(f.locate()).read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if text:
                parts.append(f"--- {f}\n{text}\n")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.write_text(collect(), encoding="utf-8")
    print(f"Skrev {out} ({out.stat().st_size // 1024} kB, {len(runtime_packages())} pakker)")
