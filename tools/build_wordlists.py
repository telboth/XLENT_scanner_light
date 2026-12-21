"""Bygger navne- og stedslister for XLENT scanner light fra offentlig statistikk.

Kjør fra repo-roten (krever nett):  uv run python tools/build_wordlists.py [--ssa-zip names.zip]

--ssa-zip: lokal kopi av SSAs "National data" (https://www.ssa.gov/oact/babynames/names.zip).
SSA avviser automatiske nedlastinger, så filen lastes ned manuelt i en nettleser.
Resultat: src/xlent_scanner_light/data/wordlists.tsv.gz og data/SOURCES.md.

Programmet selv går aldri på nett; listene bygges her og sjekkes inn.
Se data/SOURCES.md for kilder, lisenser og kreditering.
"""
from __future__ import annotations

import gzip
import json
import sys
import time
import unicodedata
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "xlent_scanner_light" / "data"
OUT = DATA / "wordlists.tsv.gz"
SOURCES_MD = DATA / "SOURCES.md"
CACHE = ROOT / ".cache" / "wordlists"
USER_AGENT = "xlent-scanner-light-wordlist-builder/0.1"

# Omtrentlig folketall for perioden dataene gjelder. Brukes bare til å
# gruppere navn i frekvensklasser (antall per million), ikke som statistikk.
POPULATION = {"no": 5_600_000, "se": 10_380_000, "us": 0}  # "us" settes fra SSA-dataene
SSA_FROM_YEAR = 1950  # omtrent dagens yrkesaktive og eldre
SSA_MIN_BIRTHS = 100

SSB_PX = "https://data.ssb.no/api/pxwebapi/v2/tables/{table}/data"
SSB_KLASS = "https://data.ssb.no/api/klass/v1/classifications/{cls}/codesAt.json?date={day}"
SCB_V1 = "https://api.scb.se/OV0104/v1/doris/sv/ssd/{path}"


def _fetch(url: str, *, body: dict | None = None, cache_name: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / cache_name
    if cached.exists():
        return cached.read_bytes()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=120) as resp:
        payload = resp.read()
    cached.write_bytes(payload)
    time.sleep(0.5)  # skånsom mot API-ene
    return payload


def _json(url: str, cache_name: str, body: dict | None = None):
    raw = _fetch(url, body=body, cache_name=cache_name)
    return json.loads(raw.decode("utf-8-sig"))


# ------------------------------------------------------------------ SSB
def ssb_names(table: str, dim: str, year: str) -> dict[str, int]:
    """Navn -> antall bærere fra SSB-tabell (JSON-stat2)."""
    url = (
        SSB_PX.format(table=table)
        + f"?lang=no&valueCodes%5BTid%5D={year}&valueCodes%5B{dim}%5D=*"
        + "&valueCodes%5BContentsCode%5D=Personer&outputFormat=json-stat2"
    )
    d = _json(url, f"ssb_{table}_{year}.json")
    cat = d["dimension"][dim]["category"]
    index = cat["index"]
    order = sorted(index, key=index.get)
    labels = cat["label"]
    # Dimensjonsrekkefølgen er dim, ContentsCode, Tid; de to siste har lengde 1.
    out: dict[str, int] = {}
    for code, value in zip(order, d["value"]):
        if value is None:
            continue
        name = labels[code].strip()
        out[name] = max(out.get(name, 0), int(value))
    return out


def ssb_klass(cls: int, day: str) -> list[str]:
    d = _json(SSB_KLASS.format(cls=cls, day=day), f"klass_{cls}_{day}.json")
    names: list[str] = []
    for c in d["codes"]:
        for part in c["name"].replace("/", " - ").split(" - "):
            part = part.strip()
            if part:
                names.append(part)
    return names


# ------------------------------------------------------------------ SCB
def scb_names(table: str, year: str) -> dict[str, int]:
    url = SCB_V1.format(path=f"BE/BE0001/BE0001G/{table}")
    body = {
        "query": [{"code": "Tid", "selection": {"filter": "item", "values": [year]}}],
        "response": {"format": "json"},
    }
    d = _json(url, f"scb_{table}_{year}.json", body=body)
    # Datakodene har kjønnssuffiks (K/M); visningsnavnet hentes fra metadata.
    meta = _json(url, f"scb_{table}_meta.json")
    var = meta["variables"][0]
    texts = dict(zip(var["values"], var["valueTexts"]))
    out: dict[str, int] = {}
    for row in d["data"]:
        name = texts.get(row["key"][0], row["key"][0]).strip()
        try:
            value = int(row["values"][0])
        except ValueError:
            continue  # ".." = undertrykt
        out[name] = max(out.get(name, 0), value)
    return out


def scb_kommuner() -> list[str]:
    d = _json(SCB_V1.format(path="BE/BE0101/BE0101A/BefolkningNy"), "scb_regions.json")
    region = next(v for v in d["variables"] if v["code"] == "Region")
    out = []
    for code, text in zip(region["values"], region["valueTexts"]):
        if len(code) == 4:  # kommunkoder har fire siffer
            out.append(text.strip())
    return out


# ------------------------------------------------------------------ SSA
def ssa_names(zip_path: Path) -> tuple[dict[str, int], int]:
    """Fornavn -> antall fødte (begge kjønn) fra SSA_FROM_YEAR, og totalt antall fødte."""
    totals: dict[str, int] = {}
    births = 0
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename
            if not (name.startswith("yob") and name.endswith(".txt")) or "/" in name:
                continue
            if int(name[3:7]) < SSA_FROM_YEAR:
                continue
            for line in zf.read(info).decode("ascii").splitlines():
                first, _sex, count = line.split(",")
                totals[first] = totals.get(first, 0) + int(count)
                births += int(count)
    return {k: v for k, v in totals.items() if v >= SSA_MIN_BIRTHS}, births


# ------------------------------------------------------------------ bygg
def bucket(count: int, country: str) -> int:
    per_million = count / POPULATION[country] * 1_000_000
    if per_million >= 1000:
        return 5
    if per_million >= 100:
        return 4
    if per_million >= 10:
        return 3
    if per_million >= 1:
        return 2
    return 1


def main() -> int:
    ssa_zip = None
    if "--ssa-zip" in sys.argv:
        ssa_zip = Path(sys.argv[sys.argv.index("--ssa-zip") + 1])
    today = date.today().isoformat()
    entries: dict[tuple[str, str], dict] = {}

    def add(kind: str, name: str, country: str, count: int | None) -> None:
        name = unicodedata.normalize("NFC", name)
        key = (kind, name.casefold())
        e = entries.setdefault(key, {"display": name, "bucket": 0, "src": set()})
        e["bucket"] = max(e["bucket"], bucket(count, country) if count else 1)
        e["src"].add(country)

    counts = {}
    for name, n in ssb_names("10501", "Fornavn", "2025").items():
        add("F", name, "no", n)
    counts["ssb_fornavn"] = len(ssb_names("10501", "Fornavn", "2025"))
    for name, n in ssb_names("12891", "Etternavn", "2025").items():
        add("L", name, "no", n)
    counts["ssb_etternavn"] = len(ssb_names("12891", "Etternavn", "2025"))

    for table, kind in (("BE0001TNamn10", "F"), ("BE0001FNamn10", "F"), ("BE0001ENamn10", "L")):
        names = scb_names(table, "2020")
        counts[table] = len(names)
        for name, n in names.items():
            add(kind, name, "se", n)

    counts["ssa"] = 0
    if ssa_zip is not None:
        ssa, births = ssa_names(ssa_zip)
        POPULATION["us"] = births
        counts["ssa"] = len(ssa)
        for name, n in ssa.items():
            add("F", name, "us", n)

    places_no = ssb_klass(131, "2026-01-01") + ssb_klass(110, "2026-01-01")
    places_se = scb_kommuner()
    for name in places_no:
        add("P", name, "no", None)
    for name in places_se:
        add("P", name, "se", None)
    counts["places_no"] = len(places_no)
    counts["places_se"] = len(places_se)

    lines = [
        f"{kind}\t{key}\t{e['display']}\t{e['bucket']}\t{','.join(sorted(e['src']))}"
        for (kind, key), e in sorted(entries.items())
    ]
    header = f"# xlent-scanner-light wordlists, built {today}. Columns: kind name display bucket sources\n"
    with gzip.open(OUT, "wt", encoding="utf-8", compresslevel=9) as fh:
        fh.write(header)
        fh.write("\n".join(lines) + "\n")

    _write_sources(today, counts)
    kinds = {k: sum(1 for (kk, _) in entries if kk == k) for k in "FLP"}
    print(f"Skrev {OUT.relative_to(ROOT)}: {OUT.stat().st_size / 1024:.0f} KiB, {kinds}, råtall {counts}")
    return 0


def _write_sources(today: str, counts: dict) -> None:
    SOURCES_MD.write_text(
        f"""# Kilder for ordlistene

Bygget {today} med `tools/build_wordlists.py`. Filen `wordlists.tsv.gz` er avledet
(normalisert, slått sammen og gruppert i frekvensklasser) fra kildene under.

| Innhold | Kilde | Lisens | Rader brukt |
| --- | --- | --- | --- |
| Norske fornavn (minst 200 bærere, 2025) | Statistisk sentralbyrå (SSB), tabell 10501, https://www.ssb.no | CC BY 4.0 | {counts['ssb_fornavn']} |
| Norske etternavn (minst 200 bærere, 2025) | SSB, tabell 12891 | CC BY 4.0 | {counts['ssb_etternavn']} |
| Norske kommuner og tettsteder | SSB KLASS, klassifikasjon 131 og 110 | CC BY 4.0 | {counts['places_no']} |
| Svenske tilltalsnamn (minst 10 bærere, 2020) | Statistiska centralbyrån (SCB), BE0001TNamn10 | CC0 | {counts['BE0001TNamn10']} |
| Svenske förnamn (minst 10 bærere, 2020) | SCB, BE0001FNamn10 | CC0 | {counts['BE0001FNamn10']} |
| Svenske efternamn (minst 10 bærere, 2020) | SCB, BE0001ENamn10 | CC0 | {counts['BE0001ENamn10']} |
| Svenske kommuner | SCB, BE0101A regioner | CC0 | {counts['places_se']} |
| Amerikanske fornavn (minst {SSA_MIN_BIRTHS} fødte {SSA_FROM_YEAR}–2025) | US Social Security Administration, national baby names (names.zip) | Offentlig eie (US Government work) | {counts['ssa']} |

SSB-data: Inneholder data under Norsk lisens for offentlige data / CC BY 4.0 fra
Statistisk sentralbyrå (https://www.ssb.no). Lisens: https://creativecommons.org/licenses/by/4.0/.
Dataene er endret: normalisert til små bokstaver og gruppert i frekvensklasser.
SSB står ikke bak dette prosjektet.

SCB-data: Källa: SCB (CC0).

## Kjente hull

- Danske navn: Danmarks Statistik har ingen nedlastbar navneliste med oppgitt lisens.
  Danske navn dekkes delvis av de norske og svenske listene.
- Engelske etternavn: US Census 2010-listen mangler. Census avviser automatiske
  nedlastinger, og den manuelle nedlastingen ga også en feilside. Mange engelske
  etternavn finnes i SCBs lister. SSA-fornavn må lastes ned manuelt og gis med --ssa-zip.
- Danske stedsnavn: Dataforsyningen krever innlogging.
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    sys.exit(main())
