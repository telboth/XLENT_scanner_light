# Kodesignering av Windows-installeren

Uten signatur viser Windows SmartScreen en advarsel («Windows beskyttet PCen din»), og noen
virksomheter blokkerer usignerte programmer helt. Bygget i `.github/workflows/windows.yml`
signerer automatisk med **Azure Artifact Signing** (tidligere Trusted Signing) når oppsettet
under er gjort. Til da bygges installeren usignert, som før.

## Hva signeres

1. `XLENT scanner light.exe` etter PyInstaller-bygget.
2. Installeren `XLENT-scanner-light-<versjon>-setup.exe` etter Inno Setup.

Begge får tidsstempel (RFC 3161), slik at signaturen er gyldig også etter at sertifikatet
er utløpt. Bygget kontrollerer at signaturene er gyldige før installeren lastes opp.
Signering skjer på versjonstagger og manuelle kjøringer, ikke på pull requests
(med mindre `ARTIFACT_SIGNING_ON_PR=true`).

## Oppsett (én gang, i XLENTs Azure-tenant)

1. **Artifact Signing-konto:** Opprett en konto i Azure-portalen (ressurstype
   «Artifact Signing Account»). Noter endepunktet for regionen, for eksempel
   `https://neu.codesigning.azure.net/` for North Europe.
2. **Identitetsvalidering:** Start en «Public Trust»-validering for XLENT som organisasjon.
   Juridisk navn må stemme med Brønnøysundregistrene, og e-postadressene må være på
   XLENTs eget domene. Valideringen tar normalt noen virkedager.
3. **Sertifikatprofil:** Opprett en profil av typen «Public Trust» knyttet til valideringen.
4. **Innlogging fra GitHub (OIDC, ingen hemmelige passord):** Opprett en app-registrering i
   Entra ID med en føderert legitimasjon for repoet `telboth/XLENT_scanner_light`
   (entitet: tag eller miljø etter ønske). Gi den rollen
   **Artifact Signing Certificate Profile Signer** på sertifikatprofilen.
5. **GitHub-hemmeligheter** (Settings > Secrets and variables > Actions > Secrets):
   `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`.
6. **GitHub-variabler** (samme sted, fanen Variables):
   `ARTIFACT_SIGNING_ENDPOINT`, `ARTIFACT_SIGNING_ACCOUNT`, `ARTIFACT_SIGNING_PROFILE`.
   Valgfritt: `ARTIFACT_SIGNING_ON_PR=true` for å signere også på pull requests.

Kjør deretter arbeidsflyten «windows» manuelt (Actions > windows > Run workflow) og sjekk
steget «Kontroller signaturer».

## SmartScreen etter signering

Siden 2024 gir verken EV-sertifikater eller Artifact Signing umiddelbar tillit i SmartScreen.
Omdømmet bygges opp etter hvert som signerte filer lastes ned. Fordi alle versjoner signeres
med samme identitet (XLENT), arver nye versjoner omdømmet. De første nedlastingene kan derfor
fortsatt gi en advarsel, men den viser «Utgiver: XLENT» i stedet for «Ukjent utgiver».

Internt i XLENT kan IT i tillegg tillate programmet via Intune eller gruppepolicy.
