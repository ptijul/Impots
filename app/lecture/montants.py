"""Lecture des nombres et des dates tels qu'ils apparaissent dans les documents suisses et français."""
from __future__ import annotations

import re
from decimal import Decimal

# 1'234.50 | 1 234.50 | 1 234,50 | 12.00- ; jamais un morceau de date (31.12.25)
MONTANT = r"(?<![\d.,'/])(?:\d{1,3}(?:[' ]\d{3})+|\d+)[.,]\d{2}(?![\d.,/]\d|\d)-?"


def normaliser(t: str) -> str:
    """Uniformise apostrophes, espaces et glyphes mal encodés (Ø pour é)."""
    t = re.sub("[’‘´`]", "'", t).replace("Ø", "é").replace("\u00a0", " ").replace("\u202f", " ")
    return re.sub(r"(?<!\w)[oO][.,][oO]{2}(?!\w)", "0.00", t)


def nombre(s: str) -> Decimal:
    s = s.strip()
    negatif = s.startswith("-") or s.endswith("-")
    v = Decimal(re.sub(r"[^\d.]", "", s.replace(",", ".")))
    return -v if negatif else v


def chercher(motif: str, texte: str) -> Decimal | None:
    """Premier montant capturé par le groupe 1 (ou None)."""
    m = re.search(motif.replace("{M}", f"({MONTANT})"), texte, re.I | re.M)
    return nombre(m.group(1)) if m else None
