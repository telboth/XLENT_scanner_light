from pathlib import Path

from PIL import Image

PACKAGING = Path(__file__).resolve().parents[1] / "packaging"


def test_icon_has_windows_sizes_and_is_used_by_build():
    ico = PACKAGING / "windows" / "xlent_scanner_light.ico"
    with Image.open(ico) as im:
        assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= im.info["sizes"]
    assert f'icon="windows/{ico.name}"' in (PACKAGING / "xlent_scanner_light.spec").read_text(encoding="utf-8")
    assert f"SetupIconFile={ico.name}" in (PACKAGING / "windows" / "installer.iss").read_text(encoding="utf-8")
