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

from xlent_scanner_light.i18n import msg

# Per kategori (Finding.category).
FINDINGS = {
    "person_name": "Navn på en person. Programmet vurderer ordlister og ordene rundt, så uvanlige navn kan glippe og vanlige ord kan bli tatt med.",
    "email": "E-postadresser peker ofte rett på en person og arbeidsgiveren.",
    "phone": "Nordiske numre, og utenlandske med landkode. Numre fra andre land uten landkode kan legges inn som eget mønster.",
    "fodselsnummer_no": "Identifiserer én person entydig. «Mulig» betyr at formen stemmer, men ikke kontrollsifrene. Det kan være en skrivefeil.",
    "personnummer_se": "Identifiserer én person entydig. Kontrollsifferet er sjekket.",
    "cpr_dk": "Identifiserer én person entydig. Nyere CPR-numre har ikke alltid et gyldig kontrollsiffer, og blir da «mulig».",
    "bank_account_no": "Norsk kontonummer, også skrevet 1234.5678.903. Elleve siffer med gyldig kontrollsiffer kan i sjeldne tilfeller være et annet nummer, og uten «konto» foran blir en uvanlig gruppering bare «mulig».",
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
    "education": "Studiested eller grad knyttet til en person, som «studerte ved Universitetet i Bergen» eller «har en mastergrad». Kan gjøre det lettere å se hvem det gjelder. Vises, men er ikke krysset av fra start.",
    "criminal": "Dom, siktelse, anmeldelse eller arrestasjon knyttet til en person. Personvernreglene har egne, strenge regler for dette. Ord som «dom» og «anmeldelse» alene gir ikke funn.",
    "personnel": "Advarsel, oppsigelse, avskjed eller annen personalsak knyttet til en person. «Advarsel:» på et skilt og oppsigelse av en avtale gir ikke funn.",
    "username": "Brukernavn fra logger og feilmeldinger, for eksempel etter «user=» eller i C:\\Users\\navn. Brukernavn peker ofte rett på en person.",
    "server_name": "Navn på en intern server. Røper hvordan systemene er satt opp, men er sjelden personopplysninger. Vises, men er ikke krysset av fra start.",
    "file_path": "En filsti. Mappe- og filnavn kan røpe mye, men er sjelden sensitive alene. Vises, men er ikke krysset av fra start. Står det et brukernavn i stien, vises det som eget funn.",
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
    "criminal": "Finner dommer, siktelser og anmeldelser bare når de er knyttet til en person. Nyheter om rettssaker gir ikke funn. La den stå på.",
    "hr": "Finner advarsler, oppsigelser og lønn knyttet til en person, som «Kari tjener 720 000». Lønnsstatistikk og stillingsannonser gir ikke funn.",
    "education": "Finner studiested og grad knyttet til en person. Funnene vises, men er ikke krysset av, så du velger selv om de skal sladdes.",
    "it": "Finner brukernavn, interne servernavn og filstier i logger og feilmeldinger. Brukernavn er krysset av fra start; servernavn og filstier vises bare. IP-adresser styres av «Nettadresser og IP-adresser».",
    "financial": "Finner priser, budsjetter, marginer og lønn. Slå av for dokumenter der tallene er offentlige, for eksempel årsrapporter.",
    "url": "Slå av hvis dokumentene har mange vanlige nettlenker, for eksempel kildelister.",
}

# Alt annet, gruppert etter hvor det brukes.
TOPICS = {
    # Risikonivå
    "risiko.grønn": "Programmet fant ingenting som må sladdes. Det finner ikke alt, så les gjennom selv før du deler.",
    "risiko.gul": "Navn, kontaktinformasjon, priser og lignende. Ofte greit å dele når det er sladdet. Vurder også om sammenhengen røper hvem det gjelder.",
    "risiko.rød": "Noe som er merket fortrolig, står på svartelisten eller kan misbrukes. Sladd før du deler.",
    "risiko.svart": "Fødselsnummer, kontonummer, passord, helseopplysninger eller lignende. Del ikke dokumentet slik det er.",
    "risiko.om": "Hver fil får nivået til det mest alvorlige funnet: grønn, gul, rød eller svart. Nivået er en grov veiledning, ikke en juridisk vurdering.",
    # Sikker og mulig
    "nivå.sikker": "Programmet har god grunn til å tro at dette er riktig, for eksempel et gyldig kontrollsiffer eller et navn i tydelig sammenheng. Et tall i parentes er poengene bak vurderingen.",
    "nivå.mulig": "Ligner på et funn, men noe mangler for å være sikker. Se på disse selv. Mulige funn sladdes også, hvis du ikke har slått det av. Et tall i parentes er poengene bak vurderingen.",
    # Dokument
    "dok.ikke_sensitivt": "Bruk den når funnet er feil eller uproblematisk. Teksten legges i hvitelisten og gir ikke funn igjen, i noe dokument. Du kan angre ved å fjerne den fra hvitelisten under Innstillinger.",
    "dok.velg": "Ta bort krysset for funn som skal stå i kopien, for eksempel et navn som skal være med. Valget gjelder bare denne kopien og hver verdi overalt i dokumentet. «Ikke sensitivt» husker derimot teksten for alle dokumenter.",
    "dok.svarteliste": "Bruk den når programmet har oversett noe. Ordet blir funnet og sladdet i alle dokumenter fra nå av.",
    "dok.sladd": "Lager en ny fil i samme format der funnene er byttet ut med merker som [NAVN]. Originalen er urørt. Passer når andre skal ha dokumentet, og du ikke trenger de ekte verdiene tilbake.",
    "dok.ai": "Bytter funnene ut med koder som «Person 1» i stedet for å fjerne dem. Passer når du vil ha hjelp av AI med teksten og få de ekte navnene tilbake i svaret.",
    # Mappe
    "mappe.zip": "Filene pakkes ut midlertidig på denne maskinen mens de skannes, og slettes ved neste skanning eller når programmet lukkes.",
    "mappe.rapport": "HTML er lettest å lese. CSV åpnes i Excel. JSON er for andre programmer.",
    "mappe.verdier": "Uten dette er funnene maskert, som «K*** No******», og rapporten kan deles med flere. Med dette inneholder rapporten selv de sensitive opplysningene.",
    "mappe.sladd_alle": "Lager en sladdet kopi av hver fil i resultatet, i mappen til venstre. Mappen lages ved behov, og hverken originaler eller tidligere kopier overskrives. Filer som ikke kan sladdes helt, får ingen kopi og blir listet opp.",
    # Mappevakt
    "vakt.om": "Nyttig for en mappe der det stadig kommer nye dokumenter, for eksempel nedlastinger eller en prosjektmappe. For en engangssjekk er fanen Mappe enklere.",
    "vakt.varsle": "Velg det laveste nivået du vil bli forstyrret for. Alle dokumenter vises i listen uansett. Varselet viser aldri filnavnet.",
    "vakt.kopi": "Da ligger det alltid en sladdet utgave klar. Den er laget uten at noen har sett på den, så les gjennom før du deler.",
    "vakt.autostart": "Uten dette følger vakten bare med etter at du selv har åpnet programmet.",
    # Til AI og tilbake
    "ai.koder": "Samme person får samme kode gjennom hele teksten, så AI-tjenesten kan følge sammenhengen. Dette skjuler navn, men gjør ikke teksten anonym.",
    "ai.tilbake": "Kodene kjennes igjen også om AI-tjenesten har oversatt eller bøyd dem. Koder programmet ikke kjenner, blir stående og markert, så du ser hva som må rettes.",
    "ai.tøm": "Tøm når du går over til en ny sak, så personer fra ulike saker ikke blandes. Etterpå kan ikke gamle svar settes tilbake.",
    # Lister og innstillinger
    "liste.allow": "Bruk den når programmet stadig tar feil av det samme, for eksempel et produktnavn som ligner et personnavn. Teksten må være lik hele funnet. Den slår også av ekte funn med samme tekst.",
    "liste.deny": "Bruk den for ord bare dere vet er sensitive, som kodenavn på prosjekter. Gir rødt nivå og sladdes alltid. Unngå korte og vanlige ord, for de gir treff overalt.",
    "liste.clients": "Bruk den for kundenavn som skrives uten AS eller lignende, for dem finner ikke programmet selv. Gir gult nivå, mot rødt for svartelisten.",
    "liste.ignore": "Bruk den for filer det er bortkastet å skanne, som arkiver og maler. Filer som hoppes over, er ikke kontrollert. De står i listen over hoppede filer etter skanningen.",
    "mønster.om": "Et mønster beskriver formen på noe, for eksempel «PRJ- og fire siffer», og finner alle slike uten at du lister dem opp. Har du en ferdig liste med ord, er svartelisten enklere.",
    "mønster.prøv": "Ta med både tekst som skal gi treff, og vanlige tall og ord som ikke skal det. Da ser du om mønsteret er for vidt før det gir falske treff i dokumentene dine.",
    "valg.mulige": "La den stå på hvis det er verst at noe slipper gjennom. Slå den av hvis det sladdes for mye. Da bør du lese ekstra nøye gjennom kopien.",
    "valg.firma": "Slå på når det er hemmelig hvem dere jobber med. Kunder i kundelisten og ord på svartelisten sladdes uansett.",
    "valg.oppdatering": "Spør GitHub om det finnes en nyere versjon, høyst én gang i døgnet. Ingenting om deg eller dokumentene sendes med, og ingenting lastes ned av seg selv: du får et varsel med lenke. Slå av hvis du ikke vil at programmet skal koble seg til internett.",
    "valg.feiltreff": "Gjør at reglene kan bli bedre uten at noen ser dokumentene dine. Ingenting sendes av seg selv.",
    "valg.eksport": "Filen inneholder alle listene dine, også kundelisten. Del den bare med noen som kan se kundene.",
    "valg.import": "«Legg til» beholder listene du har. «Erstatt alt» sletter dem, så eksporter først hvis du er i tvil.",
}


def all_texts() -> dict[str, str]:
    """Alle tekster med nøkkelen siden bruker («funn.email», «gruppe.url», «liste.deny»)."""
    texts = {**{f"funn.{k}": v for k, v in FINDINGS.items()}, **{f"gruppe.{k}": v for k, v in GROUPS.items()}, **TOPICS}
    return {k: msg(v) for k, v in texts.items()}
