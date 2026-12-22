import pytest


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path_factory, monkeypatch):
    """Ingen test skal lese eller skrive brukerens ekte innstillinger."""
    d = tmp_path_factory.mktemp("appdata")
    monkeypatch.setenv("XLENT_LIGHT_DATA_DIR", str(d))
    return d


@pytest.fixture(autouse=True)
def no_real_folder_dialog(request, monkeypatch):
    """Ingen test skal åpne en ekte mappevelger (den ville ventet på en bruker).
    test_dialogs.py tester selve funksjonen med subprocess byttet ut."""
    from xlent_scanner_light import dialogs

    if request.module.__name__.endswith("test_dialogs"):
        return

    def refuse():
        raise dialogs.NoDialog("Fant ingen mappevelger på denne maskinen. Skriv inn stien i stedet.")

    monkeypatch.setattr(dialogs, "choose_folder", refuse)


@pytest.fixture(autouse=True)
def no_update_check_over_the_network(request, monkeypatch):
    """Ingen test skal spørre GitHub om ny versjon. test_update.py gir en oppdiktet releaseliste."""
    from xlent_scanner_light import testpage, update

    def offline():
        raise OSError("ikke nett i tester")

    monkeypatch.setattr(update, "_fetch", offline)
    monkeypatch.setattr(testpage.Handler, "update_fetch", staticmethod(offline))
