"""Språk i grensesnittet: norsk (standard), svensk, dansk og engelsk.

Norsk tekst er nøkkelen. Koden skriver norsk som før, pakket i ``msg("Fant {n} filer.", n=3)``.
Resultatet er en vanlig streng med den norske teksten, som i tillegg husker malen og verdiene. All logikk,
logging og lagring bruker derfor norsk uansett valgt språk, og et språkbytte slår gjennom også for
resultater som alt ligger i minnet. Oversettelsen skjer ytterst: i svaret til siden (``tr_deep``), i
rapporter, i varsler og i menyen ved klokken.

Oversettelsene ligger i ``lang/*.json``: {"norsk tekst": {"sv": …, "da": …, "en": …}}. En tekst som mangler
der, vises på norsk, og tests/test_i18n.py feiler med navnet på teksten.

Språket styrer bare det brukeren ser. Hva som blir funnet, er likt for alle språk. Innstillinger og andre
lagrede filer har faste nøkler, og språkvalget ligger i en egen fil, så det ikke følger med når
innstillingene eksporteres til kolleger.
"""
from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources
from pathlib import Path

DEFAULT = "nb"
# Navnet skrives på språket selv, så den som har havnet på feil språk, finner tilbake.
LANGUAGES = {"nb": "Norsk", "sv": "Svenska", "da": "Dansk", "en": "English"}
FILE_NAME = "sprak.json"

_FIELD = re.compile(r"\{(\w+)\}")
_current: tuple[Path, str] | None = None


class Msg(str):
    """Norsk tekst som kan oversettes senere. Oppfører seg ellers som en vanlig streng."""

    template: str
    args: dict

    def __new__(cls, text: str, template: str | None = None, args: dict | None = None):
        self = super().__new__(cls, text)
        self.template = text if template is None else template
        self.args = args or {}
        return self


def _fill(template: str, args: dict) -> str:
    return _FIELD.sub(lambda m: str(args[m.group(1)]) if m.group(1) in args else m.group(0), template)


def msg(template: str, **args) -> Msg:
    """Verdiene kan selv være ``Msg``. Verdier fra dokumentet settes inn uendret."""
    if isinstance(template, Msg):
        return template
    return Msg(_fill(template, args), template, args) if args else Msg(template)


def plural(n: int, one: str, many: str, **args) -> Msg:
    return msg(one if n == 1 else many, n=n, **args)


def join(parts, sep: str = ", ") -> Msg:
    """Som ``sep.join(parts)``, men delene kan fortsatt oversettes."""
    parts = list(parts)
    args = {f"p{i}": p for i, p in enumerate(parts)}
    return Msg(sep.join(parts), sep.join(f"{{{k}}}" for k in args), args)


def text_of(exc: BaseException) -> str:
    """Meldingen i et unntak. ``str(exc)`` ville gitt bare den norske teksten."""
    return exc.args[0] if exc.args and isinstance(exc.args[0], Msg) else str(exc)


@cache
def table() -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for f in sorted((resources.files("xlent_scanner_light") / "lang").iterdir(), key=lambda f: f.name):
        if f.name.endswith(".json"):
            out.update(json.loads(f.read_text(encoding="utf-8")))
    return out


def strings(lang: str) -> dict[str, str]:
    """Alle tekster på ett språk, til siden. Tom for norsk."""
    return {} if lang == DEFAULT else {nb: t[lang] for nb, t in table().items() if t.get(lang)}


def tr(value: str, lang: str | None = None) -> str:
    """Teksten på valgt språk. Vanlige strenger (dokumenttekst, filnavn) kommer uendret tilbake."""
    if not isinstance(value, Msg):
        return value
    lang = lang or language()
    if lang == DEFAULT:
        return str(value)
    template = table().get(value.template, {}).get(lang) or value.template
    return _fill(template, {k: tr(v, lang) for k, v in value.args.items()}) if value.args else template


def tr_deep(data, lang: str | None = None):
    """Oversetter alle meldinger i et svar, også nøkler (antall per funntype)."""
    lang = lang or language()
    if isinstance(data, dict):
        return {tr(k, lang): tr_deep(v, lang) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [tr_deep(v, lang) for v in data]
    return tr(data, lang)


def variants(text: str) -> dict[str, str]:
    """Teksten på alle språkene, for ord programmet må kjenne igjen uansett valgt språk."""
    return {lang: tr(msg(text), lang) for lang in LANGUAGES}


# ------------------------------------------------------------------ valgt språk
def _path() -> Path:
    from xlent_scanner_light.settings import app_data_dir

    return app_data_dir() / FILE_NAME


def language() -> str:
    global _current
    path = _path()
    if _current is None or _current[0] != path:
        try:
            lang = json.loads(path.read_text(encoding="utf-8"))["language"]
        except (OSError, ValueError, KeyError, TypeError):
            lang = DEFAULT
        _current = (path, lang if isinstance(lang, str) and lang in LANGUAGES else DEFAULT)
    return _current[1]


def set_language(lang: str) -> None:
    global _current
    if lang not in LANGUAGES:
        raise ValueError(msg("Ukjent språk."))
    path = _path()
    _current = (path, lang)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"language": lang}), encoding="utf-8")
    except OSError:
        pass  # språket gjelder da til programmet lukkes
