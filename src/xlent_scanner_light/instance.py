"""Ett programvindu om gangen, og køen av filer som skal åpnes i det.

Windows starter en ny prosess for hver fil som er valgt når brukeren høyreklikker og velger
«Skann med Redaction Scanner». Den første prosessen holder en lås og viser vinduet. De andre finner den
gjennom ``kjorer.json`` (port og token for den lokale serveren), leverer stien sin og avslutter.
Låsen holdes av operativsystemet og slippes også hvis programmet krasjer.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from xlent_scanner_light.settings import app_data_dir

LOCK_FILE = "kjorer.lock"
INFO_FILE = "kjorer.json"
# Flere filer valgt i Utforsker kommer som hver sin prosess. Vent så lenge etter den siste.
GATHER_SECONDS = 0.8


class Instance:
    def __init__(self):
        self._fh = None
        self._info = app_data_dir() / INFO_FILE

    def acquire(self) -> bool:
        path = app_data_dir() / LOCK_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = path.open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        self._info.unlink(missing_ok=True)  # rester etter et krasj
        return True

    def publish(self, port: int, token: str) -> None:
        tmp = self._info.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"port": port, "token": token, "pid": os.getpid()}, fh)
        tmp.replace(self._info)

    def close(self) -> None:
        if self._fh:
            self._info.unlink(missing_ok=True)
            self._fh.close()  # slipper låsen
            self._fh = None

    def _send(self, message: dict) -> bool:
        try:
            info = json.loads(self._info.read_text(encoding="utf-8"))
            req = urllib.request.Request(
                f"http://127.0.0.1:{int(info['port'])}/instance", data=json.dumps(message).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Token": str(info["token"])}, method="POST")
            # Uten proxy: forespørselen skal aldri forlate maskinen.
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
                return r.status == 200
        except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
            return False

    def acquire_or_send(self, message: dict, timeout: float = 20.0) -> str:
        """«primary» når denne prosessen skal vise vinduet, «sent» når den som kjører har tatt
        imot meldingen, «failed» når den som kjører ikke svarer."""
        deadline = time.monotonic() + timeout
        while True:
            if self.acquire():
                return "primary"
            _allow_foreground()
            if self._send(message):
                return "sent"
            if time.monotonic() > deadline:
                return "failed"
            time.sleep(0.2)

    def running_pid(self) -> int:
        try:
            return int(json.loads(self._info.read_text(encoding="utf-8"))["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            return 0

    def wait_until_free(self, pid: int = 0, timeout: float = 15.0) -> bool:
        """Venter til programmet som kjører, er avsluttet (brukes av installasjonsprogrammet).
        Låsen slippes litt før prosessen er borte, og til da holder Windows programfilene låst."""
        deadline = time.monotonic() + timeout
        if pid and sys.platform == "win32":
            import ctypes

            kernel = ctypes.WinDLL("kernel32")
            kernel.OpenProcess.restype = ctypes.c_void_p
            handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if handle:
                kernel.WaitForSingleObject(ctypes.c_void_p(handle), int(timeout * 1000))
                kernel.CloseHandle(ctypes.c_void_p(handle))
        while time.monotonic() < deadline:
            if self.acquire():
                self.close()
                return True
            time.sleep(0.2)
        return False


def _allow_foreground() -> None:
    """Windows lar bare programmet brukeren nettopp startet, hente et vindu frem. Gi retten videre."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)


class OpenQueue:
    """Stier som skal åpnes i vinduet. Siden henter dem når den er klar."""

    def __init__(self):
        self._lock = threading.Lock()
        self._paths: list[Path] = []
        self._last = 0.0
        self._show_watch = False
        self.file: Path | None = None  # filen siden har lov til å hente innholdet av

    def add(self, paths: list[Path], gather: bool = True) -> None:
        with self._lock:
            self._paths += [p for p in paths if p not in self._paths]
            self._last = time.monotonic() if gather else 0.0

    def show_watch(self) -> None:
        with self._lock:
            self._show_watch = True

    def take_show_watch(self) -> bool:
        with self._lock:
            shown, self._show_watch = self._show_watch, False
            return shown

    def take(self) -> list[Path]:
        with self._lock:
            if not self._paths or time.monotonic() - self._last < GATHER_SECONDS:
                return []
            paths, self._paths = self._paths, []
            return paths
