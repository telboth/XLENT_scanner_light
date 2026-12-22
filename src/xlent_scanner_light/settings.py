"""Lokale innstillinger: hviteliste, svarteliste og ignorering i mappeskanning.

Lagres som JSON i brukerens programdatamappe, aldri i dokumentmappen og aldri på nett:
  Windows: %APPDATA%\\xlent-scanner-light\\innstillinger.json
  macOS:   ~/Library/Application Support/xlent-scanner-light/innstillinger.json
  Linux:   ~/.config/xlent-scanner-light/innstillinger.json
Miljøvariabelen XLENT_LIGHT_DATA_DIR overstyrer mappen (brukes i tester).
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

FILE_NAME = "innstillinger.json"
SCHEMA_VERSION = 1
# Grense for hver liste, slik at en feil import ikke gjør skanningen treg.
MAX_ENTRIES = 5000
MAX_ENTRY_LEN = 300

# Filer som alltid hoppes over i mappeskanning: Office-låsefiler og systemfiler.
DEFAULT_IGNORE = ["~$*", ".~lock.*", "Thumbs.db", "desktop.ini", ".DS_Store", ".git", "__pycache__", "node_modules"]


def app_data_dir() -> Path:
    override = os.environ.get("XLENT_LIGHT_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "xlent-scanner-light"


def settings_path() -> Path:
    return app_data_dir() / FILE_NAME


def _clean(values, limit: int = MAX_ENTRIES) -> list[str]:
    """Trimmer, fjerner tomme og like (uten hensyn til store/små bokstaver), beholder rekkefølgen."""
    out: list[str] = []
    seen: set[str] = set()
    for v in values or []:
        if not isinstance(v, str):
            continue
        v = " ".join(v.split())[:MAX_ENTRY_LEN]
        key = v.casefold()
        if v and key not in seen:
            seen.add(key)
            out.append(v)
        if len(out) >= limit:
            break
    return out


@dataclass
class Settings:
    # Tekst som aldri skal regnes som funn (falske treff), uavhengig av kategori.
    allow: list[str] = field(default_factory=list)
    # Ord og uttrykk som alltid skal regnes som sensitive (hele ord, uten hensyn til store/små).
    deny: list[str] = field(default_factory=list)
    # Filnavn- eller mappemønstre som hoppes over i mappeskanning (f.eks. "*.tmp", "Arkiv").
    ignore: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE))

    def __post_init__(self) -> None:
        self.allow = _clean(self.allow)
        self.deny = _clean(self.deny)
        self.ignore = _clean(self.ignore)
        self._allow_keys = {_key(t) for t in self.allow}
        self._deny_re = _deny_regex(self.deny)

    # ------------------------------------------------------------ bruk
    def is_allowed(self, text: str) -> bool:
        return _key(text) in self._allow_keys

    def deny_matches(self, text: str):
        """Treff fra svartelisten i en tekst: (start, slutt, uttrykk)."""
        if self._deny_re is None:
            return []
        return [(m.start(), m.end(), m.group(0)) for m in self._deny_re.finditer(text)]

    def is_ignored(self, rel_path: str | Path) -> bool:
        """Sann når filen eller en av mappene den ligger i passer et ignoreringsmønster.
        Mønstre med skråstrek sammenlignes med hele den relative stien."""
        rel = PurePosixPath(str(rel_path).replace("\\", "/"))
        parts = [p.casefold() for p in rel.parts]
        whole = str(rel).casefold()
        for pat in self.ignore:
            p = pat.replace("\\", "/").strip("/").casefold()
            if not p:
                continue
            if "/" in p:
                if fnmatch.fnmatchcase(whole, p) or fnmatch.fnmatchcase(whole, p + "/*"):
                    return True
            elif any(fnmatch.fnmatchcase(part, p) for part in parts):
                return True
        return False

    def to_dict(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if not k.startswith("_")}
        return {"version": SCHEMA_VERSION, **d}

    @classmethod
    def from_dict(cls, data: dict) -> Settings:
        if not isinstance(data, dict):
            raise ValueError("Innstillingene må være et JSON-objekt.")
        kwargs = {}
        for name in ("allow", "deny", "ignore"):
            if name in data:
                if not isinstance(data[name], list):
                    raise ValueError(f"«{name}» må være en liste.")
                kwargs[name] = data[name]
        return cls(**kwargs)


def _key(text: str) -> str:
    return " ".join(text.split()).casefold()


def _deny_regex(words: list[str]):
    if not words:
        return None
    alts = sorted((re.escape(w).replace(r"\ ", r"\s+") for w in words), key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)", re.IGNORECASE)


def load_settings(path: Path | None = None) -> Settings:
    """Leser innstillingene. Mangler filen, brukes standardverdier.
    Er filen ødelagt, flyttes den til .bak og standardverdier brukes."""
    p = path or settings_path()
    if not p.exists():
        return Settings()
    try:
        return Settings.from_dict(json.loads(p.read_text(encoding="utf-8")))
    except (ValueError, UnicodeDecodeError):
        try:
            p.replace(p.with_suffix(".json.bak"))
        except OSError:
            pass
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    p = path or settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(settings.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)  # atomisk: en avbrutt lagring ødelegger ikke filen
    return p
