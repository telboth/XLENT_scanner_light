"""Særlige personopplysninger (GDPR art. 9): religion og livssyn, politisk oppfatning,
fagforeningsmedlemskap og seksuell orientering. Etnisitet ligger i personal.py.

Reglene er strenge, fordi få falske treff er viktigere enn å fange alt:
- Et merket felt («Religion: Hindu», «Fackförbund: Unionen») gir sikkert funn.
- Ellers kreves en person i samme setning (navn, pronomen eller første person) OG et uttrykk
  som knytter personen til opplysningen: «er muslim», «konverterte til islam», «stemte på
  Senterpartiet», «medlem av Fagforbundet», «er lesbisk», «came out as gay». Det gir mulig funn.
- Religion, partier og fagforeninger som tema («kirken i sentrum», «Arbeiderpartiet vil …»,
  «fagforeningen krever …», «Oslo Pride») gir aldri funn. «Kristen» og «Christian» som fornavn,
  og verbet «tro/tror», teller aldri alene.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from xlent_scanner_light.extract import Document
from xlent_scanner_light.i18n import msg

SPECIAL_CATEGORIES = ("religion", "political_opinion", "trade_union", "sexual_orientation")

# ------------------------------------------------------------------ felles
# Personord i setningen. «I» bare med stor bokstav (norsk «i» er en preposisjon).
_PRONOUN_RE = re.compile(
    r"(?i)(?<![\w])(?:han|hun|hen|hon|he|she|jeg|jag|(?-i:I)|honom|henne|him)(?![\w'’])"
)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")
# Etter en tilstand («er muslim», «is gay») må setningen slutte eller fortsette med en
# bindeord, ellers er ordet trolig et adjektiv foran et substantiv («er en kristen skole»).
_STATE_END = r"(?=\s*(?:[.,;:!?)]|$)|\s+(?:og|and|och|men|but|siden|since|sedan|selv|himself|herself|too)\b)"
# Valgfrie småord mellom verb og tilstand: «er også», «is a practising», «är troende».
_ADV = r"(?:(?:også|också|altså|nå|now|still|fortsatt|fortfarande|stadig|also|faktisk|actually)\s+)?"
_BE = r"(?:er|var|ble|blev|blei|is|was|became|är|blitt|been)"


@dataclass
class SpecialHit:
    category: str
    text: str
    level: str
    reason: str
    block_index: int
    start: int
    end: int


# ------------------------------------------------------------------ merkede felt
_LABELS = {
    "religion": r"religion|religiøs\s+tilhørighet|trossamfunn|trosretning|livssyn|trossamfund|"
                r"religiös\s+tillhörighet|trosuppfattning|religious\s+(?:affiliation|belief)",
    "political_opinion": r"partitilhørighet|partimedlemskap|politisk\s+(?:parti|oppfatning|tilhørighet|ståsted)|"
                         r"partitillhörighet|politisk\s+(?:tillhörighet|uppfattning)|partitilhørsforhold|"
                         r"political\s+(?:party|affiliation|views|opinion)",
    "trade_union": r"fagforening|fagforbund|fagorganisert|fackförbund|fackförening|facklig\s+tillhörighet|"
                   r"fagforeningsmedlemskap|trade\s+union|union\s+membership",
    "sexual_orientation": r"seksuell\s+orientering|legning|seksuel\s+orientering|sexuell\s+(?:läggning|orientering)|"
                          r"sexual\s+orientation",
}
_LABEL_RE = {
    cat: re.compile(rf"(?i)(?:^|(?<=[\n;|]))\s*(?:{rx})\s*:\s*(?P<v>[^\n;.]{{2,60}}?)\s*(?=$|[\n;.])")
    for cat, rx in _LABELS.items()
}
_LABEL_HEADER_RE = {cat: re.compile(rf"(?i)^\s*(?:{rx})\s*:?\s*$") for cat, rx in _LABELS.items()}
_CELL_RE = re.compile(r"^\s*(?P<v>[^\n]{2,60}?)\s*$")
_EMPTY = {"-", "–", "nei", "nej", "no", "none", "ingen", "n/a", "ikke oppgitt", "uoppgitt", "ja", "yes"}

# ------------------------------------------------------------------ religion
_RELIGION_STATE = (
    r"muslim|kristen|katolikk|katolik|jøde|jude|hindu|buddhist|sikh|ateist|agnostiker|"
    r"mormon|lutheraner|protestant|pinsevenn|ortodoks|troende|religiøs|religiös|"
    r"muslimsk|jødisk|judisk|katolsk|"
    r"(?-i:Muslim|Christian|Catholic|Jew|Jewish|Hindu|Buddhist|Sikh|Mormon|Protestant|"
    r"Jehovah'?s\s+Witness|Jehovas\s+vitne)|atheist|agnostic|religious"
)
_RELIGION_RE = [
    # «Kari er muslim», «He is a practising Jew», «Sara är troende muslim».
    re.compile(
        rf"(?i)\b{_BE}\s+{_ADV}(?:en\s+|ei\s+|et\s+|a\s+|an\s+)?"
        rf"(?:(?:praktiserende|praktiserande|troende|devout|practising|practicing|observant|from|aktiv)\s+)?"
        rf"(?P<v>{_RELIGION_STATE}){_STATE_END}"
    ),
    # «konverterte til islam», «converted to Catholicism», «konverterede til katolicismen».
    re.compile(
        r"(?i)\b(?:konverterte|konverterade|konverterede|converted|konvertert)\s+(?:til|till|to)\s+"
        r"(?P<v>islam|kristendommen|kristendomen|kristendom|katolisismen|katolicismen|katolicism(?:en)?|"
        r"jødedommen|judendomen|jødedom(?:men)?|buddhismen|buddhism|hinduismen|hinduism|"
        r"(?-i:Islam|Christianity|Catholicism|Judaism|Buddhism|Hinduism|Sikhism))\b"
    ),
    # «medlem av Jehovas vitner / menigheten / Den norske kirke».
    re.compile(
        r"(?i)\b(?:medlem|member)\s+(?:av|af|i|of)\s+(?:the\s+)?"
        r"(?P<v>(?-i:Jehovas\s+vitner|Jehovah'?s\s+Witnesses|Den\s+norske\s+kirke|Svenska\s+kyrkan|Folkekirken|"
        r"Pinsebevegelsen|Pingströrelsen|Frelsesarmeen|Frälsningsarmén|Salvation\s+Army|Scientology|"
        r"Den\s+katolske\s+kirke)|menigheten|församlingen|menigheden|moskeen|moskén|synagogen|"
        r"trossamfunnet|trossamfundet|(?:the\s+)?(?:mosque|synagogue|congregation))\b"
    ),
    # «går i messe/moskeen hver …», «attends mass/church/mosque».
    re.compile(
        r"(?i)\b(?:går\s+i|går\s+til|går\s+på|attends)\s+"
        r"(?P<v>messe|moskeen|moskén|synagogen|mass|(?:the\s+)?mosque|(?:the\s+)?synagogue|church)\s+"
        r"(?:hver|every|varje|on\s+(?:sundays|fridays|saturdays))"
    ),
    # «hennes religion», «his faith», «sin muslimske tro».
    re.compile(
        r"(?i)\b(?:hans|hennes|sin|min|hendes|his|her|my)\s+"
        r"(?P<v>(?:(?:muslimske|kristne|katolske|jødiske|judiska|muslimska|kristna|katolska)\s+tro)|"
        r"religion|religiøse\s+overbevisning|religiösa\s+övertygelse|religious\s+beliefs?|livssyn)\b(?!\s+(?:på|in|om|about))"
    ),
]

# ------------------------------------------------------------------ politikk
_PARTIES = (
    # nb
    r"Arbeiderpartiet|Høyre|Fremskrittspartiet|Senterpartiet|Sosialistisk\s+Venstreparti|SV|Venstre|"
    r"Kristelig\s+Folkeparti|KrF|Rødt|Miljøpartiet\s+De\s+Grønne|MDG|Frp|FrP|Ap|Sp|Pasientfokus|Partiet\s+Sentrum|"
    # sv
    r"Socialdemokraterna|Moderaterna|Sverigedemokraterna|Centerpartiet|Vänsterpartiet|Liberalerna|"
    r"Kristdemokraterna|Miljöpartiet|"
    # da
    r"Socialdemokratiet|Dansk\s+Folkeparti|Enhedslisten|SF|Radikale\s+Venstre|Det\s+Konservative\s+Folkeparti|"
    r"Liberal\s+Alliance|Moderaterne|Danmarksdemokraterne|Alternativet|"
    # en
    r"(?:the\s+)?(?:Labour|Conservative|Liberal\s+Democrat|Green|Republican|Democratic|Reform)\s+Party|"
    r"Labour|the\s+Conservatives|the\s+Tories|Lib\s+Dems?|SNP|the\s+Greens|the\s+Republicans|the\s+Democrats|"
    r"[A-ZÆØÅ][a-zæøå]+partiet|[A-ZÄÖ][a-zäö]+partiet"
)
_POLITICAL_RE = [
    # «stemte på Senterpartiet», «röstade på Miljöpartiet», «voted Labour», «voted for the Greens».
    re.compile(
        rf"\b(?i:stemte|stemmer|stemt|röstade|röstar|röstat|voted|votes|vote)\s+"
        rf"(?i:(?:på|for|för)\s+)?(?P<v>{_PARTIES})\b"
    ),
    # «medlem av Høyre», «member of the Labour Party», «partimedlem i Rødt», «er med i Vänsterpartiet».
    re.compile(
        rf"\b(?i:medlem|partimedlem|member|aktiv|active|engasjert|engagerad|engageret|med)\s+"
        rf"(?i:av|af|i|of|in)\s+(?P<v>{_PARTIES})\b"
    ),
    # «er Høyre-velger», «is a Labour supporter/voter».
    re.compile(
        rf"\b(?i:{_BE})\s+(?i:en\s+|a\s+|an\s+)?(?P<v>(?:{_PARTIES})(?:-|\s+)"
        rf"(?i:velger|tilhenger|väljare|anhängare|vælger|tilhænger|voter|supporter|member|activist))\b"
    ),
]

# ------------------------------------------------------------------ fagforening
_UNIONS = (
    # nb
    r"LO|YS|Unio|Akademikerne|Fagforbundet|Fellesforbundet|Tekna|NITO|Parat|Negotia|"
    r"El\s+og\s+IT\s+Forbundet|Handel\s+og\s+Kontor|HK|Delta|Utdanningsforbundet|Norsk\s+Sykepleierforbund|"
    r"Lederne|Samfunnsviterne|Econa|Juristforbundet|"
    # sv
    r"Unionen|Kommunal|IF\s+Metall|Vision|Sveriges\s+Ingenjörer|Akademikerförbundet\s+SSR|Jusek|Akavia|"
    r"Saco|TCO|Ledarna|Handels|Seko|"
    # da
    r"3F|Dansk\s+Metal|FOA|HK\s+Danmark|IDA|Djøf|DJØF|Krifa|Dansk\s+Sygeplejeråd|Lederne|"
    # en
    r"Unite|UNISON|GMB|Prospect|the\s+Teamsters|Teamsters|AFL-CIO|"
    r"[A-ZÆØÅ][a-zæøå]+forbundet|[A-ZÄÖ][a-zäö]+förbundet|fagforeningen|facket|"
    r"(?i:the\s+union|a\s+union|the\s+trade\s+union)"
)
_UNION_RE = [
    # «medlem av Fagforbundet», «medlem i Unionen», «member of UNISON», «union member at UNISON».
    re.compile(
        rf"\b(?i:medlem|member|organisert|organiserad|organiseret|fagorganisert|fackligt\s+ansluten|"
        rf"union\s+member|aktiv|active|tillitsvalgt)\s+(?i:av|af|i|of|in|at|for|för|hos|with)\s+(?P<v>{_UNIONS})\b"
    ),
    # «er fagorganisert», «is unionised», «är fackligt ansluten».
    re.compile(
        rf"(?i)\b{_BE}\s+{_ADV}(?P<v>fagorganisert|fagorganiseret|fackligt\s+ansluten|fackansluten|"
        rf"unioni[sz]ed|a\s+union\s+member|tillitsvalgt|tillidsrepræsentant|förtroendevald|shop\s+steward)"
        rf"{_STATE_END}"
    ),
]

# ------------------------------------------------------------------ seksuell orientering
_ORIENTATION = (
    r"homofil|lesbisk|bifil|homoseksuell|biseksuell|skeiv|panfil|panseksuell|aseksuell|"
    r"homosexuell|bisexuell|queer|pansexuell|asexuell|"
    r"bøsse|homoseksuel|biseksuel|"
    r"gay|lesbian|bisexual|homosexual|pansexual|asexual"
)
_ORIENTATION_RE = [
    # «Hun er lesbisk», «Han är också gay», «She is bisexual».
    re.compile(rf"(?i)\b{_BE}\s+{_ADV}(?:en\s+|a\s+)?(?P<v>{_ORIENTATION}){_STATE_END}"),
    # «kom ut som homofil», «came out as gay», «sprang ut som bisexuell».
    re.compile(
        rf"(?i)\b(?:kom\s+ut\s+som|kom\s+ud\s+som|sprang\s+ut\s+som|came\s+out\s+as|"
        rf"comes\s+out\s+as|identifiserer\s+seg\s+som|identifierar\s+sig\s+som|identificerer\s+sig\s+som|"
        rf"identifies\s+as)\s+(?:en\s+|a\s+)?(?P<v>{_ORIENTATION})\b"
    ),
]

_RULES = {
    "religion": (_RELIGION_RE, msg("religion knyttet til person")),
    "political_opinion": (_POLITICAL_RE, msg("politisk tilhørighet knyttet til person")),
    "trade_union": (_UNION_RE, msg("fagforeningsmedlemskap knyttet til person")),
    "sexual_orientation": (_ORIENTATION_RE, msg("seksuell orientering knyttet til person")),
}


def detect_special(doc: Document, name_spans: dict[int, list[tuple[int, int]]],
                   groups: set[str]) -> list[SpecialHit]:
    """Finner særlige personopplysninger. ``name_spans`` er navnefunn per blokk."""
    out: list[SpecialHit] = []
    cats = [c for c in SPECIAL_CATEGORIES if c in groups]
    if not cats:
        return out

    def add(cat, text, level, reason, i, s, e):
        if any(h.block_index == i and s < h.end and h.start < e for h in out):
            return
        out.append(SpecialHit(cat, text, level, reason, i, s, e))

    for i, b in enumerate(doc.blocks):
        text = b.text
        for cat in cats:
            for m in _LABEL_RE[cat].finditer(text):
                if m.group("v").strip().casefold() not in _EMPTY:
                    add(cat, m.group("v"), "sure", msg("merket felt"), i, m.start("v"), m.end("v"))
            if b.column_header and _LABEL_HEADER_RE[cat].match(b.column_header) and (m := _CELL_RE.match(text)):
                if m.group("v").strip().casefold() not in _EMPTY:
                    add(cat, m.group("v"), "sure", msg("kolonne «{header}»", header=b.column_header.strip()), i,
                        m.start("v"), m.end("v"))
        names = name_spans.get(i, [])
        for sm in _SENTENCE.finditer(text):
            s0, s1 = sm.start(), sm.end()
            sentence = sm.group(0)
            if not (_PRONOUN_RE.search(sentence) or any(s0 <= a and e <= s1 for a, e in names)):
                continue
            for cat in cats:
                rules, reason = _RULES[cat]
                for rx in rules:
                    for m in rx.finditer(sentence):
                        s, e = s0 + m.start("v"), s0 + m.end("v")
                        # Treffet kan ikke være selve navnet («Kristen Berg»).
                        if any(a < e and s < b_ for a, b_ in names):
                            continue
                        add(cat, m.group("v"), "possible", reason, i, s, e)
    return out
