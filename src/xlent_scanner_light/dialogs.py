"""Mappevelger for testsiden i nettleseren.

En nettside kan ikke få vite den fulle stien til en mappe brukeren velger. Derfor
åpner den lokale serveren systemets egen mappevelger i en egen prosess og sender
stien tilbake. Programvinduet (PyWebView) bruker sin egen dialog og trenger ikke dette.

Windows: PowerShell med FolderBrowserDialog (følger med Windows).
macOS:   osascript «choose folder».
Linux:   zenity eller kdialog hvis installert, ellers tkinter hvis Python har det.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from xlent_scanner_light.i18n import msg, tr

TIMEOUT = 15 * 60  # sekunder; dialogen lukkes ikke av seg selv før dette


class NoDialog(RuntimeError):
    """Ingen mappevelger er tilgjengelig på denne maskinen."""


_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true; ShowInTaskbar = $false}
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = '__TITLE__'
$d.ShowNewFolderButton = $true
if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
  [Console]::Out.Write($d.SelectedPath)
}
$owner.Dispose()
"""

_TK = (
    "import tkinter as tk\n"
    "from tkinter import filedialog\n"
    "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
    "p = filedialog.askdirectory(title=%r, mustexist=True)\n"
    "import sys; sys.stdout.buffer.write((p or '').encode('utf-8'))\n"
)


def _command() -> list[str]:
    title = tr(msg("Velg mappe"))
    if sys.platform == "win32":
        # Full sti: Windows leter ellers i arbeidsmappen først, og der kan det ligge hva som helst.
        system = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        ps = str(system) if system.is_file() else shutil.which("pwsh")
        if ps:
            return [ps, "-NoProfile", "-STA", "-NonInteractive", "-Command", _PS.replace("__TITLE__", title.replace("'", "''"))]
    elif sys.platform == "darwin":
        return ["osascript", "-e", f'POSIX path of (choose folder with prompt "{title}")']
    else:
        if shutil.which("zenity"):
            return ["zenity", "--file-selection", "--directory", f"--title={title}"]
        if shutil.which("kdialog"):
            return ["kdialog", "--getexistingdirectory", ".", "--title", title]
    try:
        import tkinter  # noqa: F401
    except ImportError as exc:
        raise NoDialog(msg("Fant ingen mappevelger på denne maskinen. Skriv inn stien i stedet.")) from exc
    return [sys.executable, "-c", _TK % title]


def choose_folder() -> str | None:
    """Viser mappevelgeren og returnerer valgt sti, eller None hvis brukeren avbrøt."""
    cmd = _command()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # ingen konsollvindu som blinker på Windows
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NoDialog(msg("Mappevelgeren kunne ikke åpnes. Skriv inn stien i stedet.")) from exc
    path = proc.stdout.decode("utf-8", errors="replace").strip()
    if sys.platform == "darwin" and path.endswith("/") and len(path) > 1:
        path = path.rstrip("/")
    return path or None
