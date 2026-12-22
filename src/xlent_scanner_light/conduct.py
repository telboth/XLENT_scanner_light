"""Opplysninger om en persons historie: utdanning, straffbare forhold, personalsaker og lønn.

Alle regler krever en person i samme setning (navn, pronomen eller første person) og et uttrykk
som knytter personen til opplysningen. Få falske treff er viktigere enn å fange alt:
- Utdanning: studiested eller grad etter «studerte ved», «har en mastergrad fra», «PhD from».
  Et universitet som partner, kilde, arrangør eller sted («i samarbeid med NTNU», «Department
  of Economics, University of Leeds») gir ikke funn. Vises, men er ikke avkrysset fra start.
- Straffbare forhold (GDPR art. 10): «dømt for», «siktet for», «convicted of», «arrested for»,
  «fikk en betinget dom». Ordene «dom», «anmeldelse», «conviction» og «sentence» alene teller ikke.
- Personalsaker: «fikk en skriftlig advarsel», «ble oppsagt», «was dismissed», «disciplinary
  hearing». «Advarsel:» på et skilt og «oppsigelse av avtalen» teller ikke.
- Lønn: beløp etter «tjener», «tjänar», «earns». Lønnsstatistikk og «lønn etter avtale» teller ikke.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from xlent_scanner_light.extract import Document
from xlent_scanner_light.i18n import msg

CONDUCT_CATEGORIES = ("education", "criminal", "personnel", "salary")


@dataclass
class ConductHit:
    category: str
    text: str
    level: str
    reason: str
    block_index: int
    start: int
    end: int


# ------------------------------------------------------------------ person i setningen
# «I» bare med stor bokstav (norsk «i» er en preposisjon).
_PERSON_WORD_RE = re.compile(
    r"(?i)(?<![\w])(?:han|hun|hen|hon|he|she|jeg|jag|(?-i:I)|honom|henne|him|his|her|hans|hennes|"
    r"meg|mig|me|my|min|mitt|mine|mina|mit)(?![\w'’])"
)
# Punktum inne i et ord («cand.merc.», «Ph.D.») avslutter ikke setningen.
_SENTENCE = re.compile(r"(?:[^.!?\n]|\.(?=[\w,]))+[.!?]?")

# ------------------------------------------------------------------ utdanning
_INST = (
    r"(?:(?:the\s+)?(?:University|College|Institute|School)\s+(?:of|in|at)\s+[A-Z][\w'-]+(?:\s+[A-Z][\w'-]+){0,2}"
    r"|(?:[Uu]niversitetet|[Hh]øgskolen|[Hh]øyskolen|[Hh]ögskolan|[Hh]andelshøyskolen|[Hh]andelshögskolan|"
    r"[Uu]niversitet)\s+(?:i|på|in|ved)\s+[A-ZÆØÅ][\wæøå]+"
    r"|[A-ZÆØÅÄÖ][\wæøåäö]+s\s+(?:[Uu]niversitet|[Hh]ögskola|tekniska\s+högskola)"
    r"|[A-ZÆØÅÄÖ][\wæøåäö-]+(?:\s+[A-Z][\w-]+)?\s+(?:[Uu]niversitet|University|College|Business\s+School)"
    r"(?!\s+Press)(?:\s+London)?"
    r"|Handelshøyskolen\s+BI|Copenhagen\s+Business\s+School|Stockholm\s+School\s+of\s+Economics|"
    r"Karolinska\s+[Ii]nstitutet|Chalmers|NTNU|UiO|UiB|UiT|UiS|UiA|NHH|NMBU|OsloMet|BI|KTH|DTU|CBS|ITU|"
    r"LSE|MIT|ETH|Oxford|Cambridge|Harvard|Stanford|Yale|Princeton)"
)
_DEGREE = (
    r"(?:Ph\.\s?D\.?|PhD|ph\.d\.(?:-grad(?:en)?)?|doktorgrad(?:en)?|doktorsexamen|doctorate|"
    r"master(?:grad(?:en)?|examen|s?['’]s\s+degree|s?['’]s)?|mastergraden|masterexamen|"
    r"bachelor(?:grad(?:en)?|examen|['’]s\s+degree|['’]s)?|kandidatgrad(?:en)?|kandidatexamen|"
    r"M\.?Sc\.?|B\.?Sc\.?|MBA|siviløkonom|sivilingeniør|civilingenjörsexamen|civilingenjör|civilekonom(?:examen)?|"
    r"cand\.\s?[a-z]+\.?|jur\.\s?kand\.?|juristexamen)"
)
_STUDY = (
    r"(?:studerte|studert|studerer|studerade|studerar|studerat|studerede|læste|studied|studying|"
    r"graduated|uteksaminert|utexaminerades|utexaminerad|tog\s+examen|dimitterede|utdannet|utdannad|"
    r"utbildad|uddannet|uddannede\s+sig|educated|trained)"
)
_EDU_INST_RE = re.compile(
    rf"(?<![\w])(?:(?i:{_STUDY})|{_DEGREE})(?![\w])[^.;!?\n]{{0,60}}?(?<![\w])"
    rf"(?i:ved|på|fra|frå|vid|från|at|from|af)\s+(?P<v>{_INST})(?![\w])"
)
_EDU_DEGREE_RE = re.compile(
    rf"(?<![\w])(?i:has|have|had|holds|held|earned|obtained|completed|received|took|got|har|hadde|tok|fullførte|"
    rf"avla|avlade|fikk|fick|tog|fik|graduated(?:\s+in\s+\d{{4}})?\s+with|graduated\s+with|utdannet(?:\s+som)?|"
    rf"utbildad(?:\s+till)?|uddannet(?:\s+som)?|is\s+a\s+trained)\s+"
    rf"(?i:a\s+|an\s+|en\s+|ei\s+|et\s+|sin\s+|his\s+|her\s+|my\s+|min\s+|mitt\s+|hans\s+|hennes\s+|sit\s+)?"
    rf"(?P<v>{_DEGREE})(?![\w])"
)

# ------------------------------------------------------------------ straffbare forhold
_CRIME_VERB = (
    r"dømt|dømte|domfelt|siktet|tiltalt|anmeldt|politianmeldt|arrestert|pågrepet|straffedømt|"
    r"dömd|dömdes|dömts|åtalad|åtalades|misstänkt|anhållen|gripen|häktad|anmäld|"
    r"dømt|sigtet|tiltalt|anholdt|anklaget|"
    r"convicted|arrested|indicted|sentenced|jailed|imprisoned|prosecuted"
)
_CRIME_RE = [
    # «dømt for underslag», «siktet for innbrudd», «convicted of fraud», «dömts till villkorlig dom för stöld».
    re.compile(
        rf"(?<![\w])(?P<v>(?i:{_CRIME_VERB})\s+(?i:for|til|till|för|of|to)\s+(?:[\wæøåäö'-]+\s+){{0,4}}?"
        rf"[\wæøåäö'-]+)(?=\s*[.,;:!?)]|\s*$|\s+(?i:og|och|and|i|in|men|but|etter|after|enligt|ifølge|som|da|når|"
        rf"while|in\s+\d{{4}}|i\s+\d{{4}}|\d{{4}})\b)"
    ),
    # «ble arrestert», «was arrested», «blev anholdt».
    re.compile(
        r"(?<![\w])(?i:ble|blei|blev|blevet|er|har\s+blitt|was|were|has\s+been|have\s+been|har\s+blivit|är)\s+"
        r"(?:\w+\s+)?(?P<v>(?i:arrestert|pågrepet|siktet|tiltalt|anmeldt|politianmeldt|dømt|domfelt|"
        r"gripen|anhållen|häktad|åtalad|dömd|sigtet|anholdt|arrested|indicted|convicted|charged|jailed|imprisoned))"
        r"(?![\w])"
    ),
    # «fikk en betinget dom», «received a suspended sentence», «har sonet straffen».
    re.compile(
        r"(?<![\w])(?i:fikk|fick|fik|got|received|was\s+given|har\s+fått|har\s+fått)\s+(?i:en\s+|ett\s+|a\s+)?"
        r"(?P<v>(?i:betinget|ubetinget|villkorlig|suspended|prison|custodial|fengsels|fængsels)\s*"
        r"(?i:dom|fengselsstraff|straff|sentence|straf|fängelse))(?![\w])"
    ),
    re.compile(
        r"(?<![\w])(?P<v>(?i:har\s+sonet|sonet|sonade|har\s+avtjänat|afsonet|served)\s+"
        r"(?i:straffen|dommen|en\s+dom|domen|sin\s+dom|his\s+sentence|her\s+sentence|a\s+sentence|\d+\s+\w+))"
    ),
    re.compile(
        r"(?<![\w])(?P<v>(?i:criminal\s+record|prior\s+convictions?|previous\s+convictions?|tidligere\s+straffedømt|"
        r"tidigare\s+dömd|tidligere\s+straffet|merknad\s+på\s+politiattesten|anmerkning\s+på\s+politiattesten))(?![\w])"
    ),
]

# ------------------------------------------------------------------ personalsaker
_PERSONNEL_RE = [
    # «fikk en skriftlig advarsel», «received a final written warning», «fick en skriftlig varning».
    re.compile(
        r"(?<![\w])(?i:fikk|fick|fik|got|received|was\s+given|has\s+been\s+given|har\s+fått|har\s+fået|"
        r"ga\s+\w+|gav\s+\w+|gave\s+\w+|issued\s+\w+)\s+(?i:en\s+|ei\s+|a\s+|an\s+)?"
        r"(?P<v>(?:(?i:skriftlig|muntlig|siste|formell|final|written|verbal|formal|first|second|sista|sidste)\s+){0,2}"
        r"(?i:advarsel|advarsler|varning|warning))(?![\w])"
    ),
    # «ble oppsagt», «was dismissed», «blev uppsagd», «fikk sparken», «was later fired».
    re.compile(
        r"(?<![\w])(?i:ble|blei|blev|blevet|er|har\s+blitt|var|was|were|has\s+been|got|fikk|fick|fik|är|har\s+blivit)\s+"
        r"(?:(?i:later|senere|senare|siden|derefter|deretter|then|now|nå|nu|straks|immediately)\s+)?"
        r"(?P<v>(?i:oppsagt|sagt\s+opp|avskjediget|suspendert|permittert|uppsagd|avskedad|avstängd|opsagt|afskediget|"
        r"fyret|bortvist|dismissed|fired|sacked|suspended|made\s+redundant|let\s+go|laid\s+off|sparken))(?![\w])"
    ),
    re.compile(
        r"(?<![\w])(?P<v>(?i:disciplinary\s+(?:hearing|action|meeting|case|proceedings)|performance\s+improvement\s+plan|"
        r"personalsak|disiplinærsak|tjenstlig\s+tilrettevisning|sluttavtale|sluttpakke|avgångsvederlag|"
        r"fratrædelsesgodtgørelse|fratrædelsesaftale))(?![\w])"
    ),
]

# ------------------------------------------------------------------ lønn
_EARN_RE = re.compile(
    r"(?<![\w])(?i:tjener|tjente|tjänar|tjänade|earns|earned|earning|"
    r"har\s+en\s+(?:års|måneds|månads)?(?:lønn|lön|løn)\s+på|has\s+a\s+salary\s+of|is\s+paid)\s+"
    r"(?i:about\s+|around\s+|ca\.?\s+|omkring\s+|rundt\s+|cirka\s+|over\s+)?"
    r"(?:(?i:kr\.?|NOK|SEK|DKK|USD|EUR|GBP)\s?|[£$€]\s?)?"
    r"(?P<v>\d{1,3}(?:[ \u00a0.,]\d{3})+|\d{4,7})(?![\d])"
)

_RULES = [
    ("education", [_EDU_INST_RE, _EDU_DEGREE_RE], msg("utdanning knyttet til person")),
    ("criminal", _CRIME_RE, msg("straffbart forhold knyttet til person")),
    ("personnel", _PERSONNEL_RE, msg("personalsak knyttet til person")),
    ("salary", [_EARN_RE], msg("lønn knyttet til person")),
]
_GROUP = {"education": "education", "criminal": "criminal", "personnel": "hr", "salary": "hr"}

# ------------------------------------------------------------------ merkede felt
_EDU_LABEL_RE = re.compile(
    r"(?i)^\s*(?:utdanning|utdannelse|utbildning|uddannelse|education|academic\s+background)\s*:\s*"
    r"(?P<v>[^\n]{2,80}?)\s*$"
)


def detect_conduct(doc: Document, name_spans: dict[int, list[tuple[int, int]]],
                   groups: set[str]) -> list[ConductHit]:
    """Finner utdanning, straffbare forhold, personalsaker og lønn knyttet til person.
    ``groups`` avgjør hvilke som er slått på («education», «criminal», «hr»)."""
    out: list[ConductHit] = []
    rules = [(cat, rxs, reason) for cat, rxs, reason in _RULES if _GROUP[cat] in groups]
    if not rules:
        return out

    def add(cat, text, level, reason, i, s, e):
        if any(h.block_index == i and s < h.end and h.start < e for h in out):
            return
        out.append(ConductHit(cat, text, level, reason, i, s, e))

    for i, b in enumerate(doc.blocks):
        text = b.text
        if "education" in groups and (m := _EDU_LABEL_RE.match(text)):
            add("education", m.group("v"), "possible", msg("merket felt"), i, m.start("v"), m.end("v"))
        names = name_spans.get(i, [])
        for sm in _SENTENCE.finditer(text):
            s0, s1 = sm.start(), sm.end()
            sentence = sm.group(0)
            if not (_PERSON_WORD_RE.search(sentence) or any(s0 <= a and e <= s1 for a, e in names)):
                continue
            for cat, rxs, reason in rules:
                for rx in rxs:
                    for m in rx.finditer(sentence):
                        s, e = s0 + m.start("v"), s0 + m.end("v")
                        value = text[s:e].rstrip(" ,")
                        e = s + len(value)
                        if any(a < e and s < b_ for a, b_ in names):
                            continue  # treffet er selve navnet
                        # Utdanning er sjelden sensitivt alene og vises bare; resten er tydelige uttrykk.
                        add(cat, value, "possible" if cat == "education" else "sure", reason, i, s, e)
    return out
