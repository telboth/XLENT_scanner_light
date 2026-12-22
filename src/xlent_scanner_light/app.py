"""Programvindu for XLENT scanner light.

Starter den lokale serveren (bare 127.0.0.1, tilfeldig port, token per oppstart) og
viser siden i et eget vindu med PyWebView. På Windows brukes Edge WebView2, som
følger med Windows 10 og 11. Ingenting sendes ut av maskinen.

Krever tillegget ``app``: ``uv sync --extra app``.
"""
from __future__ import annotations

import sys
import threading

from xlent_scanner_light import __version__
from xlent_scanner_light.testpage import serve

TITLE = "XLENT scanner light"


def _save_dialog_for(window):
    def ask(suggested_name: str) -> str | None:
        import webview

        result = window.create_file_dialog(webview.FileDialog.SAVE, save_filename=suggested_name)
        if not result:
            return None
        return result if isinstance(result, str) else result[0]

    return ask


def _folder_dialog_for(window):
    def ask() -> str | None:
        import webview

        result = window.create_file_dialog(webview.FileDialog.FOLDER)
        if not result:
            return None
        return result if isinstance(result, str) else result[0]

    return ask


def selftest() -> int:
    """Røyktest uten vindu, brukt i bygg-pipelinen: analyse og sladding av syntetisk tekst."""
    import tempfile
    from pathlib import Path

    from xlent_scanner_light.extract import extract_text
    from xlent_scanner_light.names import detect_names
    from xlent_scanner_light.patterns import detect_patterns
    from xlent_scanner_light.redact import redact
    from xlent_scanner_light.wordlists import load_wordlists

    text = "Kontaktperson: Kari Nordmann, tlf. 912 34 567, fødselsnummer 14038540069."
    doc = extract_text(text)
    names = [f.text for f in detect_names(doc)]
    cats = {p.category for p in detect_patterns(doc)}
    assert "Kari Nordmann" in names, names
    assert {"phone", "fodselsnummer_no"} <= cats, cats
    assert len(load_wordlists().first_names) > 50_000
    from xlent_scanner_light.scan import find_all

    biz = {f.category for f in find_all(extract_text("KONFIDENSIELT\nTimepris: 1 450 kr, se https://intranet.example.local"))}
    assert {"confidential", "rate", "url"} <= biz, biz
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "a.txt"
        src.write_text(text, encoding="utf-8")
        rep = redact(src, Path(tmp) / "b.txt")
        assert rep.ok and "912" not in (Path(tmp) / "b.txt").read_text(encoding="utf-8")
        import zipfile

        from xlent_scanner_light.report import to_html
        from xlent_scanner_light.scan import scan_path

        with zipfile.ZipFile(Path(tmp) / "c.zip", "w") as zf:
            zf.write(src, "mappe/a.txt")
        batch = scan_path(tmp)
        assert {f.rel for f in batch.files} == {"a.txt", "b.txt", "c.zip/mappe/a.txt"}, [f.rel for f in batch.files]
        assert batch.risk == "svart" and "912 34 567" not in to_html(batch)
        import pypdfium2  # noqa: F401  PDF-motoren må være med i bygget
    print(f"XLENT scanner light {__version__}: selvtest OK")
    return 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    try:
        import webview
    except ImportError:
        print("Programvinduet krever PyWebView. Installer med: uv sync --extra app", file=sys.stderr)
        return 1

    holder: dict = {}
    server = serve(0, open_browser=False, save_dialog=lambda name: holder["ask"](name),
                   folder_dialog=lambda: holder["folder"]())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    window = webview.create_window(f"{TITLE} {__version__}", url, width=1320, height=900, min_size=(900, 600))
    holder["ask"] = _save_dialog_for(window)
    holder["folder"] = _folder_dialog_for(window)
    try:
        # private_mode: ingen informasjonskapsler eller hurtigbuffer lagres mellom oppstarter.
        webview.start(private_mode=True)
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
