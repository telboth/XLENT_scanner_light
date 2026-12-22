# Redaction Scanner

Lett, lokal variant av XLENT Scanner, tidligere kalt XLENT scanner light. Pakken, kommandoene og
datamappen heter fortsatt `xlent-scanner-light`. Finner sensitiv informasjon (navn, fødselsnummer,
telefon, e-post, kontonummer, IBAN, hemmeligheter m.m.) i dokumenter før innhold deles
med nettbaserte AI-tjenester, og kan anonymisere dem.

**Status:** tidlig utvikling. Navn og mønstre (ID-numre, konto, kort, IBAN, e-post, telefon,
hemmeligheter) finnes, sammen med sladding, mappeskanning, rapporter og et programvindu med Windows-installer.

## Prinsipper

- All behandling skjer lokalt. Ingen telemetri eller sentral lagring, og dokumenter, funn og innstillinger
  sendes aldri ut. Eneste unntak er et oppslag i den offentlige releaselisten på GitHub for å se om det finnes
  en nyere versjon (høyst én gang i døgnet, uten noe om brukeren, kan slås av; se `update.py`).
- Lite og enkelt å installere: ingen Ollama, ingen spaCy, ingen Docling/torch, ingen OCR.
- PDF-er uten tekstlag rapporteres som «ikke kontrollert», ikke som rene.
- PDF-anonymisering beholder PDF-formatet (ekte sladding: teksten fjernes, ikke bare dekkes over).
- Navnedeteksjon: norsk, svensk, dansk og engelsk primært; tysk, fransk og spansk er «nice to have».
- Ingen ekte kundedata i tester, logger eller eksempler.

## Release

En release lages fra en tag `vX.Y.Z` på main (se `.github/workflows/windows.yml`), med notater fra
`docs/release/vX.Y.Z.md`. Programmet varsler om publiserte releaser (ikke utkast). Står
`<!-- redaction-scanner: important -->` i release-teksten, sier varselet at oppdateringen er viktig,
for alle som har en eldre versjon. Bruk det når en versjon retter en feil som kan la sensitiv
informasjon stå igjen.

## Lisens

Apache License 2.0, se [LICENSE](LICENSE). Alle avhengigheter har tillatende lisenser
(PDF håndteres med pypdfium2/PDFium, Apache-2.0/BSD-3). PyMuPDF brukes ikke, fordi
den er AGPL-lisensiert.

XLENT-navnet, logoen (`src/xlent_scanner_light/web/logo.svg`) og programikonet som er laget av den,
er varemerker og omfattes ikke av lisensen (se punkt 6 i lisensteksten). Bruk egen logo og eget ikon hvis du distribuerer en endret versjon.

## Ordlister

Navne- og stedslister ligger i `src/xlent_scanner_light/data/` og bygges fra offentlig
statistikk (SSB, CC BY 4.0, og SCB, CC0) med `uv run python tools/build_wordlists.py`.
Programmet går aldri på nett; listene sjekkes inn. Kilder, kreditering og kjente hull
står i [data/SOURCES.md](src/xlent_scanner_light/data/SOURCES.md). Håndkuraterte lister
(tvetydige navn, firma- og gateendelser, måneder, produkter) ligger i `data/lexicon.toml`.

## Installer (Windows)

Installeren bygges av GitHub Actions (`.github/workflows/windows.yml`) på hver pull request og
lastes opp til en release når en versjonstag (`v*`) pushes. Den installerer per bruker uten
administratorrettigheter, under `%LOCALAPPDATA%\Programs\Redaction Scanner`. Programmet bruker
Edge WebView2, som følger med Windows 10 og 11.

For testere: se [docs/testveiledning.md](docs/testveiledning.md) (installasjon, SmartScreen,
og hvordan man melder fra om feiltreff uten å sende dokumenttekst). En tag `v*` lager en
release som **utkast**; den blir offentlig først når noen publiserer den på GitHub.

Bygget sjekkes mot en størrelsesgrense (`tools/check_size.py`: installer høyst 60 MB, installert
mappe høyst 150 MB) og kjører en selvtest (`--selftest`) både før og etter installasjon.

Programvinduet kan også startes fra kildekoden:

```
uv sync --extra app
uv run xlent-scanner-light
```

## Kom i gang

Krever [uv](https://docs.astral.sh/uv/). Python 3.13 og 3.14 er testet.

```
git clone https://github.com/telboth/XLENT_scanner_light
cd XLENT_scanner_light
uv sync
uv run xlent-scanner-light-test
```

Den siste kommandoen starter en lokal testside i nettleseren der du kan lime inn tekst eller slippe en fil og se hvilke navn som blir funnet, og hvorfor.

**Windows og OneDrive:** Ligger mappen i en OneDrive-synket mappe (for eksempel under Dokumenter eller Skrivebord), kan uv feile med `os error 396` fordi OneDrive ikke tåler hardlenker. Prosjektet ber uv kopiere filer i stedet (`link-mode = "copy"` i `pyproject.toml`), men en eldre uv eller global innstilling kan overstyre det. Da hjelper det å slette `.venv` og kjøre `$env:UV_LINK_MODE="copy"; uv sync` i PowerShell, eller å legge repoet utenfor OneDrive, for eksempel i `C:\dev`.

## Mappeskanning og rapporter

I programmet (fanen «Mappe») eller fra kommandolinjen:

```
uv run xlent-scanner-light-scan MAPPE --rapport rapport.html --rapport funn.csv
uv run xlent-scanner-light-scan arkiv.zip --sladd-til sladdet
```

- Undermapper og ZIP-filer i mappen skannes også (`--ikke-rekursiv` slår av undermapper).
  ZIP-filer pakkes ut i en midlertidig mappe som slettes etterpå; stier som peker ut av
  arkivet avvises, og det er grenser for antall filer og størrelse.
- Hver fil får et risikonivå: grønn, gul, rød eller svart (`risk.py`). Fødselsnummer,
  personnummer, CPR, kontonummer, kortnummer og hemmeligheter gir svart; IBAN og
  svartelistetreff gir rød; navn, e-post, telefon og org.nr. gir gul. «Mulige» funn får ett
  nivå lavere.
- Rapporter i HTML, CSV (semikolon, åpnes riktig i Excel) og JSON. Funnverdiene maskeres
  som standard («K*** No******»); `--med-verdier` tar dem med. Full sti til mappen står ikke i rapporten.
- `--sladd-til MAPPE` lager sladdede kopier med samme mappestruktur. Originalene endres ikke.

## Skjult informasjon

Kopien skal være ren også der leseren ikke ser (`ooxml.py`, `pdfclean.py`). Skanningen leser de
samme stedene, og kontrollen etterpå går gjennom selve filen i tillegg til den vanlige lesingen.

| Behandling | Hva |
|---|---|
| Fjernes | Forfatter, firma, tittel og egendefinerte egenskaper, forfatter av kommentarer og endringer, lokale filstier, miniatyrbilde, skrivere, egendefinert XML, slettet tekst med sporing, fotograf og sted i JPEG/PNG, XMP, vedlegg og tidligere versjoner i PDF, tekniske hoder og vedlegg i e-post, innebygde filer som ikke kan leses |
| Sladdes som annen tekst | Kommentarer, fotnoter, tekstbokser, topp- og bunntekst, alternativ tekst, felt, skjulte ark, arkfaner, merknader, valglister, formler, pivotdata, eksterne koblinger, diagrammer med innebygd arbeidsbok, talenotater, skjulte lysbilder, maler, bokmerker, skjemafelt, HTML-delen av e-post, filnavn |
| Meldes | Bilder, lyd, video, makroer og andre data som ikke kan leses |

Følsomhetsetiketter fra Microsoft Purview beholdes, men ikke hvem som satte dem. Mål med
`uv run python tools/measure_hidden.py`, som åpner kopiene uten å bruke programmets egen lesing.

## Språk

Grensesnittet finnes på norsk (standard), svensk, dansk og engelsk, og velges øverst til høyre. Norsk
tekst er nøkkelen: skriv `msg("Fant {n} filer", n=3)` i Python og `T()`, `H()` eller `plural()` i
`web/index.html`, og legg oversettelsene i `src/xlent_scanner_light/lang/`. `uv run python
tools/i18n_tekster.py` viser hva som mangler, og `--regneark tekster.xlsx` lager en fil for
korrekturlesing. Språket endrer aldri hva som blir funnet. Merker i sladdede kopier og kodeord følger
språket; innstillinger, JSON-rapporter, logg og kommandolinje er like på alle språk. Navnet
Redaction Scanner oversettes ikke (`APP_NAME`).

## Høyreklikk og mappevakt

- Installeren legger «Skann med Redaction Scanner» i høyreklikkmenyen for støttede filtyper, ZIP og mapper
  (per bruker, kan velges bort, fjernes ved avinstallering). I Windows 11 ligger valget under «Vis
  flere alternativer»; den nye menyen krever en signert pakke. Er programmet åpent, brukes det
  vinduet (`instance.py`).
- Mappevakten (`watch.py`) skanner nye og endrede dokumenter i én mappe mens programmet kjører, og
  kan lage en sladdet kopi av hver fil. Den bruker bare standardbiblioteket, åpner ikke filer som
  bare ligger i skyen, og varsler uten filnavn eller funn. Oppsettet ligger i `mappevakt.json`, ikke
  i innstillingene som kan eksporteres.
- Ikonet ved klokken, varsler og start med Windows (`desktop.py`) finnes bare på Windows.

## Forretningsinformasjon

I tillegg til personopplysninger finner programmet (`business.py`):

- konfidensialitetsmarkører («Konfidensielt», «Strengt fortrolig», «Internal use only»,
  «Gradering: Intern»). Sikre i overskrift, topptekst eller på egen linje, ellers mulige.
  De påvirker risikonivået, men sladdes ikke.
- time- og dagspriser, prosjektsummer og budsjetter, enhetspriser, marginer og rabatter, og lønn.
  Det kreves et nøkkelord eller en enhet («Timepris:», «/time»), så vanlige tall blir ikke funn.
  Beløp med valuta uten nøkkelord («345 kr», «US$1000») er mulige funn.
- nettadresser og IP-adresser. Interne adresser og lenker med tilgangsnøkkel er sikre funn.
- kunder fra en lokal kundeliste og egne mønstre (regulære uttrykk) med valgfri alvorlighet.

- firmanavn med selskapsform («Fjordlys Konsult AS», «… AB», «… ApS», «… Ltd») og dansk CVR-nummer.
  Firmanavn er som regel offentlige: de vises som funn (grønt nivå), men sladdes bare når
  «Sladd firmanavn» er slått på.

## Til AI og tilbake

Fanen «Til AI og tilbake» (`pseudonym.py`) bytter ut funnene med koder før teksten limes inn i en
AI-tjeneste: «Kari Hansen» blir «Person 1», også når hun omtales som «Kari» eller «K. Hansen».
Når svaret limes inn, settes de ekte verdiene tilbake lokalt.

- Dette er **pseudonymisering, ikke anonymisering**. Sammenhengen kan fortsatt peke ut en person,
  og det programmet ikke finner, blir ikke byttet ut. Teksten er fortsatt personopplysninger.
- Koblingen mellom kode og verdi ligger bare i minnet. Den logges ikke, lagres ikke og er ikke med
  i rapporter eller eksport, og den forsvinner når programmet lukkes.
- Et fornavn eller etternavn alene knyttes til en person bare når nøyaktig én passer. Ellers får det sin egen kode.
- Kodene tåler genitiv («Person 1s»), uthevet skrift, store og små bokstaver og oversettelse til
  norsk, svensk, dansk eller engelsk («E-post 1» og «Email 1»). Ukjente og tvetydige koder vises, og settes ikke inn.
- Mulige funn byttes ut hvis de også sladdes, og firmanavn bare når «Sladd firmanavn» er på.
  Typer du vil beholde i teksten, for eksempel beløp, kan velges bort.

## Adresser og helseopplysninger

- Postadresser (`address.py`): gatenavn med husnummer er et mulig funn; med postnummer og sted
  (på samme eller neste linje) et sikkert. Postboks og engelske adresser («12 Mill Lane, Leeds LS1 4AB»)
  er med. Står adressen ved et firmanavn eller org.nr. og ingen person, meldes den som mulig firmaadresse.
- Helseopplysninger (`medical.py`, svart nivå): merkede felt («Diagnose:», «Legemiddel:», «Pasient-ID:»,
  ICD-10-koder, tabellkolonner med slike overskrifter) er sikre funn. Helseord («sykmeldt», «sjukskriven»,
  «maternity leave», «antibiotics», vanlige legemidler) teller bare når en person nevnes i samme avsnitt:
  med navn sikkert, med «pasienten», «den ansatte», «hun» eller første person («I», «my», «jeg») mulig. Helse som fagtema («kreftdiagnostikk», «cancer detection») er ikke funn.

- Fødselsdato (`personal.py`, gul): bare med ledetekst rett foran («født», «f.», «född», «born on»,
  «DOB», «Fødselsdato:») eller i en kolonne med slik overskrift. Datoer alene gir aldri funn.
- Etnisk opprinnelse (`personal.py`, svart): merket felt («Ethnic origin:») er sikkert; uttrykk som
  «av somalisk opprinnelse» eller «of Nigerian descent» er mulige og krever en person i samme setning.
  Nasjonalitet og språk i forretningstekst («norsk selskap», «French translations») gir ikke funn.

- Særlige personopplysninger (`special.py`, svart): religion eller livssyn, politisk oppfatning,
  fagforeningsmedlemskap og seksuell orientering, sammen med etnisitet i én gruppe. Merkede felt
  («Religion:», «Fackförbund:», «Sexual orientation:») er sikre. Ellers kreves en person i samme
  setning og et uttrykk som knytter personen til opplysningen («er muslim», «stemte på …»,
  «medlem av Fagforbundet», «er lesbisk»); det gir mulig funn. Religion, partier og fagforeninger
  som tema gir ikke funn, og «Kristen»/«Christian» som fornavn teller ikke.

Gruppene for markører, firmanavn, adresser, helseopplysninger, fødselsdato, særlige
personopplysninger, beløp og nettadresser kan slås av i innstillingene.

Reglene er bevisst strenge for å holde falske treff nede. Ord som programmet ikke finner selv
(firmanavn uten AS, interne prosjektnavn), legges i svartelisten: marker teksten i forhåndsvisningen
og velg «Legg i svartelisten», eller lim inn flere ord, ett per linje, under Innstillinger.

## Innstillinger

Hviteliste (tekst som aldri er funn), svarteliste (ord som alltid er sensitive), kundeliste,
egne mønstre, ignoreringsmønstre for mappeskanning og hvilke grupper som er slått på,
redigeres i fanen «Innstillinger». Knappen «Ikke sensitivt» ved et funn legger det i hvitelisten.

- **Lister fra fil** (`listimport.py`): de tre listene kan fylles fra Excel (.xlsx), CSV, Word (.docx) og tekst.
  Programmet foreslår riktig kolonne, slår sammen like oppføringer og holder korte og vanlige ord utenfor til
  brukeren krysser dem av. Ingenting legges til før det er bekreftet, og det som står i listen, beholdes.
  Kundenavn kan også legges inn uten selskapsform («Fjordlys Konsult» for «Fjordlys Konsult AS»).
- **Egne mønstre** har ferdige eksempler (`pattern_examples.py`) og et felt for å prøve dem før lagring. Et mønster får
  høyst 3 sekunder per dokument. Blir det stoppet, står det som en advarsel ved dokumentet.
- **Forklaringer** i hele programmet ligger i `helptexts.py`. En ny funntype eller gruppe må ha en tekst der.

Innstillingene kan eksporteres og importeres som JSON (legg til eller erstatt). De lagres bare lokalt, i `%APPDATA%\xlent-scanner-light\innstillinger.json`
(macOS: `~/Library/Application Support/xlent-scanner-light/`, Linux: `~/.config/xlent-scanner-light/`).

## Utvikling

```
uv sync
uv run pytest -q
uv run ruff check src tests tools
```

Testsettet er beskrevet i [testdata/README.md](testdata/README.md).
