import pytest


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path_factory, monkeypatch):
    """Ingen test skal lese eller skrive brukerens ekte innstillinger."""
    d = tmp_path_factory.mktemp("appdata")
    monkeypatch.setenv("XLENT_LIGHT_DATA_DIR", str(d))
    return d
