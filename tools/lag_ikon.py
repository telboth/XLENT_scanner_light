"""Lager programikonet: den gule X-en fra XLENT-logoen på den grå fargen i topplinjen.

Kjør:  uv run python tools/lag_ikon.py [forhåndsvisning.png]

Hver størrelse tegnes for seg. I små størrelser fyller X-en mer av flaten, slik at den
fortsatt kan leses i oppgavelinjen og i Utforsker.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

ICO = Path(__file__).resolve().parents[1] / "packaging" / "windows" / "xlent_scanner_light.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
GREY, GOLD = "#5b6673", "#fbba00"
SCALE = 16  # tegnes større og skaleres ned for myke kanter

# De to delene av X-en i web/logo.svg, i logoens koordinater.
X_PARTS = (
    ((133.19, 0), (110.14, 0), (82, 34.26), (93.91, 47.03), (133.22, 0.03)),
    ((23.88, 0), (0, 0), (57, 61.06), (1.76, 124.95), (24.76, 124.95), (68.84, 73.95),
     (116.09, 124.95), (140.16, 124.95), (23.86, 0)),
)
X_WIDTH, X_HEIGHT = 140.16, 124.95


def draw_icon(size: int) -> Image.Image:
    side = size * SCALE
    img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, side - 1, side - 1), radius=side * 0.17, fill=GREY)
    share = 0.80 if size <= 24 else 0.74 if size <= 48 else 0.68
    k = side * share / X_WIDTH
    dx, dy = (side - X_WIDTH * k) / 2, (side - X_HEIGHT * k) / 2
    for part in X_PARTS:
        d.polygon([(dx + x * k, dy + y * k) for x, y in part], fill=GOLD)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> int:
    images = [draw_icon(s) for s in SIZES]
    images[-1].save(ICO, sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    print(f"{ICO.name}: {ICO.stat().st_size / 1024:.0f} kB")
    if len(sys.argv) > 1:
        width = sum(SIZES) + 24 * (len(SIZES) + 1)
        sheet = Image.new("RGB", (width, 2 * 304), "white")
        ImageDraw.Draw(sheet).rectangle((0, 304, width, 608), fill="#202020")
        x = 24
        for im in images:
            for top in (0, 304):
                sheet.paste(im, (x, top + 280 - im.height), im)
            x += im.width + 24
        sheet.save(sys.argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
