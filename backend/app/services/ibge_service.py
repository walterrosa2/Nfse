"""Lookup de municípios IBGE a partir do Anexo A oficial (SNNFSe v1.00, 10/12/2025)."""

from __future__ import annotations

import csv
import unicodedata
from functools import lru_cache
from pathlib import Path

_CSV = Path(__file__).resolve().parents[1] / "data" / "municipios_ibge.csv"


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.upper().replace("'", "").split())


@lru_cache
def _table() -> tuple[dict[tuple[str, str], str], dict[str, tuple[str, str]]]:
    by_name: dict[tuple[str, str], str] = {}
    by_code: dict[str, tuple[str, str]] = {}
    with _CSV.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            by_name[(row["uf"], _norm(row["municipio"]))] = row["codigo_ibge"]
            by_code[row["codigo_ibge"]] = (row["municipio"], row["uf"])
    return by_name, by_code


def find_code(city: str | None, uf: str | None) -> str | None:
    """Retorna o código IBGE apenas para correspondência exata (nome normalizado + UF)."""
    if not city or not uf:
        return None
    return _table()[0].get((uf.upper().strip(), _norm(city)))


def describe(code: str | None) -> tuple[str, str] | None:
    if not code:
        return None
    return _table()[1].get(code)


def is_valid_code(code: str | None) -> bool:
    return bool(code) and code in _table()[1]
