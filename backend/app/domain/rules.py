"""Regras de negócio centralizadas (RN06): máquina de estados e validações puras."""

from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.core.exceptions import InvalidTransitionError
from app.domain.enums import PreIssueStatus as S

# T07.02 — transições permitidas da pré-emissão.
ALLOWED_TRANSITIONS: dict[S, set[S]] = {
    S.RASCUNHO: {S.AGUARDANDO_REVISAO},
    S.AGUARDANDO_REVISAO: {S.VALIDADO},
    S.VALIDADO: {S.EMITINDO, S.AGUARDANDO_REVISAO},  # edição após validar exige nova revisão
    # EMITINDO -> VALIDADO apenas quando comprovado que a SEFIN não processou a DPS
    # (falha técnica anterior ao envio ou conciliação que não encontrou a DPS).
    S.EMITINDO: {S.EMITIDO, S.REJEITADO, S.VALIDADO},
    S.REJEITADO: {S.AGUARDANDO_REVISAO},
    S.EMITIDO: set(),  # RN02: terminal no MVP (cancelamento é fase futura)
    S.CANCELADO: set(),
}

EDITABLE_STATUSES = {S.RASCUNHO, S.AGUARDANDO_REVISAO, S.VALIDADO, S.REJEITADO}
DELETABLE_STATUSES = {S.RASCUNHO, S.AGUARDANDO_REVISAO, S.VALIDADO, S.REJEITADO}


def can_transition(current: S | str, target: S | str) -> bool:
    return S(target) in ALLOWED_TRANSITIONS[S(current)]


def ensure_transition(current: S | str, target: S | str) -> S:
    if not can_transition(current, target):
        raise InvalidTransitionError(
            f"Transição de estado inválida: {S(current).value} -> {S(target).value}",
            {"from": S(current).value, "to": S(target).value},
        )
    return S(target)


# ---------------------------------------------------------------- documentos


def only_digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def is_valid_cnpj(value: str | None) -> bool:
    d = only_digits(value)
    if len(d) != 14 or d == d[0] * 14:
        return False

    def dv(base: str, weights: list[int]) -> int:
        s = sum(int(n) * w for n, w in zip(base, weights, strict=True))
        r = s % 11
        return 0 if r < 2 else 11 - r

    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    w2 = [6] + w1
    return dv(d[:12], w1) == int(d[12]) and dv(d[:13], w2) == int(d[13])


def is_valid_cpf(value: str | None) -> bool:
    d = only_digits(value)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for i in (9, 10):
        s = sum(int(d[n]) * (i + 1 - n) for n in range(i))
        r = (s * 10) % 11
        if r == 10:
            r = 0
        if r != int(d[i]):
            return False
    return True


def detect_tax_id_type(value: str | None) -> str | None:
    d = only_digits(value)
    if len(d) == 14:
        return "CNPJ"
    if len(d) == 11:
        return "CPF"
    return None


def is_valid_tax_id(value: str | None) -> bool:
    t = detect_tax_id_type(value)
    return (t == "CNPJ" and is_valid_cnpj(value)) or (t == "CPF" and is_valid_cpf(value))


def normalize_cep(value: str | int | None) -> str | None:
    d = only_digits(str(value) if value is not None else "")
    return d if len(d) == 8 else None


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_email(value: str | None) -> bool:
    return bool(value and _EMAIL_RE.match(value.strip()) and len(value.strip()) <= 80)


# ---------------------------------------------------------------- competência

_COMPETENCE_RE = re.compile(r"^(20\d{2})-(0[1-9]|1[0-2])$")


def parse_competence(value: str) -> tuple[int, int]:
    m = _COMPETENCE_RE.match(value or "")
    if not m:
        raise ValueError("Competência deve estar no formato AAAA-MM.")
    return int(m.group(1)), int(m.group(2))


def competence_first_day(value: str) -> date:
    y, m = parse_competence(value)
    return date(y, m, 1)


def recurrence_applies(start: date, end: date | None, competence: str) -> bool:
    """A recorrência mensal cobre a competência se o mês estiver em [início, fim]."""
    first = competence_first_day(competence)
    start_month = date(start.year, start.month, 1)
    if first < start_month:
        return False
    if end is not None and first > date(end.year, end.month, 1):
        return False
    return True


def format_amount(value: Decimal) -> str:
    """Formato TSDec15V2 do XSD: inteiro sem zeros à esquerda e 2 casas decimais."""
    q = Decimal(value).quantize(Decimal("0.01"))
    if q < 0:
        raise ValueError("Valor negativo não permitido.")
    return f"{q:.2f}"


# ---------------------------------------------------------------- retenção do ISSQN pelo tomador
# Anexo I SNNFSe v1.01: E0621 (ME/EPP + apuração pelo SN + retenção -> pAliq obrigatório, mínimo
# 1,8%) e E0595 (pAliq não pode passar de 5%).
ISS_SN_WITHHOLDING_MIN_RATE = Decimal("1.80")
ISS_MAX_RATE = Decimal("5.00")
_CENT = Decimal("0.01")


def is_valid_iss_sn_withholding_rate(rate: Decimal | None) -> bool:
    return rate is not None and ISS_SN_WITHHOLDING_MIN_RATE <= Decimal(rate) <= ISS_MAX_RATE


def format_rate(value: Decimal) -> str:
    """Formato TSDec1V2 do XSD (pAliq): 1 dígito inteiro e 2 casas decimais (ex.: 3.06)."""
    q = Decimal(value).quantize(_CENT)
    if not (Decimal("0") <= q < Decimal("10")):
        raise ValueError("Alíquota fora do formato TSDec1V2 (0 a 9,99).")
    return f"{q:.2f}"


def withheld_issqn(amount: Decimal, rate: Decimal) -> Decimal:
    """vISSQN = vBC x alíquota, arredondado a 2 casas (meio para cima), como no DANFSe oficial:
    R$ 8.210,25 x 3,06% = R$ 251,23 (NFS-e nº 125) e R$ 7.162,29 x 3,06% = R$ 219,17 (nº 134)."""
    return (Decimal(amount) * Decimal(rate) / Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)
