"""Syntetiske identifikatorer med gyldige kontrollsifre.

Alle verdier er generert for test. Ingen tilhører virkelige personer eller
virksomheter med vilje; navn er vanlige navnekombinasjoner valgt for testing.
"""
from __future__ import annotations


def fnr_no(ddmmyy: str, start: int = 400) -> str:
    """Norsk fødselsnummer med gyldige kontrollsifre (første gyldige fra start)."""
    w1 = [3, 7, 6, 1, 8, 9, 4, 5, 2]
    w2 = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    for ind in range(start, 1000):
        base = [int(c) for c in f"{ddmmyy}{ind:03d}"]
        k1 = 11 - sum(a * b for a, b in zip(w1, base)) % 11
        k1 = 0 if k1 == 11 else k1
        if k1 == 10:
            continue
        b2 = base + [k1]
        k2 = 11 - sum(a * b for a, b in zip(w2, b2)) % 11
        k2 = 0 if k2 == 11 else k2
        if k2 == 10:
            continue
        return "".join(map(str, b2 + [k2]))
    raise ValueError(ddmmyy)


def fnr_no_invalid(ddmmyy: str) -> str:
    """Fødselsnummer-lignende tall med feil kontrollsiffer (negativ test)."""
    valid = fnr_no(ddmmyy)
    last = (int(valid[-1]) + 1) % 10
    return valid[:-1] + str(last)


def mod11_no(digits: str, weights: list[int]) -> int | None:
    s = sum(int(d) * w for d, w in zip(digits, weights))
    k = 11 - s % 11
    if k == 11:
        return 0
    if k == 10:
        return None
    return k


def kontonr_no(prefix10: str) -> str:
    """Norsk kontonummer (11 siffer, MOD11). Søker fra prefix10 og oppover."""
    w = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    n = int(prefix10)
    while True:
        p = f"{n:010d}"
        k = mod11_no(p, w)
        if k is not None:
            return p + str(k)
        n += 1


def orgnr_no(prefix8: str) -> str:
    w = [3, 2, 7, 6, 5, 4, 3, 2]
    n = int(prefix8)
    while True:
        p = f"{n:08d}"
        k = mod11_no(p, w)
        if k is not None:
            return p + str(k)
        n += 1


def luhn_check_digit(body: str) -> int:
    total = 0
    for i, ch in enumerate(reversed(body)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10


def personnr_se(yymmdd: str, serial3: str) -> str:
    body = yymmdd + serial3
    return f"{yymmdd}-{serial3}{luhn_check_digit(body)}"


def iban(country: str, bban: str) -> str:
    rearr = bban + country + "00"
    num = "".join(str(int(c, 36)) for c in rearr)
    check = 98 - int(num) % 97
    return f"{country}{check:02d}{bban}"


def iban_spaced(value: str) -> str:
    return " ".join(value[i:i + 4] for i in range(0, len(value), 4))
