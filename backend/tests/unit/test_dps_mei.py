"""Emitente MEI (opSimpNac=2) — regras oficiais do Anexo I v1.01 conferidas na pesquisa de 2026-11-18.

MEI: regApTribSN PROIBIDO (E0162), pTotTribSN PROIBIDO (E0710), pAliq PROIBIDO (E0600), tpRetISSQN=1 (E0583),
regEspTrib=0 (E0174). O caminho de ME/EPP (ENTHUS) não pode mudar: ver test_dps_golden.py.
A opção do totTrib do MEI (indTotTrib=0) não é imposta pelo Anexo I: confirmar na homologação (T064).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from lxml import etree
from sqlalchemy import select

from app.models import IssuerCompany
from app.services import client_service, dps_factory
from app.services.dps_xml_service import NFSE_NS, build_dps_element, build_dps_xml
from app.services.xsd_validation_service import validate_xml
from tests.unit.test_dps_golden import _scenarios
from tests.unit.test_dps_xml import q, sample


def mei_sample(**kw):
    s = sample()
    issuer = replace(s.issuer, simples_option="2", tax_regime=None, total_tax_sn_percent=None)
    return replace(s, issuer=issuer, **kw)


def children(root, path):
    el = root.find(path)
    return [etree.QName(c).localname for c in el]


# ---------------------------------------------------------------- XML do MEI
def test_mei_xml_valido_contra_xsd_oficial():
    assert validate_xml(build_dps_xml(mei_sample())) == []


def test_mei_regtrib_sem_regaptribsn():
    root = build_dps_element(mei_sample())
    base = f"{q('infDPS')}/{q('prest')}/{q('regTrib')}"
    assert children(root, base) == ["opSimpNac", "regEspTrib"]
    assert root.find(f"{base}/{q('opSimpNac')}").text == "2"
    assert root.find(f"{base}/{q('regEspTrib')}").text == "0"


def test_mei_regime_de_apuracao_antigo_nao_vaza_para_a_dps():
    """Dado "esquecido" no cadastro (ex.: regime 1 de quando era ME/EPP) não pode ser enviado (E0162)."""
    s = sample()
    stale = replace(s.issuer, simples_option="2", tax_regime="1", total_tax_sn_percent=Decimal("6.00"))
    root = build_dps_element(replace(s, issuer=stale))
    assert root.find(f".//{q('regApTribSN')}") is None and root.find(f".//{q('pTotTribSN')}") is None


def test_mei_tottrib_indtottrib_zero_e_unico():
    root = build_dps_element(mei_sample())
    assert children(root, f".//{q('totTrib')}") == ["indTotTrib"]
    assert root.find(f".//{q('indTotTrib')}").text == "0"
    for proibido in ("pTotTribSN", "pAliq", "tribFed", "vDedRed"):
        assert root.find(f".//{q(proibido)}") is None


def test_mei_tpretissqn_1_sem_paliq():
    root = build_dps_element(mei_sample())
    assert root.find(f".//{q('tpRetISSQN')}").text == "1" and root.find(f".//{q('pAliq')}") is None


def test_mei_com_retencao_e_recusado_no_builder():
    s = mei_sample()
    retido = replace(s.service, issqn_withholding_type="2", issqn_rate=Decimal("3.06"))
    with pytest.raises(ValueError, match="MEI não pode ter ISSQN retido"):
        build_dps_xml(replace(s, service=retido))


def test_xsd_recusa_tottrib_ambiguo_ou_vazio():
    """A choice do XSD protege contra regressão do ramo: dois filhos ou nenhum são recusados."""
    root = build_dps_element(mei_sample())
    tot = root.find(f".//{q('totTrib')}")
    ambiguous = etree.SubElement(tot, f"{{{NFSE_NS}}}pTotTribSN")
    ambiguous.text = "0.00"
    assert validate_xml(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
    tot.clear()
    assert validate_xml(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))


def test_mei_deterministico():
    assert build_dps_xml(mei_sample()) == build_dps_xml(mei_sample())


# ---------------------------------------------------------------- ME/EPP (ENTHUS) inalterada
def test_me_epp_continua_igual():
    root = build_dps_element(sample())
    base = f"{q('infDPS')}/{q('prest')}/{q('regTrib')}"
    assert children(root, base) == ["opSimpNac", "regApTribSN", "regEspTrib"]
    assert children(root, f".//{q('totTrib')}") == ["pTotTribSN"]
    assert root.find(f".//{q('pTotTribSN')}").text == "6.00"
    assert root.find(f".//{q('indTotTrib')}") is None


# ---------------------------------------------------------------- regras de negócio (business_errors)
def _issuer(db) -> IssuerCompany:
    return db.scalars(select(IssuerCompany)).first()


def _fields(errors):
    return {e["field"] for e in errors}


def _set_regime(issuer, simples, regime, tot=Decimal("6.00")):
    issuer.simples_option, issuer.tax_regime, issuer.total_tax_sn_percent = simples, regime, tot


@pytest.mark.parametrize(
    ("simples", "regime", "bloqueia"),
    [
        ("3", "1", False),  # ME/EPP com apuração pelo SN: a ENTHUS
        ("3", "2", True),  # ISS fora do SN
        ("3", "3", True),
        ("3", None, True),
        ("1", None, True),  # não optante
        ("1", "1", True),
        ("2", None, False),  # MEI
        ("2", "1", False),  # MEI com dado antigo no regime: ignorado, não bloqueia
        ("2", "3", False),
    ],
)
def test_matriz_de_regimes(seeded, simples, regime, bloqueia):
    issuer = _issuer(seeded)
    _set_regime(issuer, simples, regime, None if simples != "3" else Decimal("6.00"))
    seeded.flush()
    pi, _ = _scenarios(seeded)["cnpj_sem_retencao"]
    assert ("emitente.simples_option" in _fields(dps_factory.business_errors(pi, issuer))) is bloqueia


def test_mei_com_regime_especial_bloqueia(seeded):
    issuer = _issuer(seeded)
    _set_regime(issuer, "2", None, None)
    issuer.special_tax_regime = "5"
    pi, _ = _scenarios(seeded)["cnpj_sem_retencao"]
    assert "emitente.special_tax_regime" in _fields(dps_factory.business_errors(pi, issuer))


def test_mei_sem_retencao_valida_ponta_a_ponta(seeded, settings):
    issuer = _issuer(seeded)
    _set_regime(issuer, "2", None, None)
    seeded.flush()
    pi, number = _scenarios(seeded)["cnpj_sem_retencao"]
    assert dps_factory.business_errors(pi, issuer, today=date(2026, 11, 9)) == []
    assert dps_factory.preview_xsd_errors(pi, issuer, settings) == []
    w = dps_factory.project_withholding(pi, issuer)
    assert (w.withheld, w.amount, w.net) == (False, None, pi.amount)


def test_mei_cliente_retentor_gera_erro_unico(seeded):
    issuer = _issuer(seeded)
    issuer.issqn_sn_rate_percent = Decimal("3.06")
    _set_regime(issuer, "2", None, None)
    seeded.flush()
    pi, _ = _scenarios(seeded)["cnpj_iss_retido"]
    errors = dps_factory.business_errors(pi, issuer, today=date(2026, 11, 9))
    assert [e["field"] for e in errors] == ["cliente.issqn_withheld"]
    assert "MEI" in errors[0]["message"]
    # a projeção de retenção não é mostrada para MEI
    assert dps_factory.project_withholding(pi, issuer).withheld is False


def test_enthus_com_retencao_continua_valida(seeded):
    """Contraprova: ME/EPP + cliente retentor + alíquota = sem erros; sem alíquota = o erro de sempre."""
    issuer = _issuer(seeded)
    issuer.issqn_sn_rate_percent = Decimal("3.06")
    seeded.flush()
    pi, _ = _scenarios(seeded)["cnpj_iss_retido"]
    assert dps_factory.business_errors(pi, issuer, today=date(2026, 11, 9)) == []
    issuer.issqn_sn_rate_percent = None
    assert "emitente.issqn_sn_rate_percent" in _fields(dps_factory.business_errors(pi, issuer))


def test_issuer_missing_fields_do_mei(seeded):
    issuer = _issuer(seeded)
    _set_regime(issuer, "2", None, None)
    assert client_service.issuer_missing_fields(issuer) == []
    _set_regime(issuer, "3", None, Decimal("6.00"))
    assert client_service.issuer_missing_fields(issuer) == ["tax_regime"]
    _set_regime(issuer, "3", "1", None)
    assert client_service.issuer_missing_fields(issuer) == ["total_tax_sn_percent"]
    _set_regime(issuer, "2", None, None)
    issuer.dps_series = "0"
    assert client_service.issuer_missing_fields(issuer) == ["dps_series"]


# ---------------------------------------------------------------- MEI no leiaute NT 009 (produção restrita desde 20/10/2026)
def test_mei_no_leiaute_nt009_e_o_atual_mais_as_duas_mudancas_e_valida_no_xsd_novo():
    """finNFSe=0 após tpEmit e xDescServ por último em cServ; o restante da DPS do MEI não muda.

    Vale só para o esquema XML: as regras de negócio da SEFIN para o MEI em homologação continuam em aberto (T064).
    """
    from app.core.config import Settings
    from tests.unit.test_dps_layout_nt009 import _como_nt009

    s = mei_sample()
    antigo = build_dps_xml(s)
    novo = build_dps_xml(replace(s, layout="nt009"))
    assert novo == _como_nt009(antigo)
    cfg = Settings(nfse_dps_layout="nt009")
    assert validate_xml(novo, cfg.xsd_dir / "DPS_v1.01.xsd") == []
    root = etree.fromstring(novo)
    assert root.find(f".//{q('regApTribSN')}") is None and root.find(f".//{q('pTotTribSN')}") is None
    assert children(root, f".//{q('totTrib')}") == ["indTotTrib"]
    assert root.find(f"{q('infDPS')}/{q('finNFSe')}").text == "0"
