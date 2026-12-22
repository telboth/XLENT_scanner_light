"""Lokale innstillinger: hviteliste, svarteliste, kundeliste, egendefinerte mønstre,
ignorering i mappeskanning og hvilke detektorer som er slått på.

Lagres som JSON i brukerens programdatamappe, aldri i dokumentmappen og aldri på nett:
  Windows: %APPDATA%\\xlent-scanner-light\\innstillinger.json
  macOS:   ~/Library/Application Support/xlent-scanner-light/innstillinger.json
  Linux:   ~/.config/xlent-scanner-light/innstillinger.json
Miljøvariabelen XLENT_LIGHT_DATA_DIR overstyrer mappen (brukes i tester).
"""
from __future__ import annotations

import fnmatch
import itertools
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

# Som «re», men med tidsgrense: et uheldig eget mønster skal ikke kunne henge programmet.
import regex as regex_engine

from xlent_scanner_light.i18n import msg, text_of, tr, variants

FILE_NAME = "innstillinger.json"
SCHEMA_VERSION = 1
# Grense for hver liste, slik at en feil import ikke gjør skanningen treg.
MAX_ENTRIES = 5000
MAX_ENTRY_LEN = 300

MAX_PATTERNS = 100
MAX_REGEX_LEN = 500
SEVERITIES = ("gul", "rød", "svart")
# Detektorgrupper som kan slås av. Navn og ID-numre kan ikke slås av.
OPTIONAL_GROUPS = {
    "confidential": "Konfidensialitetsmarkører",
    "company": "Firmanavn (AS, AB, ApS, Ltd …)",
    "address": "Postadresser (gate, postnummer, postboks)",
    "medical": "Helseopplysninger (diagnose, legemiddel, sykmelding …)",
    "birth_date": "Fødselsdato (med «født», «born», «DOB» foran)",
    "special": "Særlige personopplysninger (etnisitet, religion, politikk, fagforening, legning)",
    "criminal": "Straffbare forhold (dom, siktelse, anmeldelse knyttet til person)",
    "hr": "Lønn og personalsaker (advarsel, oppsigelse, lønn knyttet til person)",
    "education": "Utdanning (studiested og grad knyttet til person, vises uten kryss)",
    "it": "IT-opplysninger (brukernavn, servernavn og filstier)",
    "financial": "Priser, beløp og lønn",
    "url": "Nettadresser og IP-adresser",
}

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


def clean_entries(values, limit: int = MAX_ENTRIES) -> list[str]:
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
class CustomPattern:
    name: str
    regex: str
    severity: str = "gul"
    ignore_case: bool = True

    def __post_init__(self) -> None:
        self.name = " ".join(str(self.name).split())[:60]
        self.severity = str(self.severity).strip().lower()
        if not self.name:
            raise ValueError(msg("Et mønster mangler navn."))
        if not isinstance(self.regex, str) or not self.regex or len(self.regex) > MAX_REGEX_LEN:
            raise ValueError(msg("Mønsteret «{name}» må ha et regulært uttrykk på 1 til {max} tegn.",
                                 name=self.name, max=MAX_REGEX_LEN))
        if self.severity not in SEVERITIES:
            raise ValueError(msg("Mønsteret «{name}»: alvorlighet må være gul, rød eller svart.", name=self.name))
        if not isinstance(self.ignore_case, bool):
            raise ValueError(msg("Mønsteret «{name}»: ignore_case må være true eller false.", name=self.name))
        try:
            self.compiled = regex_engine.compile(self.regex, regex_engine.IGNORECASE if self.ignore_case else 0)
        except regex_engine.error as exc:
            raise ValueError(msg("Mønsteret «{name}» er ugyldig: {error}", name=self.name, error=exc)) from exc
        if self.compiled.fullmatch(""):
            raise ValueError(msg("Mønsteret «{name}» passer på tom tekst og ville gitt treff overalt.", name=self.name))

    def to_dict(self) -> dict:
        return {"name": self.name, "regex": self.regex, "severity": self.severity, "ignore_case": self.ignore_case}


@dataclass
class Settings:
    # Tekst som aldri skal regnes som funn (falske treff), uavhengig av kategori.
    allow: list[str] = field(default_factory=list)
    # Ord og uttrykk som alltid skal regnes som sensitive (hele ord, uten hensyn til store/små).
    deny: list[str] = field(default_factory=list)
    # Filnavn- eller mappemønstre som hoppes over i mappeskanning (f.eks. "*.tmp", "Arkiv").
    ignore: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE))
    # Kundenavn (eller andre navn på virksomheter) som skal regnes som funn. Bare lokalt.
    clients: list[str] = field(default_factory=list)
    # Egne mønstre, f.eks. prosjektkoder eller interne saksnumre.
    patterns: list[CustomPattern] = field(default_factory=list)
    # Valgfrie detektorgrupper som er slått av (se OPTIONAL_GROUPS).
    disabled: list[str] = field(default_factory=list)
    # Standardvalg i programmet.
    redact_possible: bool = True
    # Firmanavn vises som funn, men sladdes bare når dette er slått på.
    redact_companies: bool = False
    # Se etter ny versjon på GitHub når programmet starter (update.py). Det eneste programmet sender ut.
    check_updates: bool = True

    def __post_init__(self) -> None:
        self.allow = clean_entries(self.allow)
        self.deny = clean_entries(self.deny)
        self.ignore = clean_entries(self.ignore)
        self.clients = clean_entries(self.clients)
        self.patterns = [p if isinstance(p, CustomPattern) else CustomPattern(**_pattern_kwargs(p)) for p in self.patterns]
        if len(self.patterns) > MAX_PATTERNS:
            raise ValueError(msg("Høyst {n} egendefinerte mønstre.", n=MAX_PATTERNS))
        names = [p.name.casefold() for p in self.patterns]
        if len(names) != len(set(names)):
            raise ValueError(msg("To mønstre har samme navn."))
        # «ethnicity» var et eget valg før 0.5; nå er det en del av «special».
        self.disabled = [g for g in clean_entries(["special" if g == "ethnicity" else g for g in self.disabled])
                         if g in OPTIONAL_GROUPS]
        self.redact_possible = bool(self.redact_possible)
        self.redact_companies = bool(self.redact_companies)
        self.check_updates = bool(self.check_updates)
        self._allow_keys = {_key(t) for t in self.allow}
        self._deny_re = _deny_regex(self.deny)
        self._client_re = _deny_regex(self.clients)

    def client_regex(self):
        return self._client_re

    def compiled_patterns(self) -> list[CustomPattern]:
        return self.patterns

    def enabled_groups(self) -> set[str]:
        groups = {"confidential", "company", "address", "medical", "birth_date", "special", "criminal", "hr",
                  "education", "it", "financial", "url", "clients", "custom"} - set(self.disabled)
        if "special" in groups:
            groups |= {"ethnicity", "religion", "political_opinion", "trade_union", "sexual_orientation"}
        return groups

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
        return {
            "version": SCHEMA_VERSION,
            "allow": list(self.allow),
            "deny": list(self.deny),
            "ignore": list(self.ignore),
            "clients": list(self.clients),
            "patterns": [p.to_dict() for p in self.patterns],
            "disabled": list(self.disabled),
            "redact_possible": self.redact_possible,
            "redact_companies": self.redact_companies,
            "check_updates": self.check_updates,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Settings:
        """Bygger innstillinger fra JSON. Ukjente nøkler ignoreres; feil gir ValueError
        med en melding som kan vises til brukeren."""
        if not isinstance(data, dict):
            raise ValueError(msg("Innstillingene må være et JSON-objekt."))
        version = data.get("version", SCHEMA_VERSION)
        if not isinstance(version, int) or version > SCHEMA_VERSION:
            raise ValueError(msg("Filen er laget av en nyere versjon av programmet."))
        kwargs = {}
        for name in ("allow", "deny", "ignore", "clients", "patterns", "disabled"):
            if name in data:
                if not isinstance(data[name], list):
                    raise ValueError(msg("«{name}» må være en liste.", name=name))
                kwargs[name] = data[name]
        for flag in ("redact_possible", "redact_companies", "check_updates"):
            if flag in data:
                if not isinstance(data[flag], bool):
                    raise ValueError(msg("«{name}» må være true eller false.", name=flag))
                kwargs[flag] = data[flag]
        return cls(**kwargs)


def _pattern_kwargs(p) -> dict:
    if not isinstance(p, dict):
        raise ValueError(msg("Hvert mønster må være et objekt med name, regex og severity."))
    return {k: p[k] for k in ("name", "regex", "severity", "ignore_case") if k in p} | {
        "name": p.get("name", ""), "regex": p.get("regex", "")}


def parse_patterns_text(text: str) -> list[dict]:
    """Leser mønstre fra tekst, ett per linje: «Navn | regulært uttrykk | alvorlighet».
    Alvorlighet (gul, rød, svart) kan utelates og er da gul. Linjer som starter med # hoppes over.
    Uttrykket kan selv inneholde |, siden bare første og eventuelt siste skilletegn brukes."""
    out = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|")
        if len(parts) < 2:
            raise ValueError(msg("Linje {n}: skriv «Navn | regulært uttrykk | alvorlighet».", n=n))
        name, rest = parts[0].strip(), parts[1:]
        severity = "gul"
        if len(rest) > 1 and (known := _severity(rest[-1])):
            severity = known
            rest.pop()
        regex = "|".join(rest).strip()
        try:
            out.append(CustomPattern(name, regex, severity).to_dict())
        except ValueError as exc:
            raise ValueError(msg("Linje {n}: {error}", n=n, error=text_of(exc))) from exc
    return out


def _severity(word: str) -> str | None:
    """Alvorligheten skrives på språket i grensesnittet, og leses på alle språk. Lagres som gul, rød eller svart."""
    word = word.strip().lower()
    return next((s for s in SEVERITIES if word in variants(s).values()), None)


def format_patterns_text(patterns: list[CustomPattern]) -> str:
    return "\n".join(f"{p.name} | {p.regex} | {tr(msg(p.severity))}" for p in patterns)


def merge(base: Settings, incoming: Settings) -> Settings:
    """Slår sammen importerte innstillinger med eksisterende: lister legges sammen
    (uten duplikater), mønstre med samme navn erstattes av de importerte. En importert fil kan
    ikke slå av detektorer eller sladding som er på hos brukeren; det krever «Erstatt alt»."""
    by_name = {p.name.casefold(): p for p in base.patterns}
    by_name.update({p.name.casefold(): p for p in incoming.patterns})
    return Settings(
        allow=base.allow + incoming.allow,
        deny=base.deny + incoming.deny,
        ignore=base.ignore + incoming.ignore,
        clients=base.clients + incoming.clients,
        patterns=list(by_name.values()),
        disabled=[g for g in base.disabled if g in incoming.disabled],
        redact_possible=base.redact_possible or incoming.redact_possible,
        redact_companies=base.redact_companies or incoming.redact_companies,
        check_updates=base.check_updates,  # et personlig valg, følger ikke med en delt fil
    )


def _key(text: str) -> str:
    return " ".join(text.split()).casefold()


def _deny_regex(words: list[str]):
    if not words:
        return None
    return re.compile(r"(?<!\w)" + _alternatives(sorted({w.lower() for w in words})) + r"(?!\w)", re.IGNORECASE)


def _alternatives(words: list[str]) -> str:
    """Uttrykk for en sortert liste der ord med lik start deler den («(?:fjord(?:lys|vik))»). En vanlig
    liste med | prøver hvert ord i hver posisjon og blir treg med tusenvis av kunder.
    Lengste ord vinner, fordi fortsettelsen prøves før slutten."""
    if len(words) == 1:
        return re.escape(words[0]).replace(r"\ ", r"\s+")
    parts, optional = [], words[0] == ""
    for _first, group in itertools.groupby(words[1:] if optional else words, key=lambda w: w[0]):
        same = list(group)
        prefix = os.path.commonprefix(same)
        rest = [w[len(prefix):] for w in same]
        parts.append(re.escape(prefix).replace(r"\ ", r"\s+") + (_alternatives(rest) if len(rest) > 1 else ""))
    return "(?:" + "|".join(parts) + ")" + ("?" if optional else "")


def _without_bad_patterns(data) -> Settings | None:
    """Innstillingene uten mønstre som ikke lar seg bruke, eller None hvis feilen er en annen."""
    if not isinstance(data, dict) or not isinstance(data.get("patterns"), list):
        return None
    good = []
    for p in data["patterns"]:
        try:
            CustomPattern(**_pattern_kwargs(p))
            good.append(p)
        except (ValueError, TypeError):
            continue
    try:
        return Settings.from_dict({**data, "patterns": good})
    except (ValueError, TypeError):
        return None


# Melding til brukeren når innstillingsfilen var skadet. Vises til neste lagring, slik at
# svarteliste og kundeliste ikke forsvinner i stillhet.
_problem = ""


def settings_problem() -> str:
    return _problem


def load_settings(path: Path | None = None) -> Settings:
    """Leser innstillingene. Mangler filen, brukes standardverdier.
    Er filen ødelagt, flyttes den til .bak og standardverdier brukes."""
    global _problem
    p = path or settings_path()
    if not p.exists():
        return Settings()
    data = None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return Settings.from_dict(data)
    except (ValueError, TypeError, UnicodeDecodeError):
        kept = _without_bad_patterns(data)
        if kept is not None:  # ett ugyldig mønster skal ikke koste brukeren listene
            try:
                shutil.copyfile(p, p.with_suffix(".json.bak"))
                save_settings(kept, p)
            except OSError:
                pass
            _problem = msg("Ett eller flere egne mønstre kunne ikke brukes og er tatt ut. Listene dine er beholdt. "
                           "Den gamle filen er lagret som {path}.", path=p.with_suffix(".json.bak"))
            return kept
        try:
            p.replace(p.with_suffix(".json.bak"))
        except OSError:
            pass
        _problem = msg("Innstillingsfilen var skadet, så hviteliste, svarteliste, kundeliste og egne mønstre er tomme. "
                       "Importer en eksport hvis du har en. Den skadede filen er lagret som {path}.",
                       path=p.with_suffix(".json.bak"))
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    global _problem
    _problem = ""
    p = path or settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(settings.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)  # atomisk: en avbrutt lagring ødelegger ikke filen
    return p
