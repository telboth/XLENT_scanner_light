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
        # Tidligere kjente bommer, rettet i milepæl 5:
        ("Prosjektleder Emily Carter bekreftet planen.", "Emily Carter"),  # tittel foran
        ("Fagansvarlig Tariq Mahmood svarte.", "Tariq Mahmood"),  # tittel foran
        ("Kari Nordmann sa ja.", "Kari Nordmann"),  # «sa» er verb, ikke S.A.
    ],
)
def test_real_names_with_word_like_surnames_are_kept(text, expected):
    assert expected in names(text)


@pytest.mark.xfail(reason="Versaler uten kontekst og ukjent etternavn: for lite bevis", strict=False)
@pytest.mark.parametrize(
    "text, expected",
    [
        ("OLA NORDMANN", "OLA NORDMANN"),
    ],
)
def test_known_misses(text, expected):
    # Bevisst akseptert: uten kontekst er et ukjent etternavn i versaler ikke nok.
    assert expected in names(text)


@pytest.mark.parametrize(
    "text",
    [
        # Innmeldt 2026-12-21: «Caspian Sea». Generalisert til geografiske betegnelser.
        "Oljefeltene ligger ved Caspian Sea.",
        "Turen gikk til Lake Superior og Mount Everest.",
        "Vi seilte i Oslofjorden og Hardangerfjorden.",
        "Red River Valley og Pacific Ocean.",
        "Black Forest ligger i Tyskland.",
        "Vi fløy over Persian Gulf og Arabian Sea.",
    ],
)
def test_geographic_features_are_not_names(text):
    assert names(text) == []


def test_person_with_feature_surname_is_kept():
    assert "Brian Lake" in names("Brian Lake skrev rapporten.")
    assert "Emma Hill" in names("Kontaktperson: Emma Hill")


@pytest.mark.parametrize(
    "text",
    [
        # Innmeldt 2026-12-21: «How» (spørreord) og «Geo» (forkortelse for geofysiker).
        "How do we interpret the seismic data?",
        "How said yes.",
        "Why, What and How.",
        "Hvordan gjør vi dette? Hur gör vi? Hvorfor? Hvad nu?",
        "Team: Geo, Petro and Drilling.",
        "Rolle: Geo",
        "Geo said the well is dry.",
        "Kari Hansen, Geo",
    ],
)
def test_function_words_and_rare_single_names(text):
    assert [n for n in names(text) if n in {"How", "Geo", "Why", "What", "Hvordan", "Hur", "Hvorfor", "Hvad", "Petro"}] == []


def test_rare_single_name_still_found_with_strong_context():
    assert "Geo" in names("Rapporten er skrevet av Geo.")


# ---------------------------------------------------------------- brukertest 22.12: URL-er og filstier som «hemmelighet»
@pytest.mark.parametrize("text", [
    # URL brutt over to linjer i en PDF-referanseliste: andre del har verken skråstrek eller domene.
    "openaccess.thecvf.com/content_CVPR_2019/html/Krull_Noise2Void_-_Learni",
    "ng_Denoising_From_Single_Noisy_Images_CVPR_2019_paper",
    "www.example.ca/wp-content/uploads/2014-03-RECORDER-Five-dimensional_interpola",
    "C:/Prosjekter/Kunde2024/Leveranse_Arkitektur_Versjon3_2024-11-05_Endelig",
])
def test_paths_and_urls_are_not_secrets(text):
    from xlent_scanner_light.extract import extract_text
    from xlent_scanner_light.patterns import detect_patterns

    assert not [p for p in detect_patterns(extract_text(text)) if p.category == "secret"]


def _fake_key(seed: int, n: int = 32) -> str:
    # Lages ved kjøring: oppdiktede nøkler skal ikke ligge i repoet (hemmelighetsskannere reagerer).
    import random

    rnd = random.Random(seed)
    while True:  # som ekte nøkler: store og små bokstaver og flere sifre
        k = "".join(rnd.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789") for _ in range(n))
        if sum(c.isdigit() for c in k) >= 5 and any(c.isupper() for c in k) and any(c.islower() for c in k):
            return k


@pytest.mark.parametrize("template", [
    "nøkkel: {k}",
    "https://files.example.com/a.pdf?id=7&s={k}",
    "Vedlegg {k} fra kunden",
])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_random_keys_are_still_secrets(template, seed):
    text = template.format(k=_fake_key(seed))
    from xlent_scanner_light.extract import extract_text
    from xlent_scanner_light.patterns import detect_patterns

    assert [p for p in detect_patterns(extract_text(text)) if p.category == "secret"], text


# ---------------------------------------------------------------- brukertest 22.12: delingslenker som «hemmelighet»
@pytest.mark.parametrize("template", [
    "com/file/d/1{k}/view",  # Google Drive-lenke der domenet er kuttet av et linjeskift i PDF-en
    "https://drive.google.com/file/d/1{k}/view?usp=sharing",
    "https://docs.google.com/document/d/{k}/edit",
    "https://www.dropbox.com/scl/fi/{k}/rapport.pdf?dl=0",
    "https://api.example.com/v1/items/{k}/details",
])
def test_ids_in_link_paths_are_not_secrets(template):
    from xlent_scanner_light.extract import extract_text
    from xlent_scanner_light.patterns import detect_patterns

    text = template.format(k=_fake_key(7))
    assert not [p for p in detect_patterns(extract_text(text)) if p.category == "secret"], text


@pytest.mark.parametrize("template", [
    "https://hooks.slack.com/services/T0{k}",
    "https://example.com/hent?id=4&sig={k}",
    "https://discord.com/api/webhooks/123456/{k}",
])
def test_keys_in_webhooks_and_query_are_still_secrets(template):
    from xlent_scanner_light.extract import extract_text
    from xlent_scanner_light.patterns import detect_patterns

    text = template.format(k=_fake_key(8))
    assert [p for p in detect_patterns(extract_text(text)) if p.category == "secret"], text


def test_share_links_are_reported_as_web_addresses():
    from xlent_scanner_light.extract import extract_text
    from xlent_scanner_light.scan import find_all

    k = _fake_key(9)
    for text in (f"Se https://drive.google.\ncom/file/d/1{k}/view", f"https://drive.google.com/file/d/1{k}/view"):
        urls = [f for f in find_all(extract_text(text)) if f.category == "url" and "file/d" in f.text]
        assert urls and urls[0].level == "sure" and "delingslenke" in urls[0].reason, text
