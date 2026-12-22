"""Forklaringene i programmet, samlet på ett sted.

Bruk i web/index.html:
  <button type="button" class="tip" data-help="liste.deny" aria-label="Forklaring: Svarteliste">?</button>
  <button type="button" class="term" data-help="funn.email">E-post</button>      (ordet selv er knappen)
eller fra JavaScript: tip("liste.deny", "Svarteliste") og term("funn.email", "E-post").

Bobla vises med mus, tastatur (Tab, lukkes med Esc) og trykk. Den er et tillegg: noe brukeren må vite
for ikke å gjøre feil, skal stå synlig på siden. En tekst sier hva noe betyr for brukeren og når
det er nyttig, ikke det navnet allerede sier. Hold den under 300 tegn.

En ny funntype trenger en tekst i FINDINGS, og en ny gruppe i innstillingene en i GROUPS
(tests/test_helptexts.py sjekker at ingen mangler).
"""
from __future__ import annotations

# Per kategori (Finding.category).
FINDINGS = {
    "person_name": "Navn på en person. Programmet vurderer ordlister og ordene rundt, så uvanlige navn kan glippe og vanlige ord kan bli tatt med.",
    "email": "E-postadresser peker ofte rett på en person og arbeidsgiveren.",
    "phone": "Nordiske numre, og utenlandske med landkode. Numre fra andre land uten landkode kan legges inn som eget mønster.",
    "fodselsnummer_no": "Identifiserer én person entydig. «Mulig» betyr at formen stemmer, men ikke kontrollsifrene. Det kan være en skrivefeil.",
    "personnummer_se": "Identifiserer én person entydig. Kontrollsifferet er sjekket.",
    "cpr_dk": "Identifiserer én person entydig. Nyere CPR-numre har ikke alltid et gyldig kontrollsiffer, og blir da «mulig».",
    "bank_account_no": "Norsk kontonummer. Elleve siffer med gyldig kontrollsiffer kan i sjeldne tilfeller være et annet nummer.",
    "iban": "Internasjonalt kontonummer. Kontrollsifrene er sjekket.",
    "credit_card": "Kortnummer der kortserien og kontrollsifferet stemmer. Skal aldri deles.",
    "secret": "Passord, nøkler og andre tilgangskoder. Er en ekte nøkkel allerede delt, må den byttes ut. Sladding hjelper ikke da.",
    "org_nr_no": "Norsk organisasjonsnummer. Det er offentlig, men røper hvilken virksomhet dokumentet gjelder.",
    "org_nr_se": "Svensk organisasjonsnummer. Det er offentlig, men røper hvilken virksomhet dokumentet gjelder.",
    "cvr_dk": "Dansk virksomhetsnummer. Det er offentlig, men røper hvilken virksomhet dokumentet gjelder.",
    "address": "Gateadresse eller postboks. Uten postnummer og sted er funnet «mulig».",
    "birth_date": "En dato som er merket som fødselsdato. Sammen med navn peker den ofte ut én person. Andre datoer blir ikke funn.",
    "medical": "Diagnose, legemiddel, sykmelding og lignende knyttet til en person. Slike opplysninger har særskilt vern i personvernreglene.",
    "ethnicity": "Etnisk opprinnelse knyttet til en person. Slike opplysninger har særskilt vern i personvernreglene.",
    "religion": "Religion eller livssyn knyttet til en person, som «er muslim» eller «konverterte til katolisismen». Særlig kategori i personvernreglene. Religion som tema, som «kirken i sentrum», gir ikke funn.",
    "political_opinion": "Partimedlemskap eller stemmegivning knyttet til en person, som «stemte på Senterpartiet». Særlig kategori i personvernreglene. Partier i nyhetsstoff gir ikke funn.",
    "trade_union": "Fagforeningsmedlemskap knyttet til en person, som «medlem av Fagforbundet» eller «er fagorganisert». Særlig kategori i personvernreglene. Fagforeningen som tema gir ikke funn.",
    "sexual_orientation": "Seksuell orientering knyttet til en person, som «er lesbisk» eller «came out as gay». Særlig kategori i personvernreglene. Pride og LHBT som tema gir ikke funn.",
    "blacklist": "Står på svartelisten din. Fjern ordet der hvis det ikke lenger skal gi funn.",
    "client": "Står i kundelisten din. Fjern navnet der hvis det ikke lenger skal gi funn.",
    "confidential": "Dokumentet er merket som fortrolig eller internt. Merket sladdes ikke, for det er innholdet som er problemet. Sjekk om det kan deles i det hele tatt.",
    "company": "Navn med selskapsform, som AS eller Ltd. Firmanavn er som regel offentlige, så de vises uten å heve risikoen.",
    "rate": "Time- og dagspriser er ofte forretningshemmeligheter, både for oss og for kunden.",
    "amount": "Et beløp knyttet til et prosjekt eller budsjett. Vurder om tallet røper noe som ikke er offentlig.",
    "unit_price": "Pris per enhet. Avtalte priser er ofte forretningshemmeligheter.",
    "margin": "Margin eller rabatt. Røper som regel interne vilkår.",
    "salary": "Lønn. Er den knyttet til en person, er det en personopplysning.",
    "url": "Lenker kan røpe interne systemer, og noen gir direkte tilgang til et dokument. Slike lenker er «sikre» funn.",
    "ip_address": "En adresse i et datanettverk. Interne adresser sier noe om hvordan systemene er satt opp.",
    "custom": "Treff på et av dine egne mønstre. Du endrer dem under Innstillinger.",
}

# Per valgfri gruppe (settings.OPTIONAL_GROUPS).
GROUPS = {
    "confidential": "Finner merker som «Konfidensielt» og «Internal use only». La den stå på: et slikt merke betyr ofte at dokumentet ikke skal deles, uansett sladding.",
    "company": "Slå av hvis dokumentene er fulle av firmanavn og de er uten betydning. Kunder du vil passe på, finnes fortsatt hvis de står i kundelisten.",
    "address": "Slå av hvis du mest jobber med offentlige adresser, for eksempel butikker eller bygg.",
    "medical": "Finner helseord bare når de er knyttet til en person. Fagtekst om helse skal normalt ikke gi funn, så den kan som regel stå på.",
    "birth_date": "Finner bare datoer som er merket som fødselsdato, og gir derfor få falske treff.",
    "special": "Særlige personopplysninger (GDPR art. 9): etnisitet, religion, politisk syn, fagforening og legning. Krever særskilt grunnlag og bør nesten aldri deles med AI. Gir bare funn knyttet til en person eller i felt som «Religion:», ikke som tema.",
    "financial": "Finner priser, budsjetter, marginer og lønn. Slå av for dokumenter der tallene er offentlige, for eksempel årsrapporter.",
    "url": "Slå av hvis dokumentene har mange vanlige nettlenker, for eksempel kildelister.",
}

# Alt annet, gruppert etter hvor det brukes.
TOPICS: dict[str, str] = {}


def all_texts() -> dict[str, str]:
    """Alle tekster med nøkkelen siden bruker («funn.email», «gruppe.url», «liste.deny»)."""
    return {**{f"funn.{k}": v for k, v in FINDINGS.items()}, **{f"gruppe.{k}": v for k, v in GROUPS.items()}, **TOPICS}
