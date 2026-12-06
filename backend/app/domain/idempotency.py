"""Chave de idempotência determinística (RN03 / ARCHITECTURE §9)."""

from __future__ import annotations

import hashlib
import uuid

from app.domain.rules import only_digits, parse_competence


def recurrence_idempotency_key(issuer_cnpj: str, client_id: int, recurrence_id: int, competence: str) -> str:
    """SHA256(empresa + cliente + recorrência + competência)."""
    parse_competence(competence)
    raw = f"{only_digits(issuer_cnpj)}|{client_id}|{recurrence_id}|{competence}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def manual_idempotency_key(issuer_cnpj: str, client_id: int, competence: str) -> str:
    """Pré-emissões manuais são intencionais e únicas: nonce aleatório por criação."""
    raw = f"{only_digits(issuer_cnpj)}|{client_id}|MANUAL|{competence}|{uuid.uuid4().hex}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_dps_id(cod_mun: str, tax_id: str, series: str, number: int) -> str:
    """Id da DPS (TSIdDPS): "DPS" + cMun(7) + tpInsc(1) + inscrição(14) + série(5) + nDPS(15).

    Tipo de inscrição: 1 = CPF, 2 = CNPJ (CPF completado com 000 à esquerda).
    """
    digits = only_digits(tax_id)
    tp = "2" if len(digits) == 14 else "1"
    insc = digits.zfill(14)
    return f"DPS{cod_mun}{tp}{insc}{int(series):05d}{number:015d}"
