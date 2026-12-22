"""Ser etter en nyere versjon på GitHub. Dette er det eneste programmet selv sender ut på nett.

- Ett vanlig oppslag i den offentlige listen over releaser for dette repoet. Forespørselen
  inneholder ingen identitet, versjon, innstillinger eller noe fra dokumentene. GitHub ser
  likevel IP-adressen, som ved alle besøk på et nettsted.
- Ingenting lastes ned eller installeres: svaret blir et varsel med versjonsnummer og en lenke
  som åpnes i nettleseren.
- Høyst ett oppslag per døgn ved oppstart (svaret huskes), og et eget oppslag når brukeren
  trykker «Se etter ny versjon». Kort tidsavbrudd; uten nett, bak en proxy som stopper det,
  eller ved for mange oppslag fra samme adresse skjer ingenting.
- Svaret er ikke til å stole på: bare lenker til releasesidene i dette repoet godtas, og ingen
  fritekst fra svaret vises.
- Kan slås av under Innstillinger.

Releasene er merket som forhåndsversjoner, så GitHubs «latest» finner dem ikke; listen leses i
stedet, og utkast hoppes over. En release med ``<!-- redaction-scanner: important -->`` i teksten
gjør oppdateringen viktig for alle som har en eldre versjon.
"""
from __future__ import annotations

import json
import re
import ssl
import time
import urllib.request
from dataclasses import dataclass

from xlent_scanner_light import __version__
from xlent_scanner_light.settings import app_data_dir

REPO = "telboth/XLENT_scanner_light"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
RELEASE_PAGE = f"https://github.com/{REPO}/releases/tag/"
IMPORTANT_MARK = "<!-- redaction-scanner: important -->"
INTERVAL = 24 * 3600  # sekunder mellom automatiske oppslag
TIMEOUT = 5  # sekunder
MAX_BYTES = 2_000_000
STATE_FILE = "oppdatering.json"
_TAG = re.compile(r"^v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})$")


@dataclass
class Update:
    version: str
    url: str
    important: bool

    def to_dict(self) -> dict:
        return {"version": self.version, "url": self.url, "important": self.important}


def parse_version(text: str) -> tuple[int, int, int] | None:
    m = _TAG.match(str(text).strip())
    return tuple(int(x) for x in m.groups()) if m else None


def _fetch() -> list:
    """Henter listen. Sertifikatet kontrolleres som vanlig. Ingen informasjonskapsler,
    ingen identitet; User-Agent kreves av GitHub og er bare programnavnet."""
    req = urllib.request.Request(RELEASES_URL, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "Redaction-Scanner"})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(len(data))  # for stort svar; vises aldri
    return json.loads(data)


def newest(releases, current: str = __version__) -> Update | None:
    """Den nyeste publiserte versjonen som er nyere enn ``current``, eller None."""
    mine = parse_version(current)
    if mine is None or not isinstance(releases, list):
        return None
    best: tuple | None = None
    important = False
    for r in releases:
        if not isinstance(r, dict) or r.get("draft") is not False:
            continue
        tag = r.get("tag_name")
        v = parse_version(tag) if isinstance(tag, str) else None
        url = r.get("html_url")
        if v is None or v <= mine or not isinstance(url, str) or url != RELEASE_PAGE + tag:
            continue
        if IMPORTANT_MARK in str(r.get("body") or ""):
            important = True
        if best is None or v > best[0]:
            best = (v, url)
    if best is None:
        return None
    return Update(".".join(map(str, best[0])), best[1], important)


def _state_path():
    return app_data_dir() / STATE_FILE


def _load_state() -> dict:
    try:
        d = json.loads(_state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(d: dict) -> None:
    try:
        p = _state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def check(force: bool = False, now: float | None = None, fetch=None, current: str = __version__) -> dict:
    """Ser etter ny versjon. Uten ``force`` brukes svaret fra siste oppslag hvis det er under ett
    døgn gammelt. Svarer {"checked": bool, "update": {...} | None, "error": bool}; feil er stille."""
    now = time.time() if now is None else now
    fetch = fetch or _fetch
    state = _load_state()
    last = state.get("checked_at")
    if not force and isinstance(last, (int, float)) and 0 <= now - last < INTERVAL:
        cached = state.get("releases")
        return {"checked": False, "update": _as_dict(newest(cached, current)) if cached else None, "error": False}
    try:
        releases = fetch()
    except Exception:  # uten nett, proxy, tidsavbrudd, grense hos GitHub, ugyldig svar
        _save_state({**state, "checked_at": now})
        return {"checked": True, "update": None, "error": True}
    # Bare det som trengs for å svare senere, ikke hele svaret.
    keep = [{k: r.get(k) for k in ("tag_name", "html_url", "draft")} | {"body": IMPORTANT_MARK if IMPORTANT_MARK in str(r.get("body") or "") else ""}
            for r in releases if isinstance(r, dict)] if isinstance(releases, list) else []
    _save_state({"checked_at": now, "releases": keep})
    return {"checked": True, "update": _as_dict(newest(keep, current)), "error": False}


def _as_dict(u: Update | None) -> dict | None:
    return u.to_dict() if u else None


def is_release_page(url: str) -> bool:
    """Bare releasesider i dette repoet kan åpnes fra varselet."""
    tag = url[len(RELEASE_PAGE):] if url.startswith(RELEASE_PAGE) else ""
    return parse_version(tag) is not None and url == RELEASE_PAGE + tag
