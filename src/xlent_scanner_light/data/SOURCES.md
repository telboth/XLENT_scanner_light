# Kilder for ordlistene

Bygget 2026-12-21 med `tools/build_wordlists.py`. Filen `wordlists.tsv.gz` er avledet
(normalisert, slått sammen og gruppert i frekvensklasser) fra kildene under.

| Innhold | Kilde | Lisens | Rader brukt |
| --- | --- | --- | --- |
| Norske fornavn (minst 200 bærere, 2025) | Statistisk sentralbyrå (SSB), tabell 10501, https://www.ssb.no | CC BY 4.0 | 2079 |
| Norske etternavn (minst 200 bærere, 2025) | SSB, tabell 12891 | CC BY 4.0 | 3620 |
| Norske kommuner og tettsteder | SSB KLASS, klassifikasjon 131 og 110 | CC BY 4.0 | 1415 |
| Svenske tilltalsnamn (minst 10 bærere, 2020) | Statistiska centralbyrån (SCB), BE0001TNamn10 | CC0 | 26671 |
| Svenske förnamn (minst 10 bærere, 2020) | SCB, BE0001FNamn10 | CC0 | 36803 |
| Svenske efternamn (minst 10 bærere, 2020) | SCB, BE0001ENamn10 | CC0 | 96205 |
| Svenske kommuner | SCB, BE0101A regioner | CC0 | 290 |
| Danske fornavn (topp 50 piger og topp 50 drenge blant nyfødte) | Danmarks Statistik, «Navne til nyfødte», https://www.dst.dk/da/Statistik/emner/borgere/navne/navne-til-nyfoedte. Ligger i `names_dk.tsv` og leses ved oppstart | Fri gjenbruk med kildeangivelse (Danmarks Statistiks vilkår) | 100 |
| Amerikanske fornavn (minst 100 fødte 1950–2025) | US Social Security Administration, national baby names (names.zip) | Offentlig eie (US Government work) | 37865 |

SSB-data: Inneholder data under Norsk lisens for offentlige data / CC BY 4.0 fra
Statistisk sentralbyrå (https://www.ssb.no). Lisens: https://creativecommons.org/licenses/by/4.0/.
Dataene er endret: normalisert til små bokstaver og gruppert i frekvensklasser.
SSB står ikke bak dette prosjektet.

SCB-data: Källa: SCB (CC0).

## Kjente hull

- Danske navn: bare de 100 vanligste navnene til nyfødte er med. Eldre danske fornavn
  og danske etternavn dekkes bare delvis, gjennom de norske og svenske listene og
  danske etternavnsendelser (-strup, -bjerg, -kjær osv.) i `names.py`.
- Engelske etternavn: US Census 2010-listen mangler. Census avviser automatiske
  nedlastinger, og den manuelle nedlastingen ga også en feilside. Mange engelske
  etternavn finnes i SCBs lister. SSA-fornavn må lastes ned manuelt og gis med --ssa-zip.
- Danske stedsnavn: Dataforsyningen krever innlogging.
