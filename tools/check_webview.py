"""Åpner et vindu på Windows og leser av at krasjrapporter og SmartScreen faktisk er slått av (se privacy.py).

Kjør: uv run --extra app python tools/check_webview.py
"""
import subprocess
import sys
import threading

import webview

from xlent_scanner_light import privacy

TIMEOUT = 60


def main() -> int:
    errors, seen = [], {}
    if "--standard" not in sys.argv:  # til sammenligning: slik PyWebView gjør det alene
        privacy.quiet_webview(errors.append)
    window = webview.create_window("Prøve", html="<p>prøve</p>")

    def look() -> None:
        if not window.events.loaded.wait(TIMEOUT):
            errors.append("siden ble ikke lastet")
        else:
            # Laster .NET, så den må stå før importen fra System.
            from webview.platforms.winforms import BrowserView

            from System import Func, Object  # isort: skip

            view = BrowserView.instances[window.uid].browser.webview

            def read():
                core = view.CoreWebView2
                seen["smartscreen"] = core.Settings.IsReputationCheckingRequired
                seen["inprivate"] = core.Profile.IsInPrivateModeEnabled
                seen["krasjmappe"] = core.Environment.FailureReportFolderPath
                seen["mappe"] = core.Environment.UserDataFolder

            view.Invoke(Func[Object](read))
            seen["prosesser"] = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe'\" | ForEach-Object CommandLine"],
                capture_output=True, text=True, timeout=TIMEOUT).stdout.splitlines()[:2]
        window.destroy()

    webview.start(lambda: threading.Thread(target=look).start(), private_mode=True)
    for k, v in seen.items():
        print(f"{k}: {v}")
    ok = (not errors and seen.get("smartscreen") is False and seen.get("inprivate") is True)
    print("OK" if ok else f"FEIL: {errors or seen}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
