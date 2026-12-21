# XLENT scanner light

Lett, lokal variant av XLENT Scanner. Finner sensitiv informasjon (navn, fødselsnummer,
telefon, e-post, kontonummer, IBAN, hemmeligheter m.m.) i dokumenter før innhold deles
med nettbaserte AI-tjenester, og kan anonymisere dem.

**Status:** tidlig skjelett. Foreløpig finnes bare testsett, fasit og måleverktøy.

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

## Utvikling

```
uv sync
uv run pytest -q
uv run ruff check src tests tools
```

Testsettet er beskrevet i [testdata/README.md](testdata/README.md).
