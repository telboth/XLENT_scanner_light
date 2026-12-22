"""Sladding som kan reverseres: funn byttes ut med koder («Person 1») før teksten limes inn
i en AI-tjeneste, og svaret kan settes tilbake til de ekte verdiene lokalt.

Dette er pseudonymisering, ikke anonymisering: sammenhengen i teksten kan fortsatt peke ut
en person, og det skanneren ikke finner, blir ikke byttet ut.

Koblingen mellom kode og verdi er like sensitiv som originalteksten. Den finnes bare i et
``Mapping``-objekt i minnet, og skal aldri logges, lagres eller tas med i rapporter.
"""
from __future__ import annotations

import html
import re
import threading
from dataclasses import dataclass

from xlent_scanner_light.extract import TABLE_CELL, Document
from xlent_scanner_light.i18n import msg, tr, variants
from xlent_scanner_light.names import _ambiguous
from xlent_scanner_light.redact import targets_from_findings
from xlent_scanner_light.settings import Settings
from xlent_scanner_light.wordlists import load_wordlists, normalize

PERSON = "Person"
OTHER = "Verdi"  # egne mønstre og ukjente kategorier
LABELS = {
    "person_name": PERSON,
    "email": "E-post",
    "phone": "Telefon",
    "fodselsnummer_no": "ID-nummer",
    "personnummer_se": "ID-nummer",
    "cpr_dk": "ID-nummer",
    "bank_account_no": "Konto",
    "iban": "Konto",
    "credit_card": "Betalingskort",
    "secret": "Hemmelighet",
    "blacklist": "Term",
    "client": "Kunde",
    "company": "Firma",
    "org_nr_no": "Orgnummer",
    "org_nr_se": "Orgnummer",
    "cvr_dk": "Orgnummer",
    "address": "Adresse",
    "medical": "Helseopplysning",
    "birth_date": "Fødselsdato",
    "ethnicity": "Etnisitet",
    "religion": "Religion",
    "political_opinion": "Politikk",
    "trade_union": "Fagforening",
    "sexual_orientation": "Legning",
    "rate": "Beløp",
    "amount": "Beløp",
    "unit_price": "Beløp",
    "salary": "Beløp",
    "margin": "Sats",
    "url": "Lenke",
    "ip_address": "IP-adresse",
    "education": "Utdanning",
    "criminal": "Straffesak",
    "personnel": "Personalsak",
    "username": "Brukernavn",
    "server_name": "Server",
    "file_path": "Filsti",
}
# Slik kan AI-tjenesten ha oversatt eller omskrevet kodeordet (svensk, dansk, engelsk).
_ALIASES = {
    "E-post": ("epost", "e-mail", "email", "e-postadresse", "email address"),
    "Telefon": ("phone", "telephone", "telefonnummer", "phone number"),
    "ID-nummer": ("id number", "id nummer", "id-number"),
    "Konto": ("account", "kontonummer", "account number", "bank account"),
    "Betalingskort": ("payment card", "credit card", "betalkort"),
    "Hemmelighet": ("secret", "hemlighet", "hemmelighed"),
    "Kunde": ("customer", "client", "kund"),
    "Firma": ("company", "företag", "virksomhed", "virksomhet"),
    "Orgnummer": ("org number", "org. number", "org.nr.", "organisasjonsnummer", "organisation number",
                  "organization number", "organisationsnummer"),
    "Adresse": ("address", "adress"),
    "Helseopplysning": ("health information", "hälsouppgift", "helbredsoplysning", "helseoplysning"),
    "Fødselsdato": ("date of birth", "birth date", "födelsedatum"),
    "Etnisitet": ("ethnicity", "etnicitet"),
    "Politikk": ("politics", "politik"),
    "Fagforening": ("union", "trade union", "fackförbund", "fagforbund"),
    "Legning": ("orientation", "läggning"),
    "Beløp": ("amount", "belopp", "beløb"),
    "Sats": ("rate",),
    "Lenke": ("link", "länk"),
    "IP-adresse": ("ip address", "ip-address", "ip-adress"),
    "Utdanning": ("education", "utbildning", "uddannelse"),
    "Straffesak": ("criminal case", "criminal record", "brottmål", "straffesag"),
    "Personalsak": ("hr case", "personnel matter", "personalärende", "personalesag"),
    "Brukernavn": ("username", "user name", "användarnamn", "brugernavn"),
    "Server": ("servernavn", "servername", "host"),
    "Filsti": ("file path", "filepath", "sökväg", "filsökväg"),
    OTHER: ("value", "värde", "værdi"),
}
_WORDS = {label.casefold(): label for label in {*LABELS.values(), OTHER}}
_WORDS.update({a: label for label, aliases in _ALIASES.items() for a in aliases})
# Kodeordet følger språket i grensesnittet, og kjennes igjen på alle språk etter et bytte.
_WORDS.update({v.casefold(): label for label in {*LABELS.values(), OTHER} for v in variants(label).values()})
_WORD_RX = "|".join(re.escape(w) for w in sorted(_WORDS, key=len, reverse=True))
_GAP = r"[ \t\u00a0\u202f_-]{0,2}"  # ikke linjeskift: «Person\n1. punkt» er en liste
# «Person 1», «person-1», «PERSON 1s», «Person **1**», «Person 1's». Hele tallet leses alltid,
# så «Person 10» forveksles aldri med «Person 1».
CODE_RE = re.compile(
    rf"(?<!\w)(?P<word>{_WORD_RX}){_GAP}(?:nr\.?{_GAP}|#)?(?P<bold>\*\*)?(?P<n>[1-9]\d*)(?(bold)\*\*)"
    r"(?P<gen>s(?!\w))?(?![^\W_])",
    re.IGNORECASE,
)
_PLURAL_RE = re.compile(r"(?<!\w)(?:persons|personer|personene|personerna|personerne)[ \u00a0](?P<n>[1-9]\d*)(?!\w)", re.IGNORECASE)
# «Person 1 og 2»: det siste tallet har ikke noe kodeord og kan ikke settes tilbake sikkert.
_ENUM_AFTER = re.compile(r"[ \u00a0]?(?:,|/|&|–|-|og|and|och)[ \u00a0]?(?P<n>[1-9]\d*)(?![\w.,]*\d)(?!\w)", re.IGNORECASE)
_NUMBER_GOES_ON = re.compile(r"[.,]\d|[ \u00a0\u202f]\d{3}(?!\d)")
_COUNT_BEFORE = re.compile(r"(?:\bper|\bpr\.?|\bhver|\bhvert|\bvarje|\beach|\bevery)\s*$", re.IGNORECASE)
_UNIT_AFTER = re.compile(
    r"\s*(?:%|(?:kr|kroner|kronor|nok|sek|dkk|eur|usd|time|timer|timme|timmar|hours?|dag|dager|dagar|dage|days?|"
    r"uke|uker|vecka|uge|weeks?|måned|måneder|månad|months?|år|years?|stk|gang|ganger)\b)", re.IGNORECASE)

_PARTICLES = frozenset("van von der den de da di du la le af av bin ibn al el".split())


def code_word(label: str) -> str:
    return tr(msg(label))


@dataclass(eq=False)
class Entity:
    label: str
    value: str  # settes inn når svaret føres tilbake
    n: int = 0  # 0 til koden faktisk er brukt i en tekst
    tokens: tuple[str, ...] = ()  # navneledd uten initialer, bare for personer
    initials: tuple[str, ...] = ()
    sure: bool = True

    @property
    def code(self) -> str:
        return f"{code_word(self.label)} {self.n}"


@dataclass
class Pseudonymized:
    text: str
    replaced: int
    counts: dict[str, int]  # alle kodeord funnet i teksten, også de som er valgt bort
    codes: list[tuple[str, str]]  # (kode, verdi) brukt i denne teksten
    remaining: list[str]  # verdier og navneledd som fortsatt står i teksten
    kept: list[str]  # firmanavn o.l. som er funnet, men ikke byttet ut
    already: list[str]  # koder fra tidligere som sto i teksten


@dataclass
class Restored:
    text: str
    html: str
    replaced: int
    unknown: list[str]  # ser ut som en kode, men har ingen kobling
    uncertain: list[str]  # kan være en kode, men kan også være vanlig tekst
    unused: list[str]  # koder i sist kodede tekst som ikke er med i svaret


def _squash(text: str) -> str:
    return " ".join(text.split())


def _excerpt(text: str) -> str:
    """De første ordene, nok til å finne stedet igjen i svaret."""
    return " ".join(text.split("\n")[0].split()[:4])


def _name_tokens(text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(navneledd, initialer). «Hansen, Kari» leses som «Kari Hansen»."""
    if text.count(",") == 1:
        last, given = text.split(",")
        text = f"{given} {last}"
    parts = [p for p in text.split() if p.casefold() not in _PARTICLES or p[:1].isupper()]
    initials = tuple(normalize(p[0]) for p in parts if len(p) == 2 and p.endswith("."))
    return tuple(normalize(p) for p in parts if not p.endswith(".")), initials


def _display_name(text: str) -> str:
    if text.count(",") == 1:
        last, given = (p.strip() for p in text.split(","))
        text = f"{given} {last}"
    text = _squash(text)
    return text.title() if text.isupper() else text


def _value_key(label: str, value: str) -> str:
    if label == "Hemmelighet":
        return value
    if label in {"Telefon", "ID-nummer", "Konto", "Betalingskort", "Orgnummer"}:
        key = re.sub(r"[\s.()/-]", "", value).casefold()
        key = re.sub(r"^(?:\+|00)47(?=\d{8}$)", "", key) if label == "Telefon" else key
        return key or value
    return _squash(value).casefold()


def _s_makes_another_name(token: str) -> bool:
    """«Jona» + s er oftere fornavnet Jonas enn genitiv, mens «Kari» + s er genitiv."""
    wl = load_wordlists()
    longer, short = wl.first(token + "s"), wl.first(token)
    return longer is not None and longer.bucket > (short.bucket if short else 0)


class Mapping:
    """Koblingen mellom koder og verdier. Lever bare i minnet; ``clear`` glemmer alt.
    Samme verdi får samme kode i alle tekster til koblingen tømmes."""

    def __init__(self):
        self._lock = threading.RLock()
        self.clear()

    def __repr__(self) -> str:  # verdier skal ikke havne i en feilmelding eller logg
        return f"<Mapping: {len(self._codes)} koder>"

    def __len__(self) -> int:
        return len(self._codes)

    def clear(self) -> None:
        with self._lock:
            self._codes: dict[tuple[str, int], Entity] = {}
            self._values: dict[tuple[str, str], Entity] = {}
            self._persons: list[Entity] = []
            self._reserved: set[tuple[str, int]] = set()
            self._last: list[Entity] = []

    # -------------------------------------------------------- fra verdi til kode
    def _issue(self, e: Entity) -> None:
        if e.n:
            return
        n = 1
        while (e.label, n) in self._codes or (e.label, n) in self._reserved:
            n += 1
        e.n = n
        self._codes[(e.label, n)] = e

    def _group_persons(self, names: dict[str, bool], settings: Settings, in_column: set[str]) -> dict[str, Entity]:
        """Knytter hver skrivemåte til en person. Et fornavn eller etternavn alene knyttes til
        det fulle navnet bare når nøyaktig én person passer; ellers får det sin egen kode. Det gjelder også navn i
        ``in_column``: «Kari» under «Fornavn» er ikke nødvendigvis den Kari som nevnes ellers."""
        parsed = {text: _name_tokens(text) for text in names}
        full = sorted((t for t in names if len(parsed[t][0]) >= 2), key=lambda t: (-len(parsed[t][0]), t.isupper()))
        here: list[Entity] = []
        out: dict[str, Entity] = {}

        def pick(pool, fits):
            hits = [e for e in pool if fits(e)]
            return hits[0] if len(hits) == 1 else None

        def initials_ok(e: Entity, initials) -> bool:
            return all(any(t.startswith(i) for t in e.tokens) or i in e.initials for i in initials)

        def add(text: str) -> Entity:
            tokens, initials = parsed[text]
            e = Entity(PERSON, _display_name(text), tokens=tokens, initials=initials, sure=names[text])
            self._persons.append(e)
            return e

        for text in full:
            tokens, initials = parsed[text]

            def same(e, tokens=tokens, initials=initials):
                return e.tokens == tokens and (not initials or not e.initials or e.initials == initials)

            def middle_name_left_out(e, tokens=tokens, initials=initials):
                return (len(e.tokens) >= 2 and e.tokens[0] == tokens[0] and e.tokens[-1] == tokens[-1]
                        and (set(tokens) <= set(e.tokens) or set(e.tokens) <= set(tokens)) and initials_ok(e, initials))

            e = (pick(here, same) or pick(self._persons, same) or pick(here, middle_name_left_out)
                 or pick(self._persons, middle_name_left_out) or add(text))
            e.sure = e.sure or names[text]
            if e not in here:
                here.append(e)
            out[text] = e

        def resolve_single(tokens, initials) -> Entity | None:
            def fits(e):
                return len(e.tokens) >= 2 and tokens[0] in e.tokens and initials_ok(e, initials)

            if any(fits(e) for e in here):
                return pick(here, fits)
            return pick(self._persons, fits)

        for text in names:
            tokens, initials = parsed[text]
            if text in out or not tokens:
                continue
            e = None if text in in_column else resolve_single(tokens, initials)
            if e is None:
                e = pick(self._persons, lambda e: e.tokens == tokens and e.initials == initials) or add(text)
            out[text] = e

        # Personer fra tidligere tekster i samme samtale kjennes igjen også når skanneren ikke
        # ville funnet dem i denne teksten («Skriv en ny e-post til Kari»).
        for e in list(self._persons):
            if not e.n or settings.is_allowed(e.value):
                continue
            out.setdefault(e.value, e)
            if not e.sure or len(e.tokens) < 2:
                continue
            for word in {e.value.split()[0], e.value.split()[-1]}:
                t = normalize(word)
                if word in out or t in _ambiguous() or load_wordlists().is_place(word) or settings.is_allowed(word):
                    continue
                out[word] = resolve_single((t,), ()) or pick(self._persons, lambda x, t=t: x.tokens == (t,)) or add(word)
        return out

    def pseudonymize(self, text: str, findings, settings: Settings | None = None,
                     skip: set[str] | frozenset[str] = frozenset()) -> Pseudonymized:
        """Bytter ut funnene i ``text``. ``findings`` kommer fra scan.find_all på samme innhold.
        Kodeord i ``skip`` (f.eks. «Beløp») byttes ikke ut."""
        settings = settings or Settings()
        with self._lock:
            return self._pseudonymize(text, list(findings), settings, skip)

    def _pseudonymize(self, text, findings, settings, skip) -> Pseudonymized:
        targets = targets_from_findings(findings, settings.redact_possible, settings.redact_companies)
        first_seen: dict[str, int] = {}
        for i, f in enumerate(findings):
            first_seen.setdefault(f.text, i)
        targets.sort(key=lambda t: first_seen[t.text])
        sure = {f.text for f in findings if f.level == "sure"}
        already: list[str] = []
        for m in CODE_RE.finditer(text):
            key = (_WORDS[m["word"].casefold()], int(m["n"]))
            if key in self._codes:
                if self._codes[key].code not in already:
                    already.append(self._codes[key].code)
            else:
                self._reserved.add(key)  # står i originalen: koden må ikke brukes til noe annet

        surfaces: dict[str, Entity | None] = {}  # None: skal stå urørt
        in_column = {f.text for f in findings if any(name.startswith("kolonne") for name, _ in f.signals)}
        persons = self._group_persons({t.text: t.text in sure for t in targets if t.category == "person_name"},
                                      settings, in_column)
        for t in targets:
            if t.category == "person_name":
                continue
            label = LABELS.get(t.category, OTHER)
            key = (label, _value_key(label, t.text))
            surfaces[t.text] = self._values.setdefault(key, Entity(label, t.text))
        for e in self._values.values():
            if e.n and not settings.is_allowed(e.value):
                surfaces.setdefault(e.value, e)
        for s, e in list(surfaces.items()):
            if e.label in skip:
                surfaces[s] = None
        for s, e in persons.items():
            surfaces.setdefault(s, None if PERSON in skip else e)
        # Firmanavn som ikke skal byttes ut, står urørt: «Hansen Konsult AS» skal ikke bli
        # «Person 1 Konsult AS». Inneholder firmanavnet et fullt personnavn, byttes navnet likevel.
        kept: list[str] = []
        full_names = [_squash(s).casefold() for s, e in persons.items() if len(e.tokens) >= 2 and " " in s]
        for f in findings:
            if f.category == "company" and f.text not in surfaces:
                if f.text not in kept:
                    kept.append(f.text)
                if not any(n in _squash(f.text).casefold() for n in full_names):
                    surfaces[f.text] = None

        counts: dict[str, int] = {}
        used: list[Entity] = []
        replaced = 0

        folded = {_squash(s).casefold(): s for s in persons}

        def lookup(hit: str) -> tuple[str, str] | None:
            for body, gen in ((hit, ""), (hit[:-1], "s")):
                if body in surfaces:
                    return body, gen
                if (s := folded.get(_squash(body).casefold())) is not None:
                    return s, gen
                if not hit.endswith("s"):
                    break
            return None

        def swap(m: re.Match) -> str:
            nonlocal replaced
            found = lookup(m.group(0))
            if found is None:
                return m.group(0)
            surface, gen = found
            e = surfaces[surface]
            if surface in persons or e is not None:
                label = PERSON if e is None else e.label
            else:
                label = next((LABELS.get(t.category, OTHER) for t in targets if t.text == surface), None)
            if label:
                counts[label] = counts.get(label, 0) + 1
            if e is None:
                return m.group(0)
            self._issue(e)
            if e not in used:
                used.append(e)
            replaced += 1
            return e.code + gen

        rx = self._regex(surfaces, persons)
        new = rx.sub(swap, text) if rx else text
        if used or already:
            self._last = used + [self._codes[k] for k in self._codes if self._codes[k].code in already and self._codes[k] not in used]
        return Pseudonymized(
            text=new, replaced=replaced, counts=counts,
            codes=[(e.code, e.value) for e in sorted(used, key=lambda e: (e.label != PERSON, e.label, e.n))],
            remaining=self._remaining(new, surfaces, persons, kept), kept=kept, already=already,
        )

    @staticmethod
    def _regex(surfaces, persons) -> re.Pattern | None:
        """Alle skrivemåter i ett uttrykk, lengste først, slik at ingenting byttes to ganger."""
        alts = []
        for s in sorted(surfaces, key=lambda s: (-len(s), s)):
            words = s.split()
            if s not in persons:
                alts.append(re.escape(s))
            elif len(words) > 1:  # navnet kan være delt over to linjer eller skrevet med små bokstaver
                alts.append("(?i:" + r"\s+".join(re.escape(w) for w in words) + "s?)")
            else:
                # Ikke «Kari» i «Kari-Anne».
                gen = "" if _s_makes_another_name(s) else "s?"
                alts.append(rf"(?<![^\W\d_]-){re.escape(s)}{gen}(?!-[A-ZÆØÅÄÖ][a-zæøåäö])")
        return re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)") if alts else None

    @staticmethod
    def _remaining(text: str, surfaces, persons, kept) -> list[str]:
        """Kontroll: står noe av det som ble byttet ut, fortsatt i teksten?
        Firmanavn som bevisst står urørt, regnes ikke med."""
        for name in kept:
            text = text.replace(name, " ")
        low = _squash(text).casefold()
        out = {s for s, e in surfaces.items() if e is not None and (s not in persons or " " in s)
               and _squash(s).casefold() in low}
        for s, e in persons.items():
            if surfaces.get(s) is None:
                continue
            for word in s.replace(",", " ").split():
                if len(word) > 2 and word[0].isupper() and re.search(rf"(?<!\w){re.escape(word)}s?(?!\w)", text):
                    out.add(word)
        return sorted(out)

    # -------------------------------------------------------- fra kode til verdi
    def restore(self, answer: str) -> Restored:
        with self._lock:
            return self._restore(answer)

    def _restore(self, answer: str) -> Restored:
        plain: list[str] = []
        marked: list[str] = []
        unknown: list[str] = []
        uncertain: list[str] = []
        seen: set[Entity] = set()
        labels = {label for label, _ in self._codes}
        pos = replaced = 0

        def note(where: list[str], what: str) -> None:
            what = _squash(what)
            if what not in where:
                where.append(what)

        def emit(raw: str, value: str | None = None, cls: str = "") -> None:
            plain.append(raw if value is None else value)
            shown = html.escape(plain[-1])
            marked.append(f'<mark class="{cls}">{shown}</mark>' if cls else shown)

        for m in CODE_RE.finditer(answer):
            emit(answer[pos:m.start()])
            pos = m.end()
            raw, label, n = m.group(0), _WORDS[m["word"].casefold()], int(m["n"])
            e = self._codes.get((label, n))
            before, after = answer[max(0, m.start() - 20):m.start()], answer[m.end():m.end() + 20]
            if e is None:
                # Bare kodeord vi har delt ut, og ikke tall som fortsetter («Telefon 912 34 567»).
                if label in labels and (label, n) not in self._reserved and not re.match(r"[ \u00a0.,-]?\d", after):
                    note(unknown, raw)
                    emit(raw, cls="missing")
                else:
                    emit(raw)
                continue
            # «Per person 1 time» og «Beløp 1 500 kr» er vanlig tekst, ikke koder.
            if _NUMBER_GOES_ON.match(after) or (
                m["word"].islower() and (_COUNT_BEFORE.search(before) or _UNIT_AFTER.match(after))
            ):
                note(uncertain, _excerpt(raw + after))
                emit(raw, cls="missing")
                continue
            value = e.value
            if m["gen"]:
                value += "'" if value[-1:].casefold() in {"s", "x", "z"} else "s"
            if m["bold"]:
                value = f"**{value}**"
            emit(raw, value, "name" if label == PERSON else "other")
            seen.add(e)
            replaced += 1
            if (x := _ENUM_AFTER.match(answer, m.end())) and (label, int(x["n"])) in self._codes \
                    and not _UNIT_AFTER.match(answer[x.end():x.end() + 20]):
                note(uncertain, raw + x.group(0))
        emit(answer[pos:])
        for m in _PLURAL_RE.finditer(answer):
            if (PERSON, int(m["n"])) in self._codes:
                note(uncertain, _excerpt(answer[m.start():m.end() + 20]))
        return Restored("".join(plain), "".join(marked), replaced, unknown, uncertain,
                        [e.code for e in self._last if e not in seen])


def document_text(doc: Document) -> str:
    """Dokumentet som ren tekst, klart til å limes inn. Celler i samme tabellrad settes på én linje."""
    lines: list[str] = []
    previous = None
    for block in doc.blocks:
        if block.hidden:  # kommentarer, slettet tekst og lignende skal ikke limes inn uten at brukeren vet det
            continue
        row = None
        if block.kind == TABLE_CELL:
            m = re.match(r"(?s)(.*, rad \d+), kolonne \d+$", block.location) or re.match(r"(?s)(.*)![A-Z]+(\d+)$", block.location)
            row = m.groups() if m else None
        if row is not None and row == previous:
            lines[-1] += " | " + block.text
        else:
            lines.append(block.text)
        previous = row
    return "\n".join(lines)
