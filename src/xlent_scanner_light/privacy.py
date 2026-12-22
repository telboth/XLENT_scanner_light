"""Slår av det Windows ellers kan sende til Microsoft om programmet. Bare på Windows.

Vinduet er en WebView2 (Edge). Krasjer den, sendes et minneutdrag til Microsoft, og i minnet ligger teksten
fra dokumentene. Tre ting slås av:
- Krasjrapporter fra WebView2, med IsCustomCrashReportingEnabled: «Windows won't send crash data to
  Microsoft endpoint». Utdraget blir liggende i WebView2 sin midlertidige mappe, som tømmes (app.py).
- SmartScreen, med IsReputationCheckingRequired. Siden er lokal, så kontrollen har ingen nytte her.
- Windows Error Reporting for programmet selv, med WerAddExcludedApplication.
Kilder: https://learn.microsoft.com/microsoft-edge/webview2/concepts/data-privacy og
https://learn.microsoft.com/windows/win32/api/werapi/nf-werapi-weraddexcludedapplication

Diagnostikkdata om selve WebView2 styres av Windows-innstillingene og kan ikke slås av herfra.
Siden «Om programmet» sier det. Endres noe her, må den teksten også endres.
"""
from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)


def exclude_from_error_reporting() -> None:
    """Gjelder bare det installerte programmet: fra kildekoden er programfilen python.exe, som andre også bruker."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    import ctypes

    try:
        hr = ctypes.WinDLL("wer.dll").WerAddExcludedApplication(ctypes.c_wchar_p(Path(sys.executable).name), 0)
        if hr != 0:
            log.warning("WerAddExcludedApplication ga %#x", hr & 0xFFFFFFFF)
    except OSError:
        log.exception("Windows Error Reporting ble ikke slått av")


def quiet_webview(on_error: Callable[[str], None]) -> None:
    """Kalles før vinduet lages. PyWebView har ikke valg for dette, så klassen den bruker byttes ut med en som
    lager miljøet selv. Går det galt, åpnes ikke siden: bedre det enn et vindu som kan sende noe ut."""
    if sys.platform != "win32":
        return
    from webview.platforms import edgechromium as edge

    from Microsoft.Web.WebView2.Core import CoreWebView2Environment, CoreWebView2EnvironmentOptions  # isort: skip

    def smartscreen_off(sender, args) -> None:
        if args.IsSuccess:
            sender.CoreWebView2.Settings.IsReputationCheckingRequired = False

    base = edge.WebView2

    class QuietWebView(base):
        def EnsureCoreWebView2Async(self, _environment):
            props = self.CreationProperties

            def failed(exc: Exception) -> None:
                log.error("WebView2 kunne ikke startes: %s", exc)
                on_error(type(exc).__name__)

            def ready(task) -> None:
                try:
                    env = task.Result
                    controller = env.CreateCoreWebView2ControllerOptions()
                    controller.IsInPrivateModeEnabled = props.IsInPrivateModeEnabled
                    base.EnsureCoreWebView2Async(self, env, controller)
                except Exception as exc:  # noqa: BLE001 - .NET-feil
                    failed(exc)

            try:
                # Alle fem argumentene, ellers velger pythonnet en konstruktør som tar et COM-objekt.
                options = CoreWebView2EnvironmentOptions(props.AdditionalBrowserArguments, None, None, False, None)
                options.IsCustomCrashReportingEnabled = True
                # Fortsetter i vindustråden når miljøet er klart. Å vente her ville låst den.
                CoreWebView2Environment.CreateAsync(None, props.UserDataFolder, options).ContinueWith(
                    edge.Action[edge.Task[CoreWebView2Environment]](ready),
                    edge.TaskScheduler.FromCurrentSynchronizationContext())
            except Exception as exc:  # noqa: BLE001 - .NET-feil
                failed(exc)

    def create():
        view = QuietWebView()
        # Først i rekken, så den gjelder før PyWebView åpner siden.
        view.CoreWebView2InitializationCompleted += smartscreen_off
        return view

    edge.WebView2 = create
