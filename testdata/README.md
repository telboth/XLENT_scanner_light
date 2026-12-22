# Syntetisk testsett – XLENT scanner light

Dokumenter med fasit for å måle navnedeteksjon og øvrige identifikatorer.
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
| 06_cv_data_nb | docx | nb | CV med mange fagbegreper (Delta Lake, Random Forest), versaloverskrifter, titler foran navn |
| 07_cv_ml_en | pdf | en | CV med ML-begreper, «Chief Data Officer Daniel …», fornavn som er ord (Will) |
| 08_arkitekturnotat_nb | docx | nb | Teknisk notat med få navn, «DEN VIKTIGE KONSEKVENSEN», ansvarlig-kolonne |
| 09_konsultprofil_sv | docx | sv | Svensk profil, regioner (Västra Götaland), Sol som fornavn |
| 10_projektstatus_da | pptx | da | Talenotater, roller med kolon, danske regioner |
| 11_fagartikkel_en | md | en | Forfattere, referanser, metoder oppkalt etter steder/personer |
| 12_ressursplan | xlsx | nb | Navn i konsulentkolonne, teknologier og steder i andre kolonner |
| 13_cv_holdout_sv_en | docx | sv+en | **Holdout** |
| 14_epost_holdout_nb_en | eml | en+nb | **Holdout** |
| 15_workshop_holdout_da_nb | pdf | da+nb | **Holdout** |
| 16_hr_sykefravaer_nb | docx | nb | Sykefravær, merkede helsefelt, privat- og firmaadresse |
| 17_cv_health_tech_en | pdf | en | Helse som fagtema i CV, én egen helseopplysning |
| 18_epost_sjukskrivning_sv | eml | sv | Sjukskrivning, läkemedel, firmaadresse |
| 19_projektstatus_da | txt | da | ApS, A/S, CVR, adresser med etasje |
| 20_leverandorliste | xlsx | nb | Leverandører med adresser, fravær med diagnosekolonne |
| 21_fagnotat_helse_nb | md | nb | Bare negative: helse-IT som tema |
| 22_email_sick_leave_en | eml | en | Sick leave, PO Box, helseord som produkt |
| 23_presentasjon_nb | pptx | nb | Firma, møteadresse, graviditet |
| 24_medarbeidersamtale_nb | docx | nb | **Holdout** (firma, adresser, helse) |
| 25_intyg_sv | pdf | sv | **Holdout** |
| 26_relocation_en | docx | en | **Holdout** |
| 27_mail_indlagt_da | eml | da | **Holdout** |
| 28_about_me_en | txt | en | Fornavn alene med slektsord, bosted uten husnummer |
| 29_om_familien_nb | docx | nb | Barn, ektefelle og søsken med fornavn |
| 30_release_notes_en | md | en | Bare negative: «child process», «sister team», «lives in» om ting |
| 31_epost_familj_sv | eml | sv | **Holdout** |
| 32_familie_da | txt | da | **Holdout** |

| 53–57 skjult_* | docx, xlsx, pptx, pdf, eml | nb | Skjult informasjon: ett eget navn på hvert sted |

## Justering og holdout

Feltet `split` i fasit er `tune` (01–12, standard) eller `holdout` (13–15). Vekter og
lister justeres bare mot `tune`. Holdout-dokumentene ble skrevet og målt før justeringen
i milepæl 5 startet, og brukes bare til måling (`uv run python tools/measure_names.py --holdout`).
Endres et holdout-dokument etter at det er sett i justeringen, må det erstattes av et nytt.
Dokument 06–15 lages med `tools/lag_testsett_m5.py`.

Dokument 16–27 tester firma, adresser og helseopplysninger og lages med
`tools/lag_testsett_m6.py` (holdout 24–27). Fasit har feltet `complete`: alle funn i de
kategoriene som ikke står i fasit, telles som falske treff. Mål med
`uv run python tools/measure_categories.py [--holdout]`.

Dokument 28–32 lages med `tools/lag_testsett_m7.py` (holdout 31–32). Firmanavn uten
selskapsform er valgfrie der: de skal legges i kundelisten eller svartelisten. Poster med
`known_gap` er kjente hull som telles som bom, men hoppes over i sladdetesten.

Dokument 39–44 lages med `tools/lag_testsett_m9.py` (holdout 42–44) og tester navn i genitiv:
norsk, svensk og dansk -s, engelsk 's og apostrof etter s. 41 og 44 er bare negative. Fasit har navnet uten genitivs-s.

Dokument 45–52 lages med `tools/lag_testsett_m10.py` (holdout 50–52) og tester særlige
personopplysninger: religion, politisk oppfatning, fagforening og seksuell orientering, på
nb/sv/da/en. 49 er bare negativ (nyhetsstoff). Fellene er «Kristen»/«Christian» som fornavn,
«tro/tror», religion, partier og fagforeninger som tema, og Pride/LHBT. Første måling (22.12),
før justering: tune 13 av 13 uten falske treff; holdout 10 av 11 og ett mulig falskt treff
(«messe» i «går i messe hver søndag», i tillegg til «katolikk» i samme setning).

Dokument 53–57 lages med `tools/lag_testsett_m11.py` og måles med `tools/measure_hidden.py`.
Fasit har to ekstra felt: `hidden` (skal finnes og sladdes) og `raw_absent` (fjernes uten å være funn).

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
