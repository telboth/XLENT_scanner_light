# XLENT scanner light

Lett, lokal variant av XLENT Scanner. Finner sensitiv informasjon (navn, fødselsnummer,
telefon, e-post, kontonummer, IBAN, hemmeligheter m.m.) i dokumenter før innhold deles
med nettbaserte AI-tjenester, og kan anonymisere dem.

**Status:** tidlig utvikling. Testsett, fasit, måleverktøy og ordlister finnes; detektorene kommer.

## Prinsipper

- All behandling skjer lokalt. Ingen telemetri, sentral lagring eller nettverksoverføring.
- Lite og enkelt å installere: ingen Ollama, ingen spaCy, ingen Docling/torch, ingen OCR.
- PDF-er uten tekstlag rapporteres som «ikke kontrollert», ikke som rene.
- PDF-anonymisering beholder PDF-formatet (ekte sladding: teksten fjernes, ikke bare dekkes over).
- Navnedeteksjon: norsk, svensk, dansk og engelsk primært; tysk, fransk og spansk er «nice to have».
- Ingen ekte kundedata i tester, logger eller eksempler.

## Lisens

Apache License 2.0, se [LICENSE](LICENSE). Alle avhengigheter har tillatende lisenser
(PDF håndteres med pypdfium2/PDFium, Apache-2.0/BSD-3). PyMuPDF brukes ikke, fordi
den er AGPL-lisensiert.

## Ordlister

Navne- og stedslister ligger i `src/xlent_scanner_light/data/` og bygges fra offentlig
statistikk (SSB, CC BY 4.0, og SCB, CC0) med `uv run python tools/build_wordlists.py`.
Programmet går aldri på nett; listene sjekkes inn. Kilder, kreditering og kjente hull
står i [data/SOURCES.md](src/xlent_scanner_light/data/SOURCES.md). Håndkuraterte lister
(tvetydige navn, firma- og gateendelser, måneder, produkter) ligger i `data/lexicon.toml`.

## Installer (Windows)

Installeren bygges av GitHub Actions (`.github/workflows/windows.yml`) på hver pull request og
lastes opp til en release når en versjonstag (`v*`) pushes. Den installerer per bruker uten
administratorrettigheter, under `%LOCALAPPDATA%\Programs\XLENT scanner light`. Programmet bruker
Edge WebView2, som følger med Windows 10 og 11.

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

## Utvikling

```
uv sync
uv run pytest -q
uv run ruff check src tests tools
```

Testsettet er beskrevet i [testdata/README.md](testdata/README.md).
