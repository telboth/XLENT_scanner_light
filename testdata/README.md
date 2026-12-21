# Syntetisk testsett – XLENT scanner light

Fem dokumenter med fasit for å måle navnedeteksjon og øvrige identifikatorer.
**Alt innhold er syntetisk.** Navn er vanlige navnekombinasjoner; fødselsnumre,
kontonumre, org.nr, personnummer og IBAN er generert med gyldige kontrollsifre
(kontonumre med fiktivt bankregister 9998). Kortnummeret er det kjente Visa-testnummeret,
og API-nøkkelen er oppdiktet (ingen kjent leverandørs format). E-postdomener bruker `.example`.
Ingen ekte kundedata skal inn her.

| Fil | Format | Språk | Hva den tester |
|---|---|---|---|
| 01_moetereferat_nb | docx | nb | Deltakertabell, topp-/bunntekst, signatur, «per time», «Liv og helse», feil fødselsnummer |
| 02_kundeliste | xlsx | nb | Navn i separate kolonner, «Etternavn, Fornavn», STORE BOKSTAVER, steder som ligner navn |
| 03_avtale_sv_en | pdf (tekstlag) | sv+en | Firmanavn som ligner personnavn, ikke-nordiske navn, titler; brukes også for PDF-sladding |
| 04_prosjektpresentasjon_da_nb | pptx | da+nb | Lysbilder, tekstbokser og talenotater, CPR, hemmelighet |
| 05_epost_traad_en_nb | eml | en+nb | Headere, signatur, sitert svar, passord i klartekst |

## Fasitformat (`fasit/*.json`, schema `xlent-light-fasit/1`)

- `findings`: forventede funn med `category`, `text`, minste antall forekomster `count`
  og `required` (false = «nice to have», telles separat).
- `must_not_flag`: tekst som ikke skal gi funn i kategorien `must_not_be`, med begrunnelse.
- Kategorier: `person_name`, `email`, `phone`, `fodselsnummer_no`, `personnummer_se`,
  `cpr_dk`, `bank_account_no`, `iban`, `org_nr_no`, `credit_card`, `secret`, `address`.

Matching skjer på tekst, ikke posisjon, fordi tekstuttrekk varierer mellom biblioteker.

## Verktøy (`tools/`)

```
python tools/lag_testsett.py <utmappe>      # regenererer dokumenter og fasit
python tools/verifiser_fasit.py testdata     # sjekker at fasittekstene faktisk finnes i dokumentene
uv run python tools/baseline.py testdata     # kjører v1.9.20 (fra xlent-scanner-repoet) mot fasit
```

## Baseline v1.9.20 (spaCy sm-modeller nb/sv/en), 2026-12-21

Påkrevde navn: **17 av 32** funnet. Øvrige identifikatorer: 40 av 43.
Se `baseline_v1.9.20.txt` for detaljer. Hovedsvakheter: navn i regnearkceller,
«Etternavn, Fornavn», STORE BOKSTAVER, navn i e-postheadere og flere vanlige
nordiske navn. Falske positive: «Johnson Controls» som person; feil fødselsnummer
flagges som «mulig personnummer (format)» (bevisst lav alvorlighet i v1.9.20, tvilstilfelle).
