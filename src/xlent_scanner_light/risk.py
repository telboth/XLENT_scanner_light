"""Risikonivå per funn og per fil: grønn, gul, rød eller svart.

Nivået sier hvor alvorlig det er å dele dokumentet med en AI-tjeneste uten sladding.
Det er en grov vurdering ut fra kategori, ikke en juridisk klassifisering.
"""
from __future__ import annotations

LEVELS = ("grønn", "gul", "rød", "svart")
_ORDER = {lvl: i for i, lvl in enumerate(LEVELS)}

# Kategori -> nivå for sikre funn. Mulige funn får ett nivå lavere, men aldri lavere enn gul.
SEVERITY = {
    "fodselsnummer_no": "svart",
    "personnummer_se": "svart",
    "cpr_dk": "svart",
    "bank_account_no": "svart",
    "credit_card": "svart",
    "secret": "svart",
    # Helseopplysninger er særlige kategorier (GDPR art. 9).
    "medical": "svart",
    "ethnicity": "svart",
    "religion": "svart",
    "political_opinion": "svart",
    "trade_union": "svart",
    "sexual_orientation": "svart",
    # Straffbare forhold har egne, strenge regler (GDPR art. 10).
    "criminal": "svart",
    "personnel": "rød",
    "iban": "rød",
    "blacklist": "rød",
    "confidential": "rød",
    "person_name": "gul",
    "email": "gul",
    "phone": "gul",
    "org_nr_no": "gul",
    "org_nr_se": "gul",
    "cvr_dk": "gul",
    # Firmanavn er som regel offentlige: vises, men hever ikke risikonivået.
    "company": "grønn",
    "address": "gul",
    "birth_date": "gul",
    "client": "gul",
    "rate": "gul",
    "amount": "gul",
    "unit_price": "gul",
    "margin": "gul",
    "salary": "gul",
    "url": "gul",
    "ip_address": "gul",
    "username": "gul",
    # Vises bare: hever ikke risikonivået.
    "education": "grønn",
    "server_name": "grønn",
    "file_path": "grønn",
}

SUMMARY = {
    "grønn": "Ingen sensitive funn",
    "gul": "Funn som bør vurderes",
    "rød": "Sensitive funn – ikke del uten sladding",
    "svart": "Kritisk sensitiv informasjon – ikke del",
}

ACTION = {
    "grønn": "Ingen funn. Les likevel gjennom dokumentet før deling; verktøyet finner ikke alt.",
    "gul": "Vurder å sladde navn og kontaktinformasjon før deling.",
    "rød": "Sladd dokumentet før det deles med en AI-tjeneste.",
    "svart": "Ikke del dokumentet. Sladd det, eller bruk bare godkjente, lokale verktøy.",
}


def severity(category: str, level: str = "sure") -> str:
    """Nivå for ett funn. Ukjent kategori regnes som gul."""
    sev = SEVERITY.get(category, "gul")
    if level != "sure" and sev in ("svart", "rød"):
        sev = LEVELS[_ORDER[sev] - 1]
    return sev


def overall(levels) -> str:
    """Høyeste nivå i en samling; grønn når den er tom."""
    return max(levels, key=_ORDER.__getitem__, default="grønn")


def order(level: str) -> int:
    return _ORDER.get(level, 0)
