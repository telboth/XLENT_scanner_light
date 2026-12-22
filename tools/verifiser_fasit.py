"""Kontrollerer at hver fasit-tekst finnes i dokumentet det angitte antall ganger.

Kjør: python verifiser_fasit.py <testsett-mappe>
Teller forekomster i uttrukket tekst (ikke detektorresultat). Avslutter med kode 1 ved avvik.
"""
from __future__ import annotations

import email
import json
import sys
from email import policy
from pathlib import Path


def text_docx(p):
    from docx import Document

    d = Document(p)
    parts = [para.text for para in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.extend(c.text for c in row.cells)
    for s in d.sections:
        parts.extend(x.text for x in s.header.paragraphs)
        parts.extend(x.text for x in s.footer.paragraphs)
    return "\n".join(parts)


def text_xlsx(p):
    from openpyxl import load_workbook

    wb = load_workbook(p, read_only=True)
    return "\n".join(
        str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None
    )


def text_pdf(p):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(p)
    try:
        return "\n".join(page.get_textpage().get_text_bounded() for page in pdf)
    finally:
        pdf.close()


def text_pptx(p):
    from pptx import Presentation

    parts = []
    for s in Presentation(p).slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                parts.append(sh.text_frame.text)
        if s.has_notes_slide:
            parts.append(s.notes_slide.notes_text_frame.text)
    return "\n".join(parts)


def text_eml(p):
    m = email.message_from_bytes(p.read_bytes(), policy=policy.default)
    heads = "\n".join(f"{k}: {v}" for k, v in m.items())
    return heads + "\n" + m.get_body().get_content()


def text_plain(p):
    return p.read_text(encoding="utf-8")


READERS = {"txt": text_plain, "md": text_plain, "docx": text_docx, "xlsx": text_xlsx, "pdf": text_pdf, "pptx": text_pptx, "eml": text_eml}


def main(root: Path) -> int:
    errors = 0
    total = 0
    for fp in sorted((root / "fasit").glob("*.json")):
        fasit = json.loads(fp.read_text(encoding="utf-8"))
        if "hidden" in fasit:  # teksten ligger der de vanlige leserne ikke ser (se measure_hidden.py)
            sys.path.insert(0, str(Path(__file__).parent))
            from measure_hidden import raw_texts

            doc = root / fasit["document"]
            text = "\n".join(raw_texts(doc.read_bytes(), doc.name))
        else:
            text = READERS[fasit["format"]](root / fasit["document"])
        for item in fasit["findings"]:
            total += 1
            n = text.count(item["text"])
            if n < item["count"]:
                errors += 1
                print(f"AVVIK {fp.name}: '{item['text']}' funnet {n}, forventet {item['count']}")
        for item in fasit["must_not_flag"]:
            total += 1
            if item["text"] not in text:
                errors += 1
                print(f"AVVIK {fp.name}: negativ '{item['text']}' finnes ikke i teksten")
    print(f"{total} fasitposter kontrollert, {errors} avvik")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
