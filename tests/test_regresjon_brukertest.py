"""Regresjoner fra brukertesting 2026-12-21 (CV og fagtekst).

Hvert innmeldt feilfunn er generalisert til et mønster med flere varianter,
slik at rettelsen ikke er en enkeltoppføring i en blokkliste. Tekstene er
syntetiske. Disse casene skal også inn i holdout- og negativkorpuset i milepæl 5.
"""
import pytest

from xlent_scanner_light.extract import extract_text
from xlent_scanner_light.names import detect_names


def names(text: str) -> list[str]:
    return [f.text for f in detect_names(extract_text(text))]


@pytest.mark.parametrize(
    "text",
    [
        # Fagbegreper der første ord er et sjeldent fornavn (innmeldt: Delta Lake, Random Forest).
        "Erfaring med Delta Lake, Apache Spark og Azure Data Factory.",
        "Modeller: Random Forest, Gradient Boosting og Logistic Regression.",
        "Kjente verktøy: Power BI, Azure Synapse, Data Vault og Deep Learning.",
        "Data Lake og Data Mesh er beskrevet i kapittel 3.",
        "Cloud Native arkitektur.",
        # Overskrifter i STORE BOKSTAVER (innmeldt: DEN VIKTIGE KONSEKVENSEN).
        "DEN VIKTIGE KONSEKVENSEN",
        "DETTE ER ET VEDLEGG",
        "THE KEY RISK",
        "VIKTIG INFORMASJON OM PROSJEKTET",
        # Steder utenfor de nordiske stedslistene (innmeldt: Southern California).
        "Kunden holder til i Southern California.",
        "Prosjekt i Northern Ireland og Western Australia.",
        "Kontor i Nord-Norge og Västra Götaland.",
        "Vi har team i New York og Silicon Valley.",
        "Leverte løsning for en bank i South Carolina.",
        "Han flyttet til Texas i 2019.",
    ],
)
def test_reported_false_positives_stay_fixed(text):
    assert names(text) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Kontaktperson: Mark Hansen", "Mark Hansen"),
        ("Møtet ble ledet av Grace West.", "Grace West"),  # West som etternavn
        ("Hilsen\nAdam North", "Adam North"),  # North som etternavn
        ("Brian Lake skrev rapporten.", "Brian Lake"),  # Lake som etternavn
    ],
)
def test_real_names_with_word_like_surnames_are_kept(text, expected):
    assert expected in names(text)


@pytest.mark.xfail(reason="Kjente bommer fra før, tas i milepæl 5", strict=False)
@pytest.mark.parametrize(
    "text, expected",
    [
        ("OLA NORDMANN", "OLA NORDMANN"),
        ("Prosjektleder Emily Carter bekreftet planen.", "Emily Carter"),
        ("Kari Nordmann sa ja.", "Kari Nordmann"),
    ],
)
def test_known_misses(text, expected):
    assert expected in names(text)
