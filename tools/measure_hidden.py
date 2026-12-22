"""Måler om sladdede kopier fortsatt inneholder skjult informasjon.

Kjør: uv run python tools/measure_hidden.py [testdata]

Kopien åpnes som fil: alle deler i Office-filen (også innebygde), alle strømmer og gamle
versjoner i PDF-en og alle deler av e-posten. Programmets egen lesing brukes ikke, siden
det den ikke ser, nettopp er det vi leter etter.
"""
from __future__ import annotations

import email
import html
import io
import json
import re
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path


def _strings(data: bytes) -> list[str]:
    """Alle rimelige måter å lese bytene som tekst på."""
    return [data.decode("utf-8", "ignore"), data.decode("latin-1"), data.decode("utf-16-le", "ignore"),
            data[1:].decode("utf-16-le", "ignore"), data.decode("utf-16-be", "ignore"), data[1:].decode("utf-16-be", "ignore")]


def _xml(data: bytes) -> list[str]:
    text = data.decode("utf-8", "ignore")
    paragraphs = re.sub(r"</(?:\w+:)?(?:p|si|c|row|comment)>", "\n", text)
    return [html.unescape(text), html.unescape(re.sub(r"<[^>]+>", "", paragraphs))]


def _pdf(data: bytes) -> list[str]:
    import pypdfium2 as pdfium

    out = _strings(data)
    chunks = [data]
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            chunks.append(zlib.decompressobj().decompress(m.group(1)))
        except zlib.error:
            pass
    for c in chunks:
        out += _strings(c)
        for h in re.findall(rb"<([0-9A-Fa-f\s]{8,})>", c):
            digits = re.sub(rb"\s", b"", h)
            out += _strings(bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode()))
        # Strenger i parentes, også med oktalkoder og UTF-16.
        for s in re.findall(rb"\(((?:\\.|[^\\()])*)\)", c, re.S):
            raw = re.sub(rb"\\([0-7]{1,3})", lambda m: bytes([int(m.group(1), 8) & 255]), s)
            out += _strings(re.sub(rb"\\(.)", rb"\1", raw))
    # Hver versjon i filen for seg: alt fram til hver %%EOF er en komplett, eldre PDF.
    for m in re.finditer(rb"%%EOF", data):
        try:
            pdf = pdfium.PdfDocument(data[: m.end()])
            out += [page.get_textpage().get_text_range() for page in pdf]
        except pdfium.PdfiumError:
            pass
    return out


def raw_texts(data: bytes, name: str) -> list[str]:
    """All tekst det er mulig å hente ut av filen, uten å bruke programmet."""
    if data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return [t for n in z.namelist() for t in [n, *raw_texts(z.read(n), n)]]
    if data[:5] == b"%PDF-":
        return _pdf(data)
    if name.endswith(".eml"):
        msg = email.message_from_bytes(data, policy=email.policy.default)
        out = _strings(data)
        for part in msg.walk():
            out += [f"{k}: {v}" for k, v in part.items()]
            if not part.is_multipart():
                body = part.get_payload(decode=True) or b""
                out += [*_strings(body), *_xml(body)]
        return out
    if name.endswith((".xml", ".rels", ".vml", ".svg")):
        return _xml(data)
    return _strings(data)


def leaks(path: Path, values: dict[str, str]) -> dict[str, str]:
    """{sted: tekst} for verdiene som fortsatt finnes i filen."""
    texts = [re.sub(r"\s+", " ", t).casefold() for t in raw_texts(path.read_bytes(), path.name)]
    return {where: v for where, v in values.items() if any(v.casefold() in t for t in texts)}


def main(root: Path) -> int:
    from xlent_scanner_light.extract import extract
    from xlent_scanner_light.redact import redact
    from xlent_scanner_light.scan import find_all

    total = left = missed = 0
    for fp in sorted((root / "fasit").glob("*.json")):
        fasit = json.loads(fp.read_text(encoding="utf-8"))
        if "hidden" not in fasit:
            continue
        src = root / fasit["document"]
        values = {**fasit["hidden"], **fasit["raw_absent"]}
        absent = values.keys() - leaks(src, values).keys()
        assert not absent, (src.name, absent)  # ellers måler vi ingenting
        found = {f.text for f in find_all(extract(src))}
        not_found = [w for w, v in fasit["hidden"].items() if v not in found]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / f"ut{src.suffix}"
            rep = redact(src, out)
            leaked = leaks(out, values)
        total += len(values)
        left += len(leaked)
        missed += len(not_found)
        print(f"{src.name}: {len(leaked)} av {len(values)} ligger igjen; programmet sier {'OK' if rep.ok else 'IKKE OK'}")
        for w, v in leaked.items():
            print(f"    igjen i kopien: {w}: {v}")
        for w in not_found:
            print(f"    ikke funnet av skanningen: {w}")
    print(f"\nSamlet: {left} av {total} skjulte opplysninger ligger igjen i kopiene, {missed} ble ikke funnet av skanningen.")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "testdata"))
