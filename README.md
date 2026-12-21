# XLENT scanner light

Lett, lokal variant av XLENT Scanner. Finner sensitiv informasjon (navn, fødselsnummer,
telefon, e-post, kontonummer, IBAN, hemmeligheter m.m.) i dokumenter før innhold deles
med nettbaserte AI-tjenester, og kan anonymisere dem.

**Status:** tidlig skjelett. Foreløpig finnes bare testsett, fasit og måleverktøy.

## Prinsipper

- All behandling skjer lokalt. Ingen telemetri, sentral lagring eller nettverksoverføring.
- Lite og enkelt å installere: ingen Ollama, ingen spaCy, ingen Docling/torch, ingen OCR.
- PDF-er uten tekstlag rapporteres som «ikke kontrollert», ikke som rene.
- PDF-anonymisering beholder PDF-formatet (ekte sladding via PyMuPDF).
- Navnedeteksjon: norsk, svensk, dansk og engelsk primært; tysk, fransk og spansk er «nice to have».
- Ingen ekte kundedata i tester, logger eller eksempler.

## Lisens

Ikke avklart. PyMuPDF er AGPL-3.0 eller kommersielt lisensiert (Artifex). Valget mellom
AGPL-3.0 for dette prosjektet og kommersiell PyMuPDF-lisens avklares med XLENT juridisk
før programmet distribueres.

## Utvikling

```
uv sync
uv run pytest -q
uv run ruff check src tests tools
```

Testsettet er beskrevet i [testdata/README.md](testdata/README.md).
