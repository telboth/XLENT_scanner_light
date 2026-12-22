"""Høyreklikkmenyen skal dekke nøyaktig de filtypene programmet kan skanne."""
import re
from pathlib import Path

from xlent_scanner_light import APP_NAME
from xlent_scanner_light.extract import SUPPORTED_SUFFIXES
from xlent_scanner_light.i18n import msg, tr

ISS = (Path(__file__).resolve().parents[1] / "packaging" / "windows" / "installer.iss").read_text(encoding="utf-8")


def test_context_menu_covers_supported_types():
    kinds = re.findall(r'#define Kinds\[\d+\] "([^"]+)"', ISS)
    assert set(kinds) == {f"SystemFileAssociations\\{s}" for s in SUPPORTED_SUFFIXES | {".zip"}} | {"Directory"}
    assert f"#dim Kinds[{len(kinds)}]" in ISS and f"I < {len(kinds)};" in ISS


def test_same_name_everywhere():
    """Navnet ligger i APP_NAME. Oppskriftene for bygg og installasjon kan ikke lese den, så de sjekkes her."""
    root = Path(__file__).resolve().parents[1]
    assert f'#define AppName "{APP_NAME}"' in ISS
    assert "AppId={{6F3D2A41-5C7B-4E8A-9B1D-3A2F7C9E4B10}" in ISS  # må aldri endres: da blir det to installasjoner
    assert (root / "packaging" / "xlent_scanner_light.spec").read_text(encoding="utf-8").count(f'name="{APP_NAME}"') == 2
    assert f"dist\\{APP_NAME}\\{APP_NAME}.exe" in (root / ".github" / "workflows" / "windows.yml").read_text(encoding="utf-8")
    for f in sorted((root / "src").rglob("*")):
        if f.suffix in (".py", ".html", ".json"):
            assert "XLENT scanner light" not in f.read_text(encoding="utf-8"), f


def test_installer_menu_text_matches_program():
    for lang, name in {"nb": "norwegian", "sv": "swedish", "da": "danish"}.items():
        assert f"{name}.ScanWith={tr(msg('Skann med {app}', app='{#AppName}'), lang)}" in ISS
    assert f"\nScanWith={tr(msg('Skann med {app}', app='{#AppName}'), 'en')}" in ISS
