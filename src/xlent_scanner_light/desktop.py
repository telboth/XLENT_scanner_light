"""Windows: ikon ved klokken, varsler og start sammen med Windows.

Bruker Windows Forms, som PyWebView allerede laster på Windows, så ingen ny avhengighet trengs.
På andre systemer finnes ikke dette: da avsluttes programmet når vinduet lukkes.
"""
from __future__ import annotations

import sys
import threading
from collections.abc import Callable

from xlent_scanner_light import APP_NAME
from xlent_scanner_light.i18n import msg, tr

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MINIMIZED = "--minimert"


# ------------------------------------------------------------------ start med Windows
def autostart_available() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def autostart_enabled() -> bool:
    if not autostart_available():
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, APP_NAME)[0])
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    """Gjelder bare denne brukeren. Avinstallasjon fjerner verdien (se installer.iss)."""
    if not autostart_available():
        raise ValueError(msg("Start med Windows er bare tilgjengelig i det installerte programmet."))
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, f'"{sys.executable}" {MINIMIZED}')
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


def translate_context_menu() -> None:
    """Menyvalget i Utforsker følger språket i programmet. Finnes det ikke, ble det valgt bort ved
    installasjonen, og da legges det ikke til."""
    if not autostart_available():
        return
    import winreg

    from xlent_scanner_light.extract import SUPPORTED_SUFFIXES

    text = tr(msg("Skann med {app}", app=APP_NAME))
    for kind in [*(rf"SystemFileAssociations\{s}" for s in (*SUPPORTED_SUFFIXES, ".zip")), "Directory"]:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{kind}\shell\XlentScannerLight", 0,
                                winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
                if winreg.QueryValueEx(key, "")[0] != text:
                    winreg.SetValueEx(key, "", 0, winreg.REG_SZ, text)
        except OSError:
            continue


def message_box(text: str) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, tr(text), APP_NAME, 0x40)
    else:
        print(tr(text), file=sys.stderr)


# ------------------------------------------------------------------ ikon ved klokken
class Tray:
    """Ikonet vises mens mappevakten er på. Da skjuler krysset vinduet i stedet for å avslutte."""

    def __init__(self, window, on_open: Callable[[], None], on_alert: Callable[[], None]):
        self._on_open, self._on_alert = on_open, on_alert
        self._form = window.native
        self._icon = None
        self._active = False
        self._quitting = False
        self._explained = False
        self._items: list = []  # (menyvalg, norsk tekst)
        self._handlers: list = []  # .NET holder ikke Python-funksjonene i live for oss
        self._ui(self._create, wait=True)

    def _ui(self, func: Callable[[], None], wait: bool = False) -> None:
        from System import Action

        (self._form.Invoke if wait else self._form.BeginInvoke)(Action(func))

    @staticmethod
    def _async(func: Callable[[], None]) -> Callable:
        """PyWebView-kall fra vinduets egen tråd kan låse seg, så de kjøres fra en annen."""
        return lambda *_: threading.Thread(target=func, daemon=True).start()

    def _create(self) -> None:
        import System.Windows.Forms as WinForms
        from System.Drawing import Icon, SystemIcons

        icon = WinForms.NotifyIcon()
        try:
            icon.Icon = Icon.ExtractAssociatedIcon(sys.executable)
        except Exception:
            icon.Icon = SystemIcons.Information
        menu = WinForms.ContextMenuStrip()
        for text, func in ((msg("Åpne"), self._on_open), (msg("Avslutt"), self.quit)):
            item = WinForms.ToolStripMenuItem(tr(text))
            self._items.append((item, text))
            handler = self._async(func)
            item.Click += handler
            self._handlers.append(handler)
            menu.Items.Add(item)
        icon.ContextMenuStrip = menu
        opened, alerted = self._async(self._on_open), self._async(self._on_alert)
        icon.DoubleClick += opened
        icon.BalloonTipClicked += alerted
        self._form.FormClosing += self._closing
        self._handlers += [opened, alerted, self._closing]
        self._icon = icon
        self._translate()

    def _translate(self) -> None:
        for item, text in self._items:
            item.Text = tr(text)
        if self._icon is not None:
            self._icon.Text = tr(msg("{app}: mappevakten er på", app=APP_NAME))[:63]  # Windows tar ikke imot flere tegn

    def language_changed(self) -> None:
        self._ui(self._translate)

    def _closing(self, sender, args) -> None:
        import System.Windows.Forms as WinForms

        # Når Windows slås av, skal programmet ikke stå i veien.
        if self._quitting or not self._active or args.CloseReason != WinForms.CloseReason.UserClosing:
            return
        args.Cancel = True
        sender.Hide()
        if not self._explained:
            self._explained = True
            self._balloon(tr(msg("Mappevakten er fortsatt på")),
                          tr(msg("Høyreklikk ikonet ved klokken for å åpne eller avslutte programmet.")))

    def _balloon(self, title: str, text: str) -> None:
        import System.Windows.Forms as WinForms

        if self._icon is not None and self._icon.Visible:
            self._icon.ShowBalloonTip(10_000, title, text, getattr(WinForms.ToolTipIcon, "None"))

    def set_active(self, on: bool) -> None:
        def apply() -> None:
            self._active = on
            if self._icon is not None:
                self._icon.Visible = on

        self._ui(apply)

    def notify(self, title: str, text: str) -> None:
        self._ui(lambda: self._balloon(title, text))

    def show_window(self) -> None:
        def show() -> None:
            import System.Windows.Forms as WinForms

            self._form.Show()
            if self._form.WindowState == WinForms.FormWindowState.Minimized:
                self._form.WindowState = WinForms.FormWindowState.Normal
            self._form.Activate()

        self._ui(show)

    def quit(self) -> None:
        self._quitting = True
        # Ikke window.destroy(): den venter på at vinduet har vært vist, og det har det ikke når
        # programmet startet skjult med Windows.
        self._ui(self._form.Close)

    def dispose(self) -> None:
        """Kalles når vinduet er lukket; uten dette blir ikonet stående til musen passerer det."""
        icon, self._icon = self._icon, None
        if icon is not None:
            icon.Visible = False
            icon.Dispose()
