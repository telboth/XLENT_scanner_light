"""Enkle mønstre som navnegjenkjenningen trenger (e-post). Flere detektorer kommer."""
from __future__ import annotations

import re

EMAIL_RE = re.compile(
    r"(?<![\w.+-])([A-Za-z0-9._%+-]+)@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})(?![\w-])"
)


def email_local_parts(text: str) -> list[list[str]]:
    """Lokaldelen av hver e-postadresse, delt på . _ - (ola.nordmann -> [ola, nordmann])."""
    parts = []
    for m in EMAIL_RE.finditer(text):
        tokens = [t for t in re.split(r"[._\-+0-9]+", m.group(1).lower()) if t]
        if tokens:
            parts.append(tokens)
    return parts
