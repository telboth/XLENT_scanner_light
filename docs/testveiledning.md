# Redaction Scanner 0.9 – veiledning for testere

Takk for at du tester! Redaction Scanner finner sensitiv informasjon i dokumenter før
du deler dem med en AI-tjeneste, og kan lage en sladdet kopi. Denne testrunden handler
mest om **feiltreff**: ting programmet markerer som sensitive, men som ikke er det, og
ting det overser.

## Personvern

- Alt skjer på din maskin. Dokumenter, funn og innstillinger sendes aldri noe sted, programmet
  har ingen telemetri og lagrer ikke dokumentene dine.
- Det eneste programmet selv sender ut, er et spørsmål til GitHub om det finnes en nyere versjon,
  høyst én gang i døgnet når det starter. Finnes det en, får du et varsel med lenke; ingenting
  lastes ned av seg selv. Slå det av under **Innstillinger** hvis du vil.
- Innstillinger og registrerte feiltreff ligger i `%APPDATA%\xlent-scanner-light\`.
- Originalfilene endres aldri. Sladding lager alltid en ny kopi.
- Bruker du mappevakten, lagres stien til mappen og navnene på filer som venter eller har fått
  en sladdet kopi, i samme mappe som innstillingene. Innhold og funn lagres ikke.

## Installere

1. Kjør `Redaction-Scanner-0.9.0-setup.exe` (du får filen av den som har gitt deg
   programmet). Den installerer bare for din bruker og krever ikke administratorrettigheter.
   Har du en eldre versjon fra før, også «XLENT scanner light», installerer du bare over:
   innstillinger og lister beholdes, og det gamle navnet forsvinner fra Start-menyen.
2. **Windows SmartScreen** viser trolig «Windows beskyttet PC-en din». Det skjer fordi
   testversjonen ikke er kodesignert ennå, ikke fordi noe er galt med filen. Velg
   **Mer informasjon** og så **Kjør likevel**. Får du ikke det valget (noen maskiner er
   låst), si fra.
3. Start **Redaction Scanner** fra Start-menyen.

Programmet bruker Microsoft Edge WebView2, som følger med Windows 10 og 11.

## Bruke programmet

- **Dokument:** slipp en fil i vinduet eller lim inn tekst. Øverst står konklusjonen og antall
  funn per type. Selve funnene ligger under **«Vis funn»**. Hvert funn har en avkrysning: det som
  er krysset av, sladdes når du trykker «Sladd og lagre kopi». Ta bort krysset for noe som skal stå
  (det gjelder samme tekst overalt i dokumentet, og bare denne kopien). «Velg: alle / ingen» og
  typene på samme linje krysser av mange på én gang. Firmanavn er ikke krysset av fra start.
  Etterpå står det hvor mange verdier som er latt stå med vilje.
- **Mappe:** trykk «Velg mappe ...», og deretter «Skann mappe». Undermapper og ZIP-filer
  tas med. Hver fil får et risikonivå (grønn, gul, rød, svart). Du kan lagre en rapport
  (HTML, CSV eller JSON, med maskerte verdier) og sladde alle filene. Fillisten ligger i
  lukkede grupper per risikonivå; filer som ikke kunne leses, vises alltid. Under «Sladd alle»
  vises fremdriften, og du kan avbryte (kopiene som er laget, er komplette). Kopiene legges som
  standard i undermappen **«redacted»** i mappen du skannet (for en ZIP-fil: en mappe ved siden
  av den). Du kan velge en annen mappe. Mappen lages først når kopiene lagres, eksisterende
  kopier overskrives aldri (nye får «(2)» i navnet), og en ny skanning av samme mappe hopper
  over «redacted».
- **Høyreklikk i Utforsker:** høyreklikk en fil eller mappe og velg **«Skann med Redaction Scanner»**. I
  Windows 11 ligger valget under **«Vis flere alternativer»** (eller Shift + F10). Én fil åpnes med
  forhåndsvisning; en mappe eller flere filer samtidig skannes sammen. For mer enn 15 filer: velg
  mappen i stedet.
- **Til AI og tilbake:** lim inn tekst, og navn og andre funn byttes ut med koder som
  «Person 1». Lim resultatet inn i AI-tjenesten, og lim svaret tilbake: de ekte verdiene settes
  inn igjen på din maskin. Koblingen finnes bare mens programmet er åpent.
- **Mappevakt:** velg en mappe, så skannes nye og endrede dokumenter der automatisk. Se under.
- **Språk:** norsk, svensk, dansk eller engelsk, valgt øverst til høyre. Funnene er de samme
  uansett språk. **Om programmet** ved siden av forteller hva programmet gjør og ikke gjør.
- **Innstillinger:** hviteliste, svarteliste, kundeliste, egne mønstre og hvilke typer
  funn som er slått på.

Filtyper: Word (.docx), Excel (.xlsx), PowerPoint (.pptx), PDF, e-post (.eml), .txt, .md og .csv.

## Mappevakten

- Den er av til du velger en mappe og slår den på. Dokumenter som allerede ligger i mappen, røres
  ikke før de endres; knappen «Skann også filene som ligger der fra før» tar dem med.
- Når vakten er på, skjuler krysset vinduet, og programmet ligger ved klokken. Høyreklikk ikonet
  for å avslutte. «Start programmet med Windows» er et eget valg.
- Varselet sier bare hvor mange dokumenter det gjelder og høyeste nivå, ikke filnavn eller funn.
  Som standard varsles det ved rødt og svart nivå. Alle resultater står i listen.
- **Sladdet kopi av hver fil** er av som standard. Kopiene havner i undermappen «redacted» eller en
  mappe du velger. Endres originalen, erstattes kopien. Filer som ikke kan leses eller sladdes, får
  ingen kopi. Har du rettet i en kopi selv, beholdes den, og en ny lages ved siden av.
- Filer som bare ligger i skyen (OneDrive), lastes ikke ned av vakten. De skannes når du åpner dem.

## Hva programmet finner

- **Personer:** navn, fødselsnummer og personnummer (NO/SV/DK), e-post, telefon (også
  nordamerikanske nummer) og fødselsdato når «født», «f.», «born» eller «DOB» står foran.
  Et fornavn alene regnes med når det står rett etter et slektsord («min sønn Jonas»).
- **Helse (svart nivå):** merkede felt som «Diagnose:» og «Legemiddel:», og helseord og
  legemidler når en person nevnes i samme avsnitt (også «jeg» og «I»).
- **Særlige personopplysninger (svart nivå):** etnisk opprinnelse, religion, politisk
  oppfatning, fagforeningsmedlemskap og seksuell orientering, når de er knyttet til en person
  («Kari er muslim», «han stemte på …», «medlem av Fagforbundet») eller står i et merket felt
  («Religion:»). Religion, partier og fagforeninger som tema gir ikke funn. Hold musen over
  spørsmålstegnet i Innstillinger for en forklaring.
- **Straffbare forhold (svart nivå):** dom, siktelse, anmeldelse eller arrestasjon knyttet til
  en person («dømt for underslag», «was convicted of fraud»). Ord som «dom» og «anmeldelse»
  alene, og nyheter om rettssaker, gir ikke funn.
- **Lønn og personalsaker (rødt nivå):** advarsel, oppsigelse og avskjed knyttet til en person
  («fikk en skriftlig advarsel», «ble oppsagt»), og lønn etter «tjener» eller «earns».
- **Utdanning:** studiested og grad knyttet til en person («studerte ved Universitetet i Bergen»,
  «har en mastergrad»). Vises, men er ikke krysset av: du velger selv om det skal sladdes.
- **IT-opplysninger:** brukernavn i logger og feilmeldinger («user=…», «Brukernavn:», C:\Users\navn)
  er krysset av. Interne servernavn og filstier vises bare.
- **Adresser:** gate med husnummer, postnummer og sted, postboks, og gate uten nummer når
  det står «bor i» foran og et kjent sted etter. Firmaadresser meldes som «mulig».
- **Virksomheter:** firmanavn med AS, AB, ApS, Ltd o.l. og org.nr./CVR. Firmanavn vises,
  men sladdes ikke med mindre du slår det på under Innstillinger.
- **Økonomi og annet:** konto (også skrevet 1234.5678.903), IBAN, kort, priser, beløp med valuta, lønn,
  konfidensialitetsmarkører, nettadresser og hemmeligheter (nøkler, passord).

Reglene er med vilje strenge, så programmet heller overser et vanskelig tilfelle enn å
markere mye som ikke er sensitivt.

## Svartelisten: når noe ikke blir funnet

Programmet kan ikke vite at et firmanavn uten «AS» eller et internt prosjektnavn er
sensitivt. Slike ord legger du i svartelisten:

- **Raskest:** marker ordet i dokumentvisningen under funnene og trykk
  **«Legg «…» i svartelisten»**. Analyser på nytt, så er det med.
- **Mange på én gang:** **Innstillinger → Svarteliste**, lim inn ett ord per linje og lagre.
- **Kunder:** navn på kunder legges i **Kundelisten** på samme måte.
- **Fra Excel, CSV eller Word:** velg **Hent fra fil ...** over listen, eller slipp filen på den. Du velger kolonne og
  ser hva som ble funnet, før du legger til.
- **Numre med fast form:** under **Egne mønstre** kan du sette inn et ferdig eksempel, som et britisk telefonnummer,
  og prøve det på en tekst før du lagrer.
- **Lurer du på hva noe betyr:** pek på **?** eller et ord med prikket strek, eller gå til det med Tab.
- **Dele med kolleger:** **Innstillinger → Eksporter og importer → Eksporter ...** gir en fil
  kolleger kan hente inn med **Importer ...** (velg «Legg til i det jeg har» for å beholde
  sine egne lister). Filen inneholder listene dine i klartekst, så del den bare internt.

## Hva vi vil at du tester

1. Skann noen vanlige arbeidsdokumenter og en mappe du bruker til daglig.
2. Se over funnene. Mangler noe åpenbart? Er noe markert som ikke burde vært det?
3. Lag en sladdet kopi av et par dokumenter og åpne kopien. Ser den riktig ut? Sjekk også
   lenker, beløp som «100kr» og navn i genitiv («Karis»).
4. Skann en mappe og trykk «Sladd alle». Havner kopiene i «redacted»? Skann mappen igjen og se
   at kopiene ikke tas med.
5. Prøv «Til AI og tilbake» med en tekst og et svar du lager selv.
6. Ta bort krysset for et par funn i et dokument, lag en kopi og se at nettopp de står igjen.
7. Bytt språk og se at alt er forståelig. Meld fra om rare oversettelser.
8. Prøv de nye typene: et personalnotat, en CV og en logg eller feilmelding. Blir noe vanlig
   tekst markert som dom, advarsel, utdanning eller brukernavn, si fra.
9. Prøv både Word, Excel, PowerPoint og PDF hvis du har dem, og åpne de sladdede kopiene i
   Word, Excel og PowerPoint. Kommer det en feilmelding eller et «reparer»-spørsmål, si fra.

## Melde fra om feiltreff (uten å sende dokumenter)

**Noe er markert, men er ikke sensitivt:** trykk **«Ikke sensitivt»** ved funnet. Da
havner teksten i hvitelisten din, og programmet registrerer et feiltreff. Feiltreffet
lagres **uten selve teksten**: bare typen funn, begrunnelsen og formen på teksten
(«Kari Nordmann» lagres som «Aaaa Aaaaaaaa»).

Når du er ferdig: **Innstillinger → Feiltreff til utviklerne → Eksporter feiltreff ...**
og send filen. Åpne den gjerne først; den er vanlig tekst.

**Noe sensitivt ble ikke funnet:** legg det i svartelisten (se over), og si fra hvis det
er en type opplysning programmet burde funnet selv. Send ikke dokumentet eller teksten. Beskriv heller
hva slags opplysning det var og hvor den sto, for eksempel «et dansk etternavn alene i
en tabellcelle» eller «et svensk personnummer med mellomrom».

**Annet:** krasj, treg skanning, rare meldinger eller ting som er vanskelige å forstå.
Skriv hva du gjorde og hva som skjedde. Ikke legg ved dokumentinnhold.

## Kjente begrensninger

- Skannede PDF-er uten tekstlag kan ikke leses (ingen OCR). De merkes «ikke kontrollert».
- I PDF-er blir sladdede linjer til et bilde av linjen; resten av siden er fortsatt tekst. Ligger teksten
  over et bilde (skannet side med tekstgjenkjenning), blir hele siden et bilde.
- Tekst i bilder og skjermbilder leses ikke. Programmet sier fra hvor mange bilder filen har.
- I kopien er forfatter, firma og andre egenskaper, slettet tekst med sporing og innebygde filer som
  ikke kan leses, fjernet. Kommentarer er med, men sladdet og uten navn på den som skrev dem.
- Tall som er regnet ut fra et sladdet beløp (en sum, for eksempel), sladdes ikke av seg selv.
- Navn finnes best på norsk, svensk, dansk og engelsk. Fornavn alene uten slektsord, og
  fornavn som også er stedsnavn (som Sander), blir ofte ikke funnet.
- Firmanavn uten selskapsform finnes ikke: bruk svartelisten eller kundelisten.
- Danske steder mangler i stedslisten, så «bor på Lindevej i Odense» blir ikke funnet.
- Amerikanske personnummer (SSN) og andre lands ID-numre finnes ikke.
- Kontonummer i uvanlige formater (for eksempel 1234 5678 910) finnes ikke.
- Programmet er ikke kodesignert, derav SmartScreen-advarselen.

## Avinstallere

**Innstillinger → Apper → Installerte apper → Redaction Scanner → Avinstaller.**
Vil du også fjerne innstillinger og feiltreff, slett mappen `%APPDATA%\xlent-scanner-light`.
