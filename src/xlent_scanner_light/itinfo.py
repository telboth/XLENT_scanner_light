"""IT-opplysninger i logger, feilmeldinger og skjermbilder som limes inn: brukernavn,
interne servernavn og filstier. IP-adresser ligger i business.py.

- Brukernavn: etter en ledetekst («brukernavn:», «user=», «login:»), som DOMENE\\bruker, eller
  som mappen etter C:\\Users\\ eller /home/. Avkrysset fra start. Plassholdere («<brukernavn>»,
  «%USERNAME%») og fellesbrukere («admin», «Public») teller ikke.
- Servernavn: navn med interne endelser (.local, .corp, .internal …), servernavnet i en
  UNC-sti (\\\\filserver\\...) og verdien etter «server:» eller «host:». Bare vist.
- Filstier: C:\\..., \\\\server\\delt\\... og /mappe/fil. Bare vist. Står det et brukernavn i stien,
  vises brukernavnet i stedet.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from xlent_scanner_light.extract import Document
from xlent_scanner_light.i18n import msg

IT_CATEGORIES = ("username", "server_name", "file_path")


@dataclass
class ItHit:
    category: str
    text: str
    level: str
    reason: str
    block_index: int
    start: int
    end: int


_GENERIC_USERS = {
    "admin", "administrator", "root", "guest", "gjest", "user", "users", "username", "bruker", "brukernavn",
    "test", "demo", "none", "n/a", "ingen", "default", "defaultuser", "system", "sa", "postgres", "public",
    "all users", "shared", "delt", "anonymous", "nobody", "ok", "true", "false", "null", "localhost",
}
_USER_VALUE = r"(?P<v>[A-Za-z0-9][A-Za-z0-9._-]{1,39}(?:@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)?)"
_USER_LABEL_RE = re.compile(
    r"(?i)(?<![\w-])(?P<label>brukernavn|brukarnamn|bruker-?id|bruker|användarnamn|användare|anv|brugernavn|bruger|"
    r"username|user\s?name|user\s?id|userid|user|login|logon|uid)\s*(?P<sep>:=|:|=)\s*[\"']?" + _USER_VALUE + r"(?![\w@-])"
)
# DOMENE\bruker, med domenet i store bokstaver: CORP\kari.h, XLENT\svc_backup.
_DOMAIN_USER_RE = re.compile(r"(?<![\\\w])(?:[A-Z][A-Z0-9-]{1,14})\\" + _USER_VALUE + r"(?![\w\\])")
_PATH_USER_RE = re.compile(
    r"(?i)(?:\b[A-Z]:\\(?:Users|Documents and Settings|Brukere)\\|(?<![\w.])/home/|(?<![\w.])/Users/)"
    r"(?P<v>[^\\/\s:*?\"<>|%$]{2,40})(?=[\\/]|\s|$)"
)
_INTERNAL_SUFFIX = r"(?:local|corp|internal|intern|intra|intranet|lan|localdomain|home\.arpa|ad)"
_HOST_RE = re.compile(
    rf"(?<![\w.@/-])(?P<v>[A-Za-z0-9][A-Za-z0-9-]{{0,62}}(?:\.[A-Za-z0-9-]{{1,63}})*\.{_INTERNAL_SUFFIX})(?![\w-]|\.[\w-])"
)
_UNC_HOST_RE = re.compile(r"(?<!\\)\\\\(?P<v>[A-Za-z0-9][A-Za-z0-9.-]{1,62})\\")
_HOST_LABEL_RE = re.compile(
    r"(?i)(?<![\w-])(?:server|servernavn|servernamn|host|hostname|host\s?name|vert|vertsnavn|värd|värdnamn|"
    r"computer\s?name|maskinnavn|maskinnamn|maskinenavn)\s*(?::|=)\s*(?P<v>[A-Za-z0-9][A-Za-z0-9.-]{1,62})(?![\w.-])"
)
_WIN_PATH_RE = re.compile(r"(?<![\w])[A-Za-z]:\\(?:[^\\/:*?\"<>|\r\n]{1,80}\\)*[^\\/:*?\"<>|\s]*")
_UNC_PATH_RE = re.compile(r"(?<!\\)\\\\[A-Za-z0-9][\w.-]*(?:\\[^\\/:*?\"<>|\s]+)+")
_UNIX_PATH_RE = re.compile(r"(?<![\w.:/~-])/(?:[\w.-]+/)+[\w.-]+")
_PLACEHOLDER = re.compile(r"^(?:<.*>|\{.*\}|%.*%|\$.*|\[.*\])$")


_SHORT_LABELS = {"user", "bruker", "användare", "anv", "bruger", "login", "logon"}


def _user_ok(value: str) -> bool:
    v = value.casefold().strip(".")
    return len(v) >= 2 and v not in _GENERIC_USERS and not _PLACEHOLDER.match(value) and not v.isdigit()


def detect_it(doc: Document) -> list[ItHit]:
    out: list[ItHit] = []

    def add(cat, text, level, reason, i, s, e):
        if any(h.block_index == i and s < h.end and h.start < e for h in out):
            return
        out.append(ItHit(cat, text, level, reason, i, s, e))

    for i, b in enumerate(doc.blocks):
        text = b.text
        for m in _PATH_USER_RE.finditer(text):
            if _user_ok(m.group("v")):
                add("username", m.group("v"), "sure", msg("brukermappe i filsti"), i, m.start("v"), m.end("v"))
        for m in _USER_LABEL_RE.finditer(text):
            # «User: Can you help …» i en chat er en rolle, ikke et brukernavn. Etter korte ledetekster
            # med kolon kreves et navn som ser teknisk ut (små bokstaver, punktum, tall), og som står alene.
            if m.group("label").casefold() in _SHORT_LABELS and m.group("sep") == ":":
                v = m.group("v")
                if not (re.fullmatch(r"[a-z0-9._-]+", v) and re.search(r"[._\d]", v)) or \
                        re.match(r"\s+[a-zæøåäö]", text[m.end():]):
                    continue
            if _user_ok(m.group("v")):
                add("username", m.group("v"), "sure", msg("verdi etter «brukernavn/user»"), i, m.start("v"), m.end("v"))
        for m in _DOMAIN_USER_RE.finditer(text):
            if _user_ok(m.group("v")):
                add("username", m.group("v"), "sure", msg("domene\\bruker"), i, m.start("v"), m.end("v"))
        for rx, reason in ((_HOST_RE, msg("intern vertsendelse")), (_UNC_HOST_RE, msg("server i nettverkssti")),
                           (_HOST_LABEL_RE, msg("verdi etter «server/host»"))):
            for m in rx.finditer(text):
                v = m.group("v")
                if v.casefold() in _GENERIC_USERS or v.replace(".", "").isdigit():
                    continue
                add("server_name", v, "possible", reason, i, m.start("v"), m.end("v"))
        for rx in (_UNC_PATH_RE, _WIN_PATH_RE, _UNIX_PATH_RE):
            for m in rx.finditer(text):
                s, e = m.start(), m.end()
                value = text[s:e].rstrip(".,;:)")
                e = s + len(value)
                # Brukernavn og servernavn i stien vises for seg; resten av stien vises bare når
                # den ikke overlapper dem.
                if len(value) < 4 or any(h.block_index == i and s < h.end and h.start < e for h in out):
                    continue
                add("file_path", value, "possible", msg("filsti"), i, s, e)
    return out
