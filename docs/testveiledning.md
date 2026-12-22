# XLENT scanner light 0.2 – veiledning for testere

Takk for at du tester! XLENT scanner light finner sensitiv informasjon i dokumenter før
du deler dem med en AI-tjeneste, og kan lage en sladdet kopi. Denne testrunden handler
mest om **feiltreff**: ting programmet markerer som sensitive, men som ikke er det, og
ting det overser.

## Personvern

- Alt skjer på din maskin. Programmet sender ingenting på nett, har ingen telemetri og
  lagrer ikke dokumentene dine.
- Innstillinger og registrerte feiltreff ligger i `%APPDATA%\xlent-scanner-light\`.
- Originalfilene endres aldri. Sladding lager alltid en ny kopi.

## Installere

1. Kjør `XLENT-scanner-light-0.2.0-setup.exe` (du får filen av den som har gitt deg
   programmet). Den installerer bare for din bruker og krever ikke administratorrettigheter.
2. **Windows SmartScreen** viser trolig «Windows beskyttet PC-en din». Det skjer fordi
   testversjonen ikke er kodesignert ennå, ikke fordi noe er galt med filen. Velg
   **Mer informasjon** og så **Kjør likevel**. Får du ikke det valget (noen maskiner er
   låst), si fra.
3. Start **XLENT scanner light** fra Start-menyen.

Programmet bruker Microsoft Edge WebView2, som følger med Windows 10 og 11.

## Bruke programmet

- **Dokument:** slipp en fil i vinduet eller lim inn tekst. Funnene vises i en tabell med
  begrunnelse, og teksten vises med markeringer. «Sladd og lagre kopi» lager en sladdet kopi.
- **Mappe:** trykk «Velg mappe ...», og deretter «Skann mappe». Undermapper og ZIP-filer
  tas med. Hver fil får et risikonivå (grønn, gul, rød, svart). Du kan lagre en rapport
  (HTML, CSV eller JSON, med maskerte verdier) og sladde alle filene til en ny mappe.
- **Innstillinger:** hviteliste, svarteliste, kundeliste, egne mønstre og hvilke typer
  funn som er slått på.

Filtyper: Word (.docx), Excel (.xlsx), PowerPoint (.pptx), PDF, e-post (.eml), .txt, .md og .csv.

## Hva vi vil at du tester

1. Skann noen vanlige arbeidsdokumenter og en mappe du bruker til daglig.
2. Se over funnene. Mangler noe åpenbart? Er noe markert som ikke burde vært det?
3. Lag en sladdet kopi av et par dokumenter og åpne kopien. Ser den riktig ut?
4. Prøv både Word, Excel, PowerPoint og PDF hvis du har dem.

## Melde fra om feiltreff (uten å sende dokumenter)

**Noe er markert, men er ikke sensitivt:** trykk **«Ikke sensitivt»** ved funnet. Da
havner teksten i hvitelisten din, og programmet registrerer et feiltreff. Feiltreffet
lagres **uten selve teksten**: bare typen funn, begrunnelsen og formen på teksten
(«Kari Nordmann» lagres som «Aaaa Aaaaaaaa»).

Når du er ferdig: **Innstillinger → Feiltreff til utviklerne → Eksporter feiltreff ...**
og send filen. Åpne den gjerne først; den er vanlig tekst.

**Noe sensitivt ble ikke funnet:** send ikke dokumentet eller teksten. Beskriv heller
hva slags opplysning det var og hvor den sto, for eksempel «et dansk etternavn alene i
en tabellcelle» eller «et svensk personnummer med mellomrom».

**Annet:** krasj, treg skanning, rare meldinger eller ting som er vanskelige å forstå.
Skriv hva du gjorde og hva som skjedde. Ikke legg ved dokumentinnhold.

## Kjente begrensninger

- Skannede PDF-er uten tekstlag kan ikke leses (ingen OCR). De merkes «ikke kontrollert».
- I PDF-er blir sladdede linjer til et bilde av linjen; resten av siden er fortsatt tekst.
- Navn finnes best på norsk, svensk, dansk og engelsk.
- Adresser finnes ikke ennå.
- Programmet er ikke kodesignert, derav SmartScreen-advarselen.

## Avinstallere

**Innstillinger → Apper → Installerte apper → XLENT scanner light → Avinstaller.**
Vil du også fjerne innstillinger og feiltreff, slett mappen `%APPDATA%\xlent-scanner-light`.
