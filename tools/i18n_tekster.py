"""Samler alle tekster brukeren kan se, og finner dem som mangler oversettelse.

Brukes av tests/test_i18n.py. Fra kommandolinjen:
  uv run python tools/i18n_tekster.py              viser tekster som mangler, eller som ikke lenger brukes
  uv run python tools/i18n_tekster.py --regneark tekster.xlsx   lager et regneark for korrekturlesing
"""
from __future__ import annotations

import ast
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from xlent_scanner_light import (
    business,
    helptexts,
    match,
    ooxml,
    pattern_examples,
    patterns,
    pseudonym,
    report,
    risk,
    scan,
    settings,
    testpage,
)
from xlent_scanner_light.i18n import LANGUAGES, table

SRC = Path(scan.__file__).parent
CALLS = {"msg": (0,), "plural": (1, 2)}  # hvilke argumenter som er tekst
# Kommandolinjen og loggen er for utviklere og er på norsk.
LETTERS = re.compile(r"[^\W\d_]")


def python_calls() -> dict[str, set[str]]:
    """{tekst: argumentnavn} for hvert kall med fast tekst i Python-koden."""
    out: dict[str, set[str]] = {}
    for path in sorted(SRC.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
            texts: list[ast.expr] = [node.args[i] for i in CALLS.get(name, ()) if i < len(node.args)]
            given = {k.arg for k in node.keywords if k.arg} | ({"n"} if name == "plural" else set())
            if name == "add" and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "c":
                texts = node.args[:1]  # signalene i names.py
            elif name == "_lines":
                texts, given = node.args[2:3], given | {"n"}
            elif name == "head" and path.name == "report.py":
                texts = node.args
            for t in texts:
                if isinstance(t, ast.Constant) and isinstance(t.value, str):
                    out.setdefault(t.value, set()).update(given)
    return out


def python_lists() -> set[str]:
    """Tekster som ligger i oppslag og oversettes der de brukes."""
    ex = pattern_examples.EXAMPLES
    return {
        *scan.LABELS.values(), *business.CATEGORIES.values(), *patterns.CATEGORIES.values(), *match.LABELS.values(), "SLADDET",
        *pseudonym.LABELS.values(), pseudonym.OTHER, *settings.OPTIONAL_GROUPS.values(), *risk.LEVELS, *risk.SUMMARY.values(),
        *risk.ACTION.values(), *report.LEVEL_TEXT.values(), *report.CSV_HEADER, *testpage.LIST_NAMES.values(),
        *(label for _key, label in ooxml._PART_LABELS), *(label for label, _rx in patterns._SECRET_PATTERNS),
        *(e["name"] for e in ex), *(e["help"] for e in ex), *map(str, helptexts.all_texts().values()),
    }


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "title", "code"):
            self._skip += 1
        for key, value in attrs:
            if key in ("placeholder", "title", "aria-label", "alt") and value:
                self.texts.append(value.removeprefix("Forklaring: "))

    def handle_endtag(self, tag):
        if tag in ("script", "style", "title", "code"):
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.texts.append(" ".join(data.split()))


def page_static() -> set[str]:
    """Teksten som står fast i HTML-en, delt slik siden selv deler den (se STATIC i index.html)."""
    p = _Page()
    p.feed(testpage.PAGE)
    return {t for t in p.texts if LETTERS.search(t) and not re.search(r"__[A-Z_]+__", t) and t != "XLENT"}


def script() -> str:
    return re.search(r"<script nonce[^>]*>(.*)</script>", testpage.PAGE, re.S).group(1)


_JS_CALL = re.compile(r'(?<![\w.])(?:T|H)\((?:s\.kind[^?]*\? )?("(?:[^"\\]|\\.)*")(?: : ("(?:[^"\\]|\\.)*"))?|(?<![\w.])plural\([^"]*?("(?:[^"\\]|\\.)*"), ("(?:[^"\\]|\\.)*")')


def page_script() -> set[str]:
    """Tekstene i T("…"), H("…") og plural(n, "…", "…"), og oppslagene RISK_TEXT og LIST_TEXT."""
    js = script()
    out = {ast.literal_eval(g) for m in _JS_CALL.finditer(js) for g in m.groups() if g}
    for name in ("RISK_TEXT", "LIST_TEXT"):
        body = re.search(rf"const {name} = \{{(.*?)\}};", js, re.S).group(1)
        out |= set(re.findall(r':\s*"([^"]+)"', body))
    return out


def all_texts() -> set[str]:
    return set(python_calls()) | python_lists() | page_static() | page_script()


def missing() -> dict[str, list[str]]:
    t = table()
    return {s: gone for s in sorted(all_texts()) if LETTERS.search(re.sub(r"\{\w+\}", "", s))
            and (gone := [lang for lang in LANGUAGES if lang != "nb" and not t.get(s, {}).get(lang)])}


def write_review(path: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Tekster"
    langs = [lang for lang in LANGUAGES if lang != "nb"]
    ws.append(["Norsk", *(LANGUAGES[lang] for lang in langs), "Forslag til retting"])
    for nb, t in table().items():
        ws.append([nb, *(t[lang] for lang in langs), ""])
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for col in "ABCDE":
        ws.column_dimensions[col].width = 55
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)


if __name__ == "__main__":
    if "--regneark" in sys.argv:
        write_review(sys.argv[sys.argv.index("--regneark") + 1])
        sys.exit(0)
    gaps = missing()
    for text, langs in gaps.items():
        print(f"[{' '.join(langs)}] {text}")
    unused = sorted(set(table()) - all_texts())
    for text in unused:
        print(f"[brukes ikke] {text}")
    sys.exit(1 if gaps or unused else 0)
