"""Forklaringene: ingen mangler, og ingen er lange."""
import re

from xlent_scanner_light.helptexts import FINDINGS, GROUPS, all_texts
from xlent_scanner_light.scan import LABELS
from xlent_scanner_light.settings import OPTIONAL_GROUPS
from xlent_scanner_light.testpage import PAGE


def test_every_finding_type_and_group_is_explained():
    assert set(FINDINGS) == set(LABELS) | {"custom"}
    assert set(GROUPS) == set(OPTIONAL_GROUPS)


def test_every_reference_in_the_page_exists():
    used = set(re.findall(r'data-help="([^"$]+)"', PAGE)) | set(re.findall(r'\b(?:tip|term)\("([\w.]+)",', PAGE))
    assert used <= set(all_texts())


def test_texts_are_short():
    assert {k: len(v) for k, v in all_texts().items() if len(v) > 300} == {}
