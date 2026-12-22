"""Fødselsdato og etnisk opprinnelse.

Begge regler er strenge, fordi få falske treff er viktigere enn å fange alt:
- Fødselsdato: en dato teller bare med ledetekst rett foran («født», «f.», «född», «born on»,
  «DOB», «Fødselsdato:») eller i en tabellkolonne med slik overskrift. Datoer alene gir aldri funn.
- Etnisitet (særlig kategori, GDPR art. 9): merket felt («Ethnic origin: …»), eller et uttrykk
  for opprinnelse («av somalisk opprinnelse», «of Nigerian descent», «ethnic Norwegian»)
  i en setning som også nevner en person (navn, pronomen eller første person).
  Nasjonaliteter og språk i vanlig forretningstekst («norsk selskap», «French translations»)
  gir ikke funn.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from xlent_scanner_light.extract import Document
from xlent_scanner_light.i18n import msg

# ------------------------------------------------------------------ datoer
_MONTHS = (
    r"jan(?:uar|uary|uari)?|feb(?:ruar|ruary|ruari)?|mar(?:s|ch|ts)?|apr(?:il)?|mai|maj|may|jun(?:i|e)?|"
    r"jul(?:i|y)?|aug(?:ust|usti)?|sep(?:t|tember)?|okt(?:ober)?|oct(?:ober)?|nov(?:ember)?|des(?:ember)?|dec(?:ember)?"
)
_DATE = (
    r"(?:\d{1,2}[./-]\d{1,2}[./-](?:19|20)\d{2}"  # 12.07.1979, 02/11/1988
    r"|(?:19|20)\d{2}-\d{2}-\d{2}"  # 1992-04-18
    rf"|\d{{1,2}}\.?\s(?:{_MONTHS})\.?\s(?:19|20)\d{{2}}"  # 5. august 1981, 21 May 1972
    rf"|(?:{_MONTHS})\.?\s\d{{1,2}},?\s(?:19|20)\d{{2}})"  # May 21, 1972
)
_BIRTH_CUE = (
    r"(?:født|fødd|føddes|född|föddes|born|f\.|fødselsdato|födelsedatum|fødselsdag|"
    r"date\s+of\s+birth|birth\s?date|d\.?o\.?b\.?)"
)
_BIRTH_RE = re.compile(
    rf"(?i)(?<![\w.]){_BIRTH_CUE}(?:\s+(?:den|on|the|d\.))?\s*:?\s*(?P<v>{_DATE})(?![\d])"
)
_BIRTH_HEADER_RE = re.compile(rf"(?i)^\s*(?:{_BIRTH_CUE}|f\.\s?dato|født\s?dato)\s*:?\s*$")
_DATE_ONLY_RE = re.compile(rf"(?i)^\s*(?P<v>{_DATE})\s*$")

# ------------------------------------------------------------------ etnisitet
_ETH_LABEL_RE = re.compile(
    r"(?i)(?:^|(?<=[\n;|]))\s*(?:etnisitet|etnisk\s+(?:opprinnelse|bakgrunn|tilhørighet)|etnicitet|"
    r"etnisk\s+(?:bakgrund|härkomst|tillhörighet)|etnisk\s+(?:oprindelse|baggrund)|ethnicity|"
    r"ethnic\s+(?:origin|background|group))\s*:\s*(?P<v>[^\n;.]{2,60}?)\s*(?=$|[\n;.])"
)
_ORIGIN_NOUNS = (
    r"opprinnelse|bakgrunn|herkomst|avstamning|minoritetsbakgrunn|bakgrund|härkomst|ursprung|"
    r"oprindelse|baggrund|afstamning|origin|descent|heritage|ancestry"
)
# Engelske folke- og nasjonalitetsord har typiske endelser (Nigerian, Kurdish, Somali, Chinese).
# «Python background» og «SAP background» passer ikke.
_EN_DEMONYM = r"[A-Z][a-z]+(?:an|ian|ish|ese|i|ic|ch)"
# «av somalisk opprinnelse», «med romsk bakgrunn», «of Nigerian descent», «af tyrkisk herkomst».
_ORIGIN_RE = re.compile(
    rf"(?i:\b(?:av|af|med|of|with|har|has|have)\s+(?:en\s+|et\s+|an?\s+)?)"
    rf"(?P<v>(?-i:{_EN_DEMONYM}|[a-zæøåäöü]+(?:sk|isk|ska|ske))\s+(?i:{_ORIGIN_NOUNS}))(?![\w])"
)
# «ethnic Norwegian», «etnisk norsk», «etniskt svensk».
_ETHNIC_ADJ_RE = re.compile(
    rf"(?P<v>(?i:\b(?:ethnic|etnisk|etniskt))\s+(?:{_EN_DEMONYM}|[a-zæøåäöü]+(?:sk|ske|ska)))(?![\w])"
)
# Vanlige adjektiver på -sk som beskriver fag eller erfaring, ikke opprinnelse
# («med teknisk bakgrunn», «akademisk bakgrund»).
_NOT_ORIGIN_ADJ = {
    "teknisk", "tekniske", "tekniska", "økonomisk", "ekonomisk", "økonomiske", "ekonomiska", "praktisk",
    "praktiske", "praktiska", "akademisk", "akademiske", "akademiska", "juridisk", "juridiske", "juridiska",
    "matematisk", "medisinsk", "medicinsk", "klinisk", "politisk", "historisk", "statistisk", "analytisk",
    "elektronisk", "logisk", "musikalsk", "musikalisk", "kunstnerisk", "konstnärlig", "pedagogisk",
    "psykologisk", "filosofisk", "strategisk", "teknologisk", "teoretisk", "fysisk", "kjemisk", "kemisk",
    "biologisk", "geologisk", "geofysisk", "naturvitenskapelig", "språklig", "kritisk", "typisk",
    "spesifikk", "periodisk", "systematisk", "automatisk", "dynamisk", "klassisk", "grafisk", "kreativ",
    "kommersiell", "maritim", "militær", "nordisk", "europeisk", "internasjonal", "lokal",
}
_NOT_ETHNIC = {"bakgrunn", "background", "diversity", "minority", "minorities", "group", "groups",
               "mangfold", "mångfald", "mangfoldighed", "statistikk", "statistics", "origin", "opprinnelse"}
# Personord i samme setning.
_PERSON_IN_SENTENCE = re.compile(
    r"(?i)(?<![\w])(?:han|hun|hen|hon|he|she|jeg|jag|meg|mig|my|min|mitt|(?-i:I)|"
    r"(?-i:[A-ZÆØÅ][a-zæøå]+ [A-ZÆØÅ][a-zæøå]+))(?![\w'’])"
)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


@dataclass
class PersonalHit:
    category: str
    text: str
    level: str
    reason: str
    block_index: int
    start: int
    end: int


def detect_personal(doc: Document, person_blocks: set[int], groups: set[str]) -> list[PersonalHit]:
    out: list[PersonalHit] = []
    for i, b in enumerate(doc.blocks):
        text = b.text
        if "birth_date" in groups:
            for m in _BIRTH_RE.finditer(text):
                out.append(PersonalHit("birth_date", m.group("v"), "sure", msg("dato etter «født/born/DOB»"),
                                       i, m.start("v"), m.end("v")))
            if b.column_header and _BIRTH_HEADER_RE.match(b.column_header) and (m := _DATE_ONLY_RE.match(text)):
                out.append(PersonalHit("birth_date", m.group("v"), "sure",
                                       msg("kolonne «{header}»", header=b.column_header.strip()), i, m.start("v"), m.end("v")))
        if "ethnicity" not in groups:
            continue
        for m in _ETH_LABEL_RE.finditer(text):
            out.append(PersonalHit("ethnicity", m.group("v"), "sure", msg("merket felt for etnisitet"),
                                   i, m.start("v"), m.end("v")))
        for sm in _SENTENCE.finditer(text):
            sentence = sm.group(0)
            if not (i in person_blocks or _PERSON_IN_SENTENCE.search(sentence)):
                continue
            for rx in (_ORIGIN_RE, _ETHNIC_ADJ_RE):
                for m in rx.finditer(sentence):
                    word = m.group("v").split()[-1 if rx is _ETHNIC_ADJ_RE else 0].casefold()
                    if word in _NOT_ETHNIC or word in _NOT_ORIGIN_ADJ:
                        continue
                    s, e = sm.start() + m.start("v"), sm.start() + m.end("v")
                    if any(h.block_index == i and s < h.end and h.start < e for h in out):
                        continue
                    out.append(PersonalHit("ethnicity", m.group("v"), "possible",
                                           msg("opprinnelse knyttet til person"), i, s, e))
    return out
