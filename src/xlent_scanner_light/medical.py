"""Helseopplysninger: merkede felt og helseord knyttet til en person.

Helseopplysninger er særlige kategorier personopplysninger (GDPR art. 9). Et helseord
alene i en fagtekst («modeller for kreftdiagnostikk») sier ingenting om en person, så
ordlisten teller bare når en person nevnes i samme avsnitt:
- merket felt med verdi («Diagnose: …», «Legemiddel: …», «Pasient-ID: …»): sikkert
- helseord og et personnavn i samme avsnitt: sikkert
- helseord og et personord («pasienten», «den ansatte», «hun») eller et uttrykk som bare
  brukes om en person («er sykmeldt», «fikk diagnosen»), uten gjenkjent navn: mulig
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from xlent_scanner_light.extract import Document
from xlent_scanner_light.i18n import msg

# Merkede felt: ledetekst + kolon/nummertegn + verdi frem til linje- eller setningsslutt.
_FIELD_LABELS = [
    # nb/nn
    "diagnose", "diagnoser", "bidiagnose", "hoveddiagnose", "legemiddel", "legemidler", "medisin",
    "medisiner", "medikament", "resept", "pasient-id", "pasientid", "pasientnr", "journalnr",
    "journalnummer", "journal nr", "sykmeldingsgrad", "sykemeldingsgrad", "funksjonsnedsettelse",
    "allergi", "allergier", "helseopplysninger",
    # sv
    "diagnos", "läkemedel", "patient-id", "journalnummer", "sjukskrivningsgrad",
    # da
    "lægemiddel", "lægemidler", "medicin", "patient-nr", "sygemeldingsgrad",
    # en
    "diagnosis", "diagnoses", "medication", "medications", "prescription", "patient id",
    "patient no", "medical record number", "mrn", "allergies", "icd-10", "icd10",
]
_LABEL_ALT = "|".join(re.escape(x).replace(r"\ ", r"[\s.]?") for x in sorted(_FIELD_LABELS, key=len, reverse=True))
# Ledeteksten må stå først i linjen eller etter et skille («…; Diagnose: …»), ikke midt i en
# setning («Feilsøking: diagnose: minnelekkasje»).
_FIELD_RE = re.compile(
    r"(?i)(?:^|(?<=[\n\r;|\t])|(?<=[.;|]\s))\s*(?:" + _LABEL_ALT + r")\.?\s*[:#]\s*(?P<v>[^\n\r;.]{2,80}?)\s*(?=$|[\n\r;]|\.(?:\s|$))"
)

_HEADER_RE = re.compile(r"(?i)^(?:" + _LABEL_ALT + r")\.?\s*:?$")

# ICD-10-kode med ledetekst («ICD-10 F32.1», «diagnosekode J45»).
_ICD_RE = re.compile(
    r"(?i)(?:icd-?10|diagnosekode|diagnoskod|diagnosis code)\s*:?\s*(?P<v>(?-i:[A-TV-Z]\d{2}(?:\.\d{1,2})?))(?![\w])"
)

# Helseord som sier noe om en persons helse. Bare entydige ord: ikke «slag», «MS», «abort» eller
# «operasjon», som oftere betyr noe annet i arbeidsdokumenter, og ikke yrker («psykolog»).
_HEALTH_WORDS = [
    # nb/nn
    "sykmeldt", "sykemeldt", "sjukmeld", "sykmelding", "sykemelding", "sykefravær", "delvis sykmeldt",
    "langtidssykmeldt", "arbeidsavklaringspenger", "uføretrygd", "uføretrygdet", "ufør",
    "depresjon", "deprimert", "angstlidelse", "panikkangst", "utbrent", "utbrenthet", "kreft",
    "kreftsyk", "cellegift", "strålebehandling", "diabetes", "epilepsi", "hjerteinfarkt",
    "hjerneslag", "adhd", "autisme", "asperger", "schizofreni", "bipolar", "ptsd", "spiseforstyrrelse",
    "rusmisbruk", "alkoholisme", "alkoholavhengig", "rusavhengig", "gravid", "graviditet",
    "svangerskap", "svangerskapspermisjon", "spontanabort", "innlagt på sykehus",
    "innlagt på psykiatrisk", "demens", "alzheimer",
    "hiv", "hepatitt", "migrene", "fibromyalgi", "kols", "astma", "dysleksi", "ms-diagnose",
    # sv
    "sjukskriven", "sjukskrivning", "sjukskrivningen", "sjukersättning", "depression", "utbränd",
    "utbrändhet", "cancer", "graviditet", "gravid", "inlagd på sjukhus", "missbruk",
    # da
    "sygemeldt", "sygemelding", "sygefravær", "depressiv", "stress-sygemeldt", "kræft",
    "indlagt på hospital", "graviditetsorlov",
    # en
    "sick leave", "on sick leave", "depressed", "anxiety disorder", "burnout", "burned out",
    "chemotherapy", "diabetic", "epileptic", "heart attack", "stroke patient", "autism",
    "schizophrenia", "bipolar disorder", "eating disorder", "substance abuse", "alcoholism",
    "pregnant", "pregnancy", "maternity leave", "miscarriage", "hospitalised", "hospitalized",
    "dementia", "medical leave",
    # Sykdom, behandling og legemidler generelt (teller bare med person i samme avsnitt).
    "sykdom", "sykdommen", "alvorlig syk", "sjukdom", "sygdom", "illness", "serious illness", "disease",
    "medisiner", "medisinering", "medikamenter", "antibiotika", "smertestillende", "antidepressiva",
    "fikk resept", "på resept", "lungebetennelse", "infeksjon", "influensa", "allergisk", "operert",
    "läkemedel", "lægemidler", "medication", "medications", "prescribed", "antibiotics", "painkillers",
    "antidepressants", "insulin", "infection", "influenza", "pneumonia", "allergic", "surgery", "malaria",
    "covid", "covid-19", "long covid", "tuberculosis", "tuberkulose",
    # Engelske, svenske og danske motstykker til de norske ordene over.
    "asthma", "migraine", "epilepsy", "dyslexia", "copd", "hepatitis", "fibromyalgia", "anxiety",
    "eating disorder", "heart failure", "cancer diagnosis", "astma", "migrän", "epilepsi", "dyslexi",
    "migræne", "ordblind", "kræftsyg", "hjärtinfarkt", "blodpropp", "blodprop",
    # Vanlige legemidler (virkestoff og merkenavn).
    "paracetamol", "paracet", "ibuprofen", "ibux", "voltaren", "diklofenak", "kodein", "morfin", "tramadol",
    "sertralin", "sertraline", "escitalopram", "cipralex", "fluoksetin", "fluoxetine", "prozac", "zoloft",
    "metformin", "levaxin", "levothyroxine", "ritalin", "metylfenidat", "methylphenidate", "concerta",
    "imovane", "zopiklon", "sobril", "vival", "valium", "diazepam", "malarone", "lyrica", "pregabalin",
    # Flere vanlige legemidler i Norden og på engelsk. Ord som også er vanlige navn eller ord
    # («Yasmin», «lithium», «PrEP»/«prep», «Treo») er utelatt med vilje.
    "paralgin", "paralgin forte", "pinex", "pinex forte", "alvedon", "ipren", "panodil", "pamol", "ibumetin",
    "tylenol", "advil", "nurofen", "aspirin", "albyl", "albyl-e", "magnyl", "globoid", "acetylsalisylsyre",
    "penicillin", "penicillinkur", "antibiotikakur", "antibiotikum", "kåvepenin", "apocillin", "amoxicillin",
    "flagyl", "doksysyklin", "doxycyklin", "doxycycline", "ciproxin", "selexid", "lariam", "mefloquine",
    "citalopram", "venlafaxin", "venlafaxine", "efexor", "mirtazapin", "mirtazapine", "remeron", "wellbutrin",
    "bupropion", "abilify", "zyprexa", "olanzapin", "olanzapine", "seroquel", "quetiapin", "quetiapine",
    "risperdal", "lamictal", "lamotrigin", "lamotrigine", "keppra", "orfiril", "tegretol", "elvanse",
    "strattera", "medikinet", "circadin", "stilnoct", "zolpidem", "oxazepam", "xanax", "alprazolam", "rivotril",
    "klonazepam", "clonazepam", "atarax", "oxycontin", "oksykodon", "oxykodon", "oxycodone", "metadon",
    "methadone", "subutex", "suboxone", "buprenorfin", "buprenorphine", "antabus", "naltrekson", "naltrexone",
    "ozempic", "wegovy", "saxenda", "semaglutid", "semaglutide", "lantus", "novorapid", "humalog", "januvia",
    "atorvastatin", "lipitor", "simvastatin", "zocor", "marevan", "warfarin", "eliquis", "apixaban", "xarelto",
    "plavix", "losartan", "cozaar", "metoprolol", "selo-zok", "amlodipin", "amlodipine", "norvasc", "ramipril",
    "triatec", "omeprazol", "omeprazole", "losec", "nexium", "somac", "pantoprazol", "pantoprazole",
    "prednisolon", "prednisolone", "prednison", "prednisone", "ventoline", "airomir", "symbicort", "seretide",
    "flutide", "bricanyl", "aerius", "zyrtec", "cetirizin", "cetirizine", "clarityn", "viagra", "cialis",
    "sildenafil", "p-piller", "p-pille", "p-stav", "microgynon", "mirena", "nexplanon", "ellaone", "angrepille",
    "truvada", "humira", "enbrel", "remicade", "metotreksat", "methotrexate", "euthyrox", "thyroxin", "imurel",
    "tamoxifen", "herceptin", "keytruda", "cellgift",
]
_HEALTH_RE = re.compile(
    r"(?i)(?<![\w-])(?:" + "|".join(re.escape(w) for w in sorted(set(_HEALTH_WORDS), key=len, reverse=True))
    + r")(?![\w-])"
)
# Ord og uttrykk som bare brukes om en bestemt person («er sykmeldt», «fikk diagnosen»).
# De gir et mulig funn også når personen ikke er gjenkjent (ukjent navn, «hun», «han»).
_PERSONAL_STATE_RE = re.compile(
    r"(?i)(?<![\w-])(?:(?:delvis |langtids)?sykm?e?meldt|sjukskriven|sygemeldt|on sick leave|"
    r"(?:fikk|har fått|med|fått|stilt) diagnosen|(?:fick|har fått|med) diagnosen|diagnosed with|"
    r"(?:er|är|is|was|var|blev|ble) (?:gravid|pregnant)|innlagt på (?:sykehus|psykiatrisk)|inlagd på sjukhus|indlagt på hospital|hospitali[sz]ed)(?![\w-])"
)
# Personord som peker på en bestemt person uten navn.
_PERSON_WORDS = re.compile(
    r"(?i)(?<![\w])(?:pasienten|patienten|the patient|den ansatte|den anställde|den ansatte|medarbeideren|"
    r"medarbetaren|medarbejderen|arbeidstakeren|arbetstagaren|the employee|konsulenten|kandidaten|"
    r"søkeren|sökanden|the candidate|eleven|studenten|han|hun|hen|hon|she|he"
    # Første person: forfatteren skriver om seg selv (CV, søknad, e-post).
    # «I» bare med stor bokstav (norsk «i» er en preposisjon), «min» ikke som forkortelse for minutter.
    r"|jeg|meg|min(?!\.)|mitt|mine|jag|mig|me|my|myself|(?-i:I))(?![\w'’])"
    # «the patient flow», «pasienten-portalen»: ordet beskriver et tema, ikke en person.
    r"(?![\s-]+(?:flow|flyt|journey|reise|portal|portalen|record|records|pathway|safety|sikkerhet|"
    r"experience|opplevelse|data|dashboard|app|system|systems))"
)
# Fagtekst om helse som tema: et helseord rett før slike ord handler ikke om en person.
_TOPIC_AFTER = re.compile(
    r"(?i)^[\s-]*(?:forskning|research|diagnostikk|diagnostics|deteksjon|detection|screening|data|"
    r"datasett|dataset|register|registeret|modell|model|studie|study|behandlingen\b|forening|society|"
    r"klinikk|clinic|avdeling|department|sektor|sector|pasienter|patients|prediction|prediksjon|"
    r"tracking|management|system|systems|app|platform|plattform|software|industry|industri|"
    r"selskap|company|companies|management|prosjekt|project)"
)


@dataclass
class MedicalHit:
    text: str
    level: str
    reason: str
    block_index: int
    start: int
    end: int


def detect_medical(doc: Document, person_blocks: set[int]) -> list[MedicalHit]:
    out: list[MedicalHit] = []
    for i, b in enumerate(doc.blocks):
        text = b.text
        taken: list[tuple[int, int]] = []

        def add(s: int, e: int, level: str, reason: str) -> None:
            if any(s < te and ts < e for ts, te in taken):
                return
            taken.append((s, e))
            out.append(MedicalHit(text[s:e], level, reason, i, s, e))

        for m in _ICD_RE.finditer(text):
            add(m.start("v"), m.end("v"), "sure", msg("diagnosekode (ICD-10)"))
        for m in _FIELD_RE.finditer(text):
            add(m.start("v"), m.end("v"), "sure", msg("merket helsefelt"))
        # Tabellcelle under en kolonne som «Diagnose» eller «Legemiddel».
        if b.column_header and _HEADER_RE.match(b.column_header.strip()) and text.strip():
            s0 = len(text) - len(text.lstrip())
            add(s0, len(text.rstrip()), "sure", msg("helsefelt (kolonne «{header}»)", header=b.column_header.strip()))
        named = i in person_blocks
        person_word = bool(_PERSON_WORDS.search(text)) or bool(_PERSONAL_STATE_RE.search(text))
        if not (named or person_word):
            continue
        nxt = doc.blocks[i + 1].text if i + 1 < len(doc.blocks) else ""
        for m in _HEALTH_RE.finditer(text):
            rest = text[m.end():]
            # Ved linjeskift i PDF kan temaordet («tracking») stå først i neste blokk.
            if _TOPIC_AFTER.match(rest if rest.strip() else nxt):
                continue
            if named:
                add(m.start(), m.end(), "sure", msg("helseopplysning om navngitt person"))
            else:
                add(m.start(), m.end(), "possible", msg("helseopplysning om person (uten navn)"))
    return out
