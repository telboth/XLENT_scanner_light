"""Høyreklikkmenyen skal dekke nøyaktig de filtypene programmet kan skanne."""
import re
from pathlib import Path

from xlent_scanner_light.extract import SUPPORTED_SUFFIXES

ISS = (Path(__file__).resolve().parents[1] / "packaging" / "windows" / "installer.iss").read_text(encoding="utf-8")


def test_context_menu_covers_supported_types():
    kinds = re.findall(r'#define Kinds\[\d+\] "([^"]+)"', ISS)
    assert set(kinds) == {f"SystemFileAssociations\\{s}" for s in SUPPORTED_SUFFIXES | {".zip"}} | {"Directory"}
    assert f"#dim Kinds[{len(kinds)}]" in ISS and f"I < {len(kinds)};" in ISS
