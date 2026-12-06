"""Leiaute adaptativo da DPS (NFSE_DPS_LAYOUT=auto): a produção emite antes E depois da virada da SEFIN sem troca manual.

Cenário real: a SEFIN vai trocar o esquema da DPS (NT 004 -> NT 009) numa data que ainda não tem cronograma formal. Com `auto`,
se a SEFIN rejeitar a DPS por esquema (E1235 citando finNFSe/xDescServ), o emissor reenvia a MESMA DPS (mesmo nDPS) uma vez
no outro leiaute e lembra o que funcionou. Erro de esquema é barrado antes de qualquer processamento: nunca gera NFS-e.

O mock da SEFIN simula o servidor (`schema_layout`). A produção sem a variável começa em nt004: aqui isso é obtido com
`set_runtime_dps_layout("nt004")`, porque a suíte roda em homologação (cujo padrão é nt009).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import Settings, get_runtime_dps_layout, get_settings, set_runtime_dps_layout
from app.integrations.sefin.adapter import IssueResult, RejectionItem
from app.integrations.sefin.mock import get_mock_provider
from app.models import AuditEvent, DpsSequence, NfseIssue

from ..integration.test_api_flow import by_client, generate, issue, validate
from .test_dps_layout_nt009 import _como_nt009


@pytest.fixture
def auto(monkeypatch):
    """NFSE_DPS_LAYOUT=auto (o padrão do .env.prod de hoje, que não define a variável)."""
    monkeypatch.setenv("NFSE_DPS_LAYOUT", "auto")
    get_settings.cache_clear()
    set_runtime_dps_layout(None)
    try:
        yield get_settings()
    finally:
        monkeypatch.setenv("NFSE_DPS_LAYOUT", "nt004")
        get_settings.cache_clear()
        set_runtime_dps_layout(None)


def _pronta(auth_api, nome: str) -> int:
    item = by_client(generate(auth_api)["items"], nome)
    assert validate(auth_api, item["id"])["valid"] is True
    return item["id"]


def _issue_row(db) -> NfseIssue:
    db.expire_all()
    return db.scalars(select(NfseIssue).order_by(NfseIssue.id)).first()


def _xml_salvo(settings: Settings, ref: str) -> bytes:
    return (Path(settings.xml_storage_dir) / ref).read_bytes()


# ------------------------------------------------------------------ estado em memória
def test_estado_aprendido_so_vale_com_auto():
    prod = dict(nfse_env="producao", nfse_production_confirmed=True, nfse_provider="sefin")
    set_runtime_dps_layout("nt009")
    try:
        assert Settings(nfse_dps_layout="auto", **prod).dps_layout == "nt009"
        assert Settings(nfse_dps_layout="auto", **prod).xsd_dir.name == "v1.01-prodrest-20261124"
        assert Settings(nfse_dps_layout="nt004", **prod).dps_layout == "nt004"  # fixo ignora o aprendido
        set_runtime_dps_layout(None)
        assert Settings(nfse_dps_layout="auto", **prod).dps_layout == "nt004"  # padrão da produção
        assert Settings(nfse_dps_layout="auto").dps_layout == "nt009"  # padrão da homologação
    finally:
        set_runtime_dps_layout(None)
    with pytest.raises(ValueError):
        set_runtime_dps_layout("nt010")


# ------------------------------------------------------------------ produção ANTES da virada
def test_antes_da_virada_emite_no_leiaute_atual_sem_retentativa(auth_api, auto, db):
    set_runtime_dps_layout("nt004")  # = padrão da produção sem a variável
    mock = get_mock_provider()
    mock.schema_layout = "nt004"
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert item["ok"] and item["status"] == "EMITIDO"
    assert len(mock.calls) == 1  # nenhuma retentativa
    row = _issue_row(db)
    assert row.attempts == 1 and row.xsd_version == "v1.01"
    assert b"finNFSe" not in _xml_salvo(auto, row.dps_xml_storage_ref)
    assert get_runtime_dps_layout() == "nt004"


# ------------------------------------------------------------------ a virada acontece
def test_virada_da_sefin_reenvia_a_mesma_dps_no_leiaute_novo_e_lembra(auth_api, auto, db):
    set_runtime_dps_layout("nt004")
    mock = get_mock_provider()
    mock.schema_layout = "nt009"  # a SEFIN trocou o esquema
    pid1 = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid1)["results"][0]

    assert item["ok"] and item["status"] == "EMITIDO", item
    row = _issue_row(db)
    assert mock.calls == [row.dps_id, row.dps_id]  # 1ª rejeitada por esquema, 2ª aceita: MESMA DPS (mesmo Id/nDPS)
    assert row.attempts == 2 and row.xsd_version == "nt009"
    seq = db.scalars(select(DpsSequence)).one()
    assert seq.next_number == row.dps_number + 1  # um único número consumido
    final = _xml_salvo(auto, row.dps_xml_storage_ref)
    assert b"<finNFSe>0</finNFSe>" in final  # o reenviado é o do leiaute novo
    rejeitada = (
        Path(auto.xml_storage_dir)
        / "dps"
        / "/".join(row.dps_xml_storage_ref.split("/")[1:2])
        / (f"{row.dps_id}-nt004-rejeitada.xml")
    )
    assert rejeitada.is_file() and b"finNFSe" not in rejeitada.read_bytes()  # evidência do que foi rejeitado
    # MESMA DPS (dhEmi, valores, tomador, Id): o reenviado é o rejeitado só com as duas mudanças do leiaute novo
    assert final == _como_nt009(rejeitada.read_bytes())
    db.expire_all()
    retry = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "issue.layout_retry")).all()
    assert len(retry) == 1 and retry[0].metadata_json["from"] == "nt004" and retry[0].metadata_json["to"] == "nt009"
    assert (
        "E1235" in retry[0].metadata_json["first_rejection"] and "finNFSe" in retry[0].metadata_json["first_rejection"]
    )
    assert get_runtime_dps_layout() == "nt009"  # lembrou

    # a próxima nota já sai direto no leiaute novo: uma única chamada, sem rejeição
    antes = len(mock.calls)
    pid2 = _pronta_segunda(auth_api)
    assert issue(auth_api, pid2)["results"][0]["ok"]
    assert len(mock.calls) == antes + 1
    ultima = db.scalars(select(NfseIssue).order_by(NfseIssue.id.desc())).first()
    db.refresh(ultima)
    assert ultima.attempts == 1 and ultima.xsd_version == "nt009"


def _pronta_segunda(auth_api) -> int:
    item = by_client(auth_api.get("/api/pre-issues", params={"competence": _competencia()}).json(), "BETA")
    assert validate(auth_api, item["id"])["valid"] is True
    return item["id"]


def _competencia() -> str:
    from tests.integration.test_api_flow import COMP

    return COMP


def test_sefin_que_volta_ao_leiaute_antigo_tambem_e_acompanhada(auth_api, auto, db):
    set_runtime_dps_layout("nt009")  # estávamos no novo
    mock = get_mock_provider()
    mock.schema_layout = "nt004"  # e a SEFIN voltou atrás
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert item["ok"] and item["status"] == "EMITIDO"
    assert len(mock.calls) == 2
    assert _issue_row(db).xsd_version == "v1.01"
    assert get_runtime_dps_layout() == "nt004"


# ------------------------------------------------------------------ limites de segurança
def test_leiaute_fixo_nunca_tenta_o_outro(auth_api, db, settings):
    assert settings.nfse_dps_layout == "nt004"  # conftest: fixo
    mock = get_mock_provider()
    mock.schema_layout = "nt009"
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert not item["ok"] and item["status"] == "REJEITADO"
    assert item["errors"][0]["code"] == "E1235"
    assert len(mock.calls) == 1  # sem retentativa
    row = _issue_row(db)
    assert row.attempts == 1 and row.rejection_code == "E1235"
    assert get_runtime_dps_layout() is None


def test_retentativa_unica_e_estado_nao_muda_se_as_duas_forem_rejeitadas(auth_api, auto, db, monkeypatch):
    set_runtime_dps_layout("nt004")
    mock = get_mock_provider()
    rejeicao = IssueResult(
        success=False,
        http_status=400,
        rejections=[
            RejectionItem(
                "E1235",
                "Falha no esquema XML do DF-e.",
                "The element 'infDPS' has invalid child element 'cLocEmi'. List of possible elements expected: 'cMotivoEmisTI, finNFSe'",
            )
        ],
    )
    monkeypatch.setattr(mock, "issue", lambda xml, correlation_id: (mock.calls.append("x"), rejeicao)[1])
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert not item["ok"] and item["status"] == "REJEITADO"
    assert len(mock.calls) == 2  # original + UMA retentativa, nunca em laço
    assert get_runtime_dps_layout() == "nt004"  # nada foi "aprendido"
    assert _issue_row(db).rejection_code == "E1235"


@pytest.mark.parametrize(
    ("codigo", "complemento"),
    [
        ("E1235", "The element 'cServ' has invalid child element 'cTribNac'. List of possible elements expected: 'x'"),
        ("E0600", "alíquota proibida; finNFSe citado de passagem"),
        ("E9999", "finNFSe"),
        (
            "E1235",
            "Element 'xDescServ': [facet 'maxLength'] The value has a length of '2100'; this exceeds the allowed maximum.",
        ),
        ("E1235", "Element 'finNFSe': [facet 'enumeration'] The value '5' is not an element of the set {'0'}."),
    ],
)
def test_outras_rejeicoes_nao_disparam_retentativa(auth_api, auto, db, monkeypatch, codigo, complemento):
    set_runtime_dps_layout("nt004")
    mock = get_mock_provider()
    rejeicao = IssueResult(
        success=False, http_status=400, rejections=[RejectionItem(codigo, "Rejeição qualquer.", complemento)]
    )
    monkeypatch.setattr(mock, "issue", lambda xml, correlation_id: (mock.calls.append("x"), rejeicao)[1])
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert not item["ok"] and item["status"] == "REJEITADO"
    assert len(mock.calls) == 1
    assert _issue_row(db).attempts == 1


def test_timeout_nao_vira_retentativa_de_leiaute(auth_api, auto, db):
    """Incerteza (timeout) continua indo para a conciliação: o reenvio de leiaute só vale para erro de ESQUEMA."""
    set_runtime_dps_layout("nt004")
    mock = get_mock_provider()
    mock.schema_layout = "nt004"
    item_id = by_client(generate(auth_api)["items"], "GAMA")["id"]
    auth_api.put(f"/api/pre-issues/{item_id}", json={"description": "Serviço [MOCK-TIMEOUT]"})
    assert validate(auth_api, item_id)["valid"] is True

    item = issue(auth_api, item_id)["results"][0]

    assert not item["ok"]
    assert len(mock.calls) == 1
    assert _issue_row(db).status.value == "PENDENTE_CONCILIACAO"


def test_dps_reenviada_no_outro_leiaute_e_assinada_com_o_certificado(auth_api, auto, cert_files, monkeypatch, db):
    """A DPS do outro leiaute é reassinada (a assinatura cobre o infDPS): o XML reenviado precisa ter assinatura válida."""
    from app.services.xml_signer import verify_xml_signature

    pfx, pwd = cert_files
    monkeypatch.setenv("NFSE_CERT_PATH", str(pfx))
    monkeypatch.setenv("NFSE_CERT_PASSWORD_FILE", str(pwd))
    get_settings.cache_clear()
    set_runtime_dps_layout("nt004")
    mock = get_mock_provider()
    mock.schema_layout = "nt009"
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert item["ok"] and item["status"] == "EMITIDO", item
    assert len(mock.calls) == 2
    row = _issue_row(db)
    assert row.attempts == 2
    xml = auth_api.get(f"/api/issues/{row.id}/xml/dps").content
    assert b"<finNFSe>0</finNFSe>" in xml and verify_xml_signature(xml)
    # adulterar o conteúdo reenviado invalida a assinatura (prova que a assinatura é do XML novo)
    assert not verify_xml_signature(xml.replace(b"<finNFSe>0</finNFSe>", b"<finNFSe>1</finNFSe>"))


# ------------------------------------------------------------------ texto real devolvido pela SEFIN em 19/11/2026
RESPOSTA_REAL_SEFIN = RejectionItem(
    code="E1235",
    description="Falha no esquema XML do DF-e.",
    complement=(
        "The element 'infDPS' in namespace 'http://www.sped.fazenda.gov.br/nfse' has invalid child element 'cLocEmi' in "
        "namespace 'http://www.sped.fazenda.gov.br/nfse'. List of possible elements expected: 'cMotivoEmisTI, finNFSe' in "
        "namespace 'http://www.sped.fazenda.gov.br/nfse'."
    ),
)


def test_detecta_o_texto_real_da_rejeicao_da_sefin(auto, db):
    from app.services.issue_service import IssueService

    svc = IssueService(db, settings=auto)
    real = IssueResult(success=False, http_status=400, rejections=[RESPOSTA_REAL_SEFIN])
    assert svc._is_layout_mismatch(real) is True
    # sucesso nunca é "incompatibilidade"
    assert svc._is_layout_mismatch(IssueResult(success=True)) is False
    # e com leiaute fixo a adaptação fica desligada, mesmo com o texto real
    fixo = IssueService(db, settings=Settings(**{**auto.model_dump(), "nfse_dps_layout": "nt004"}))
    assert fixo._is_layout_mismatch(real) is False


def test_criterio_de_deteccao_so_aceita_erro_de_estrutura(auto, db):
    from app.services.issue_service import IssueService

    svc = IssueService(db, settings=auto)

    def e1235(texto: str) -> IssueResult:
        return IssueResult(success=False, rejections=[RejectionItem("E1235", "Falha no esquema XML do DF-e.", texto)])

    ns = "http://www.sped.fazenda.gov.br/nfse"
    # estrutura: o servidor espera o outro leiaute (as duas mudanças da NT 009)
    assert svc._is_layout_mismatch(
        e1235(f"The element 'cServ' in namespace '{ns}' has invalid child element 'cNBS'. expected: 'xDescServ'")
    )
    assert svc._is_layout_mismatch(
        e1235("The element 'infDPS' has invalid child element 'finNFSe'. expected: 'cMotivoEmisTI, cLocEmi'")
    )
    assert svc._is_layout_mismatch(
        e1235("The element 'infDPS' has incomplete content. List of possible elements expected: 'finNFSe'")
    )
    # release 2: o servidor que exige indDest reclama do serv fora de lugar
    assert svc._is_layout_mismatch(
        e1235("The element 'infDPS' has invalid child element 'serv'. List of possible elements expected: 'indDest'")
    )
    # valor de campo / outro elemento: trocar de leiaute não resolve
    assert not svc._is_layout_mismatch(
        e1235("Element 'xDescServ': [facet 'maxLength'] The value has a length of '2100'.")
    )
    assert not svc._is_layout_mismatch(e1235("The element 'prest' has invalid child element 'xNome'. expected: 'fone'"))
    # E1235 com descrição citando o campo mas sem complemento estrutural
    assert not svc._is_layout_mismatch(
        IssueResult(success=False, rejections=[RejectionItem("E1235", "Campo finNFSe inválido", None)])
    )


# ------------------------------------------------------------------ ramos de falha da retentativa
@pytest.fixture
def virada(auto):
    """Produção antes da virada: o emissor usa nt004 e a SEFIN já exige nt009."""
    set_runtime_dps_layout("nt004")
    mock = get_mock_provider()
    mock.schema_layout = "nt009"
    return mock


def test_falha_ao_validar_o_outro_leiaute_mantem_a_rejeicao_original_sem_reenviar(auth_api, virada, db, monkeypatch):
    from app.services import issue_service
    from app.services.xsd_validation_service import XsdError

    original = issue_service.validate_xml

    def validar(xml, xsd_path=None):
        if xsd_path is not None:  # só a retentativa passa o XSD do outro leiaute
            return [XsdError(1, None, "falha simulada no XSD do outro leiaute")]
        return original(xml)

    monkeypatch.setattr(issue_service, "validate_xml", validar)
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert not item["ok"] and item["status"] == "REJEITADO" and item["errors"][0]["code"] == "E1235"
    assert len(virada.calls) == 1  # nada foi reenviado
    row = _issue_row(db)
    assert row.attempts == 1 and row.rejection_code == "E1235"
    assert get_runtime_dps_layout() == "nt004"


def test_falha_ao_assinar_a_dps_do_outro_leiaute_nao_reenvia(auth_api, virada, db, monkeypatch):
    from app.services.certificate_service import CertificateError
    from app.services.issue_service import IssueService

    original = IssueService._sign
    chamadas = {"n": 0}

    def assinar(self, xml, *args):
        chamadas["n"] += 1
        if chamadas["n"] > 1:  # a 1ª assinatura (fase A) funciona; a da retentativa falha
            raise CertificateError("certificado indisponível (simulado)")
        return original(self, xml, *args)

    monkeypatch.setattr(IssueService, "_sign", assinar)
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert not item["ok"] and item["status"] == "REJEITADO"
    assert len(virada.calls) == 1  # uma DPS não assinada NUNCA é reenviada
    assert _issue_row(db).attempts == 1
    assert get_runtime_dps_layout() == "nt004"


def test_timeout_no_reenvio_vai_para_a_conciliacao_com_a_dps_do_novo_leiaute(auth_api, virada, db, auto, monkeypatch):
    from app.integrations.sefin.errors import ProviderTimeoutError

    original = virada.issue
    n = {"i": 0}

    def issue_fn(xml, correlation_id):
        n["i"] += 1
        if n["i"] == 2:
            raise ProviderTimeoutError("Tempo esgotado (simulado)")
        return original(xml, correlation_id=correlation_id)

    monkeypatch.setattr(virada, "issue", issue_fn)
    pid = _pronta(auth_api, "ALFA")

    item = issue(auth_api, pid)["results"][0]

    assert not item["ok"]
    row = _issue_row(db)
    assert (
        row.status.value == "PENDENTE_CONCILIACAO"
    )  # incerteza: segue a regra de sempre (conciliar, nunca reenviar às cegas)
    assert row.attempts == 2 and row.xsd_version == "nt009"
    assert b"<finNFSe>0</finNFSe>" in _xml_salvo(auto, row.dps_xml_storage_ref)  # o último XML realmente enviado
    assert get_runtime_dps_layout() == "nt004"  # nada foi aprendido sem confirmação da SEFIN


def test_busca_por_chave_nao_descarta_letras():
    """A release 3 da NT 009 coloca um código alfanumérico na chave da NFS-e."""
    from app.api.invoices import _normalize_key

    assert _normalize_key("3170206 2.20000002000198-000 ab9z") == "3170206220000002000198000AB9Z"
    assert _normalize_key("abc123") == "ABC123"
    assert _normalize_key("") == ""
