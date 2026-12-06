"""Leiaute NT 009 da DPS (XSD da produção restrita de 20/10/2026) x leiaute atual de produção (NT 004).

Contexto (19/11/2026): a produção restrita da SEFIN passou a validar a DPS contra um XSD em que `finNFSe` é obrigatório
em infDPS (logo depois de tpEmit) e `xDescServ` é o último elemento de cServ; a DPS no leiaute antigo é rejeitada com
E1235. A produção real continua no XSD v1.01 de 09/02/2026 até a virada anunciada pela SEFIN (prevista para 01/12/2026).

Garantias deste arquivo:
  * o leiaute de PRODUÇÃO (nt004) não muda: `auto` em produção resolve para nt004 e a DPS é a do golden da v0.3.0;
  * o leiaute nt009 é exatamente o nt004 + as duas mudanças do XSD novo (derivado do golden, não digitado à mão);
  * cada leiaute só valida no seu próprio XSD (a DPS antiga reproduz o erro do servidor).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from lxml import etree
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.models import IssuerCompany, NfseIssue
from app.services import dps_factory
from app.services.dps_xml_service import NFSE_NS, build_dps_xml, serialize
from app.services.xsd_validation_service import validate_xml

from ..integration.test_api_flow import by_client, generate, issue, validate
from .test_dps_golden import DH_EMI, GOLDEN_DIR, _scenarios

NS = {"n": NFSE_NS}
CENARIOS = ["cnpj_sem_retencao", "cnpj_iss_retido", "tomador_cpf", "descricao_longa"]


def _xsd(settings: Settings):
    return settings.xsd_dir / f"DPS_v{settings.nfse_layout_version}.xsd"


def _build_many(db, name: str, *all_settings: Settings) -> list[bytes]:
    """Gera a DPS do cenário (mesmo pré-emissão/número) uma vez por configuração de leiaute."""
    issuer = db.scalars(select(IssuerCompany)).first()
    issuer.issqn_sn_rate_percent = Decimal("3.06")
    issuer.municipal_registration = None
    db.flush()
    pi, number = _scenarios(db)[name]
    assert dps_factory.business_errors(pi, issuer, today=date(2026, 11, 9)) == []
    return [
        build_dps_xml(
            dps_factory.build_dps_data(pi, issuer, cfg, series=issuer.dps_series, number=number, dh_emi=DH_EMI)
        )
        for cfg in all_settings
    ]


def _build(db, settings: Settings, name: str) -> bytes:
    return _build_many(db, name, settings)[0]


def _como_nt009(xml_nt004: bytes) -> bytes:
    """Aplica ao XML do leiaute atual SOMENTE as três mudanças do XSD novo (finNFSe, indDest, xDescServ no fim)."""
    root = etree.fromstring(xml_nt004)
    inf = root.find("n:infDPS", NS)
    fin = etree.Element(f"{{{NFSE_NS}}}finNFSe")
    fin.text = "0"
    inf.find("n:tpEmit", NS).addnext(fin)
    ind = etree.Element(f"{{{NFSE_NS}}}indDest")
    ind.text = "0"
    inf.find("n:toma", NS).addnext(ind)
    cserv = inf.find("n:serv/n:cServ", NS)
    desc = cserv.find("n:xDescServ", NS)
    cserv.remove(desc)
    cserv.append(desc)
    return serialize(root)


# ------------------------------------------------------------------ resolução da configuração
@pytest.mark.parametrize(
    ("env", "layout", "esperado"),
    [
        ("homologacao", "auto", "nt009"),  # produção restrita já exige o leiaute novo
        ("producao", "auto", "nt004"),  # a PRODUÇÃO só muda quando alguém decide
        ("producao", "nt009", "nt009"),  # a virada é um ato explícito (NFSE_DPS_LAYOUT=nt009)
        ("producao", "nt004", "nt004"),
        ("homologacao", "nt004", "nt004"),  # permite repetir o comportamento antigo na homologação
    ],
)
def test_resolucao_do_leiaute(env, layout, esperado):
    extra = {"nfse_production_confirmed": True, "nfse_provider": "sefin"} if env == "producao" else {}
    s = Settings(nfse_env=env, nfse_dps_layout=layout, **extra)
    assert s.dps_layout == esperado
    assert s.xsd_dir.name == ("v1.01-prodrest-20261124" if esperado == "nt009" else "v1.01")
    assert s.xsd_tag == ("nt009" if esperado == "nt009" else "v1.01")
    assert len(s.xsd_tag) <= 10  # cabe em nfse_issues.xsd_version (String(10))
    assert _xsd(s).is_file()


def test_padrao_sem_variavel_em_producao_continua_no_leiaute_atual(monkeypatch):
    """Quem não tem NFSE_DPS_LAYOUT no .env.prod (a produção de hoje) fica no leiaute NT 004."""
    monkeypatch.delenv("NFSE_DPS_LAYOUT", raising=False)
    s = Settings(nfse_env="producao", nfse_production_confirmed=True, nfse_provider="sefin")
    assert s.nfse_dps_layout == "auto" and s.dps_layout == "nt004"


def test_valor_invalido_e_recusado():
    with pytest.raises(ValueError):
        Settings(nfse_dps_layout="nt010")


# ------------------------------------------------------------------ conteúdo da DPS
@pytest.mark.parametrize("name", CENARIOS)
def test_nt004_nao_mudou_e_nao_tem_finnfse(seeded, settings, name):
    s4 = settings.model_copy(update={"nfse_dps_layout": "nt004"})
    xml = _build(seeded, s4, name)
    assert xml == (GOLDEN_DIR / f"{name}.xml").read_bytes()  # idêntico à v0.3.0
    assert b"finNFSe" not in xml
    assert validate_xml(xml, _xsd(s4)) == []


@pytest.mark.parametrize("name", CENARIOS)
def test_nt009_valida_no_xsd_novo_e_difere_do_atual_so_nas_duas_mudancas(seeded, settings, name):
    s9 = settings.model_copy(update={"nfse_dps_layout": "nt009"})
    xml = _build(seeded, s9, name)
    assert validate_xml(xml, _xsd(s9)) == []
    golden_nt004 = (GOLDEN_DIR / f"{name}.xml").read_bytes()
    assert xml == _como_nt009(golden_nt004)  # byte a byte: golden da v0.3.0 + finNFSe + xDescServ no fim
    root = etree.fromstring(xml)
    filhos = [etree.QName(c).localname for c in root.find("n:infDPS", NS)]
    assert filhos[filhos.index("tpEmit") + 1] == "finNFSe"
    assert root.find("n:infDPS/n:finNFSe", NS).text == "0"
    assert filhos[filhos.index("toma") + 1] == "indDest" and root.find("n:infDPS/n:indDest", NS).text == "0"
    cserv = [etree.QName(c).localname for c in root.find("n:infDPS/n:serv/n:cServ", NS)]
    assert cserv[-1] == "xDescServ" and cserv[0] == "cTribNac"


def test_cada_leiaute_so_valida_no_proprio_xsd(seeded, settings):
    s4 = settings.model_copy(update={"nfse_dps_layout": "nt004"})
    s9 = settings.model_copy(update={"nfse_dps_layout": "nt009"})
    antigo, novo = _build_many(seeded, "cnpj_sem_retencao", s4, s9)
    # A DPS atual no XSD novo reproduz o erro que a SEFIN devolveu em 19/11/2026 (E1235).
    erros = validate_xml(antigo, _xsd(s9))
    assert erros and "cLocEmi" in erros[0].message and "finNFSe" in erros[0].message
    # E a nova NÃO é aceita pelo XSD de produção de hoje: por isso o leiaute é escolhido por configuração.
    erros = validate_xml(novo, _xsd(s4))
    assert erros and "finNFSe" in erros[0].message


def test_nt009_ordem_dos_filhos_de_cserv_com_nbs(seeded, settings):
    """cNBS (do modelo de serviço) vem antes de xDescServ no leiaute novo."""
    s9 = settings.model_copy(update={"nfse_dps_layout": "nt009"})
    xml = _build(seeded, s9, "cnpj_sem_retencao")
    nomes = [etree.QName(c).localname for c in etree.fromstring(xml).find("n:infDPS/n:serv/n:cServ", NS)]
    assert nomes == ["cTribNac", "cNBS", "xDescServ"]


# ------------------------------------------------------------------ fluxo completo com o provedor simulado
@pytest.fixture
def leiaute_nt009(monkeypatch):
    monkeypatch.setenv("NFSE_DPS_LAYOUT", "nt009")
    get_settings.cache_clear()
    try:
        yield get_settings()
    finally:
        monkeypatch.setenv("NFSE_DPS_LAYOUT", "nt004")
        get_settings.cache_clear()


def test_emissao_completa_no_leiaute_nt009(auth_api, leiaute_nt009, db):
    assert leiaute_nt009.dps_layout == "nt009"
    sysinfo = auth_api.get("/api/system").json()
    assert sysinfo["dps_layout"] == "nt009" and sysinfo["xsd_version"] == "v1.01-prodrest-20261124"

    alfa = by_client(generate(auth_api)["items"], "ALFA")
    assert validate(auth_api, alfa["id"])["valid"] is True  # validação local já usa o XSD novo
    res = issue(auth_api, alfa["id"])
    item = res["results"][0]
    assert item["ok"] and item["status"] == "EMITIDO", item

    row = db.scalars(select(NfseIssue)).one()
    assert row.xsd_version == "nt009"
    dps = auth_api.get(f"/api/issues/{row.id}/xml/dps")
    assert dps.status_code == 200
    assert b"<finNFSe>0</finNFSe>" in dps.content
    assert validate_xml(dps.content, _xsd(leiaute_nt009)) == []  # o que foi ENVIADO (assinado) valida no XSD novo


def test_emissao_completa_no_leiaute_atual_continua_igual(auth_api, db):
    """Sem NFSE_DPS_LAYOUT=nt009 (a produção de hoje): nada de finNFSe e rótulo v1.01."""
    alfa = by_client(generate(auth_api)["items"], "ALFA")
    validate(auth_api, alfa["id"])
    assert issue(auth_api, alfa["id"])["results"][0]["ok"]
    row = db.scalars(select(NfseIssue)).one()
    assert row.xsd_version == "v1.01"
    assert b"finNFSe" not in auth_api.get(f"/api/issues/{row.id}/xml/dps").content


# ------------------------------------------------------------------ a virada precisa chegar ao container
def test_compose_repassa_nfse_dps_layout_ao_backend():
    """Sem esta variável em `environment:` do compose, NFSE_DPS_LAYOUT no .env.prod nunca chegaria ao backend."""
    import re
    from pathlib import Path

    compose = (Path(__file__).resolve().parents[3] / "docker-compose.yml").read_text(encoding="utf-8")
    assert re.search(
        r"^\s+NFSE_DPS_LAYOUT:\s*\$\{NFSE_DPS_LAYOUT:-auto\}\s*$", compose, re.M
    ), "docker-compose.yml precisa repassar NFSE_DPS_LAYOUT (padrão auto) ao serviço backend."


# ------------------------------------------------------------------ cadeia completa da PRODUÇÃO
@pytest.mark.parametrize("name", CENARIOS)
def test_producao_sem_variavel_gera_a_dps_da_v030(seeded, monkeypatch, name):
    """Sem NFSE_DPS_LAYOUT -> auto -> nt004 -> DPS idêntica ao golden da v0.3.0 (a única diferença é tpAmb=1)."""
    monkeypatch.delenv("NFSE_DPS_LAYOUT", raising=False)
    prod = Settings(nfse_env="producao", nfse_production_confirmed=True, nfse_provider="sefin")
    assert prod.tp_amb == "1" and prod.dps_layout == "nt004" and prod.xsd_dir.name == "v1.01"
    xml = _build(seeded, prod, name)
    golden = (GOLDEN_DIR / f"{name}.xml").read_bytes()
    assert golden.count(b"<tpAmb>2</tpAmb>") == 1
    assert xml == golden.replace(b"<tpAmb>2</tpAmb>", b"<tpAmb>1</tpAmb>")
    assert b"finNFSe" not in xml
    assert validate_xml(xml, _xsd(prod)) == []


# ------------------------------------------------------------------ valor digitado no .env
@pytest.mark.parametrize(
    ("bruto", "esperado"),
    [
        ("", "auto"),
        ("   ", "auto"),
        ("Auto", "auto"),
        ("NT009", "nt009"),
        (" nt009 ", "nt009"),
        ('"nt009"', "nt009"),
        ("'nt004'", "nt004"),
    ],
)
def test_valor_do_leiaute_e_normalizado(bruto, esperado, monkeypatch):
    assert Settings(nfse_dps_layout=bruto).nfse_dps_layout == esperado
    monkeypatch.setenv("NFSE_DPS_LAYOUT", bruto)  # o mesmo vindo do ambiente (compose / .env.prod)
    assert Settings().nfse_dps_layout == esperado


@pytest.mark.parametrize("bruto", ["nt010", "nt-009", "novo", "1"])
def test_valor_desconhecido_continua_recusado(bruto):
    with pytest.raises(ValueError):
        Settings(nfse_dps_layout=bruto)


def test_health_informa_o_leiaute_em_uso(api):
    body = api.get("/api/health").json()
    assert body["dps_layout"] == "nt004"  # a suíte fixa nt004 (conftest.py)
    assert body["status"] == "ok" and body["version"]


# ------------------------------------------------------------------ release 2 (XSD de produção restrita de 24/11/2026)
def test_leiaute_novo_sem_inddest_e_recusado_pelo_xsd_de_24_11(seeded, settings):
    """Reproduz o que passou a acontecer na produção restrita em 24/11: sem indDest a DPS é inválida."""
    s9 = settings.model_copy(update={"nfse_dps_layout": "nt009"})
    xml = _build(seeded, s9, "cnpj_sem_retencao")
    root = etree.fromstring(xml)
    inf = root.find("n:infDPS", NS)
    inf.remove(inf.find("n:indDest", NS))
    erros = validate_xml(serialize(root), _xsd(s9))
    assert erros and "indDest" in erros[0].message and "serv" in erros[0].message
