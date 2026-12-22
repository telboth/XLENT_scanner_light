"""Programvindu for Redaction Scanner.

Starter den lokale serveren (bare 127.0.0.1, tilfeldig port, token per oppstart) og
viser siden i et eget vindu med PyWebView. På Windows brukes Edge WebView2, som
følger med Windows 10 og 11. Dokumenter og funn sendes aldri ut av maskinen; det eneste
programmet sender ut, er spørsmålet om ny versjon (se update.py).

Er programmet allerede åpent, brukes det vinduet (se instance.py). Er mappevakten på, skjuler
krysset vinduet på Windows, og programmet ligger ved klokken (se desktop.py).

Krever tillegget ``app``: ``uv sync --extra app``.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import threading
from pathlib import Path

from xlent_scanner_light import APP_NAME, __version__, desktop, privacy
from xlent_scanner_light.i18n import msg, tr
from xlent_scanner_light.instance import Instance
from xlent_scanner_light.settings import app_data_dir
from xlent_scanner_light.testpage import page_url, serve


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
        # PDF-motorene og Office-lesingen må være med i bygget.
        import pypdfium2
        from docx import Document

        pdf = pypdfium2.PdfDocument.new()
        pdf.new_page(200, 200)
        pdf.save(Path(tmp) / "d.pdf")
        redact(Path(tmp) / "d.pdf", Path(tmp) / "e.pdf")
        word = Document()
        word.core_properties.author = "Kari Nordmann"
        word.add_paragraph(text)
        word.save(Path(tmp) / "f.docx")
        assert redact(Path(tmp) / "f.docx", Path(tmp) / "g.docx").ok
        assert Document(Path(tmp) / "g.docx").core_properties.author == ""
    print(f"{APP_NAME} {__version__}: selvtest OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in args:
        return selftest()
    # Høyreklikk i Utforsker gir stien som argument. Alt som ikke er et valg, er en sti.
    paths = [str(Path(a.strip('"')).absolute()) for a in args if a and not a.startswith("--")]
    minimized = desktop.MINIMIZED in args
    instance = Instance()
    if "--avslutt" in args:
        # Brukes av installasjonsprogrammet, så filene ikke er i bruk når de byttes ut eller fjernes.
        pid = instance.running_pid()
        if instance.acquire_or_send({"quit": True}, timeout=5) == "primary":
            instance.close()
            return 0
        return 0 if instance.wait_until_free(pid) else 1
    outcome = instance.acquire_or_send({"paths": paths, "minimized": minimized})
    if outcome == "sent":
        return 0
    if outcome == "failed":
        desktop.message_box(msg("Programmet kjører allerede, men svarer ikke. Avslutt det i Oppgavebehandling og prøv igjen."))
        return 1
    system_tmp = tempfile.tempdir
    own_tmp = _use_own_temp()
    try:
        return _run_window(instance, [Path(p) for p in paths], minimized)
    finally:
        tempfile.tempdir = system_tmp
        shutil.rmtree(own_tmp, ignore_errors=True)
        instance.close()


def _use_own_temp() -> Path:
    """Midlertidige filer kan være hele dokumenter. De slettes etter bruk, men blir liggende hvis
    programmet eller maskinen stopper brått. Derfor får programmet sin egen midlertidige mappe,
    som tømmes ved hver oppstart. Kalles bare av den som holder låsen (se instance.py)."""
    base = Path(tempfile.gettempdir()) if sys.platform == "win32" else app_data_dir()
    own = base / "xlent-scanner-light-midlertidig"
    shutil.rmtree(own, ignore_errors=True)
    own.mkdir(mode=0o700, parents=True, exist_ok=True)
    tempfile.tempdir = str(own)
    return own


def _language_hook(window, get_tray):
    """Det som ligger utenfor siden, men likevel følger språkvalget: filtypen i lagre-dialogen,
    menyen ved klokken og menyvalget i Utforsker. Resten av dialogene følger Windows."""
    def changed() -> None:
        if isinstance(getattr(window, "localization", None), dict):
            window.localization["windows.fileFilter.allFiles"] = tr(msg("Alle filer"))
        desktop.translate_context_menu()
        if (tray := get_tray()) is not None:
            tray.language_changed()

    return changed


def _run_window(instance: Instance, paths: list[Path], minimized: bool) -> int:
    try:
        import webview
    except ImportError:
        print("Programvinduet krever PyWebView. Installer med: uv sync --extra app", file=sys.stderr)
        return 1

    holder: dict = {}
    server = serve(0, open_browser=False, save_dialog=lambda name: holder["ask"](name),
                   folder_dialog=lambda: holder["folder"]())
    handler = server.RequestHandlerClass
    opener, watch = handler.opener, handler.watch
    tray: desktop.Tray | None = None
    try:
        watch.resume()
        if minimized and not watch.enabled:
            return 0  # startet med Windows, men mappevakten er slått av: ingenting å gjøre
        if paths:
            opener.add(paths)
        url = page_url(server)
        window = webview.create_window(f"{APP_NAME} {__version__}", url, width=1320, height=900, min_size=(900, 600),
                                       hidden=minimized)
        language_changed = _language_hook(window, lambda: tray)
        language_changed()
        handler.language_changed = staticmethod(language_changed)
        holder["ask"] = _save_dialog_for(window)
        holder["folder"] = _folder_dialog_for(window)

        def show_window() -> None:
            if tray is not None:
                tray.show_window()
            else:
                window.show()
                window.restore()
            # Et skjult vindu kan ha satt tidsstyringen på pause; be siden sjekke med en gang.
            window.run_js("window.xlentPulse && xlentPulse()")

        def show_watch() -> None:
            opener.show_watch()
            show_window()

        def ready() -> None:
            nonlocal tray
            window.events.before_show.wait(60)  # vinduet må finnes før ikonet kan knyttes til det
            if sys.platform == "win32":
                tray = desktop.Tray(window, show_window, show_watch)
                tray.set_active(watch.enabled)
                watch.notifier, watch.on_change = tray.notify, tray.set_active
            handler.show_window = staticmethod(lambda: threading.Thread(target=show_window, daemon=True).start())
            handler.quit_app = staticmethod(tray.quit if tray is not None else window.destroy)
            instance.publish(server.server_address[1], handler.token)

        threading.Thread(target=server.serve_forever, daemon=True).start()
        privacy.exclude_from_error_reporting()
        privacy.quiet_webview(lambda error: desktop.message_box(msg("Vinduet kunne ikke åpnes ({error}).", error=error)))
        # private_mode: ingen informasjonskapsler eller hurtigbuffer lagres mellom oppstarter.
        webview.start(ready, private_mode=True)
        server.shutdown()
    finally:
        if tray is not None:
            tray.dispose()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
