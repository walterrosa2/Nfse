from datetime import date
from decimal import Decimal

import pytest

from app.core.exceptions import InvalidTransitionError
from app.domain.enums import PreIssueStatus as S
from app.domain.idempotency import build_dps_id, manual_idempotency_key, recurrence_idempotency_key
from app.domain.rules import (
    can_transition,
    ensure_transition,
    format_amount,
    format_rate,
    is_valid_cnpj,
    is_valid_cpf,
    is_valid_iss_sn_withholding_rate,
    normalize_cep,
    parse_competence,
    recurrence_applies,
    withheld_issqn,
)


@pytest.mark.parametrize(
    "doc",
    ["10.000.001/0001-90", "11.000.111/0001-14", "12.000.222/0001-93", "13.000.333/0001-62", "14.000.444/0001-31"],
)
def test_cnpj_reais_validos(doc):
    assert is_valid_cnpj(doc)


@pytest.mark.parametrize("doc", ["10.000.001/0001-91", "11111111111111", "123"])
def test_cnpj_invalidos(doc):
    assert not is_valid_cnpj(doc)


def test_cpf():
    assert is_valid_cpf("123.456.789-09")
    assert not is_valid_cpf("123.456.789-00")
    assert not is_valid_cpf("00000000000")


def test_transicoes_permitidas_t0702():
    assert can_transition(S.RASCUNHO, S.AGUARDANDO_REVISAO)
    assert can_transition(S.AGUARDANDO_REVISAO, S.VALIDADO)
    assert can_transition(S.VALIDADO, S.EMITINDO)
    assert can_transition(S.EMITINDO, S.EMITIDO)
    assert can_transition(S.EMITINDO, S.REJEITADO)
    assert can_transition(S.REJEITADO, S.AGUARDANDO_REVISAO)


@pytest.mark.parametrize(
    "src,dst",
    [
        (S.EMITIDO, S.EMITINDO),
        (S.EMITIDO, S.AGUARDANDO_REVISAO),
        (S.AGUARDANDO_REVISAO, S.EMITINDO),
        (S.RASCUNHO, S.EMITIDO),
        (S.REJEITADO, S.EMITINDO),
    ],
)
def test_transicao_invalida_gera_erro_de_dominio(src, dst):
    with pytest.raises(InvalidTransitionError):
        ensure_transition(src, dst)


def test_idempotencia_deterministica():
    a = recurrence_idempotency_key("10.000.001/0001-90", 1, 7, "2026-10")
    assert a == recurrence_idempotency_key("10000001000190", 1, 7, "2026-10")
    assert a != recurrence_idempotency_key("10000001000190", 1, 7, "2026-11")
    assert a != recurrence_idempotency_key("10000001000190", 2, 7, "2026-10")
    assert len(a) == 64
    assert manual_idempotency_key("10000001000190", 1, "2026-10") != manual_idempotency_key(
        "10000001000190", 1, "2026-10"
    )


def test_dps_id_formato_oficial():
    i = build_dps_id("3170206", "10000001000190", "1", 87)
    assert i == "DPS" + "3170206" + "2" + "10000001000190" + "00001" + "000000000000087"
    assert len(i) == 45
    cpf = build_dps_id("3170206", "12345678909", "12", 1)
    assert cpf[10] == "1" and cpf[11:25] == "00012345678909"


def test_competencia_e_recorrencia():
    assert parse_competence("2026-10") == (2026, 10)
    with pytest.raises(ValueError):
        parse_competence("10/2026")
    assert recurrence_applies(date(2026, 10, 15), None, "2026-10")
    assert not recurrence_applies(date(2026, 11, 1), None, "2026-10")
    assert not recurrence_applies(date(2026, 1, 1), date(2026, 9, 30), "2026-10")


def test_formato_valor_tsdec15v2():
    assert format_amount(Decimal("3000")) == "3000.00"
    assert format_amount(Decimal("0.5")) == "0.50"
    with pytest.raises(ValueError):
        format_amount(Decimal("-1"))


def test_cep():
    assert normalize_cep(38400058) == "38400058"
    assert normalize_cep("74.934-605") == "74934605"
    assert normalize_cep("123") is None


# ---------------------------------------------------------------- retenção do ISS
@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("8210.25", "251.23"),  # 8.210,25 x 3,06% = 251,23
        ("7162.29", "219.17"),  # 7.162,29 x 3,06% = 219,17 (meio para cima)
        ("2500.00", "76.50"),
    ],
)
def test_iss_retido_confere_com_notas_oficiais(amount, expected):
    assert withheld_issqn(Decimal(amount), Decimal("3.06")) == Decimal(expected)


def test_aliquota_iss_sn_faixa_e0621_e0595():
    assert not is_valid_iss_sn_withholding_rate(None)
    assert not is_valid_iss_sn_withholding_rate(Decimal("1.79"))
    assert is_valid_iss_sn_withholding_rate(Decimal("1.80"))
    assert is_valid_iss_sn_withholding_rate(Decimal("3.06"))
    assert is_valid_iss_sn_withholding_rate(Decimal("5.00"))
    assert not is_valid_iss_sn_withholding_rate(Decimal("5.01"))


def test_formato_aliquota_tsdec1v2():
    assert format_rate(Decimal("3.06")) == "3.06"
    assert format_rate(Decimal("5")) == "5.00"
    with pytest.raises(ValueError):
        format_rate(Decimal("10"))
