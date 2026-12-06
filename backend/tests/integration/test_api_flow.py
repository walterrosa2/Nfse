"""Fluxo ponta a ponta via API com provider mock — critérios de aceite do PRD (CA01–CA09)."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.integrations.sefin.mock import get_mock_provider
from app.models import NfseIssue, PreIssue, ServiceModel
from app.services import issuer_service
from app.services.issue_service import IssueService
from app.services.xml_signer import verify_xml_signature

COMP = date.today().strftime("%Y-%m")  # competência corrente (dCompet <= dhEmi)


def generate(api, comp=COMP):
    r = api.post("/api/pre-issues/generate", json={"competence": comp})
    assert r.status_code == 200, r.text
    return r.json()


def by_client(items, fragment):
    return next(i for i in items if fragment in i["client_name"])


def validate(api, pid):
    r = api.post(f"/api/pre-issues/{pid}/validate")
    assert r.status_code == 200, r.text
    return r.json()


def issue(api, *ids):
    r = api.post("/api/issues", json={"pre_issue_ids": list(ids)})
    assert r.status_code == 200, r.text
    return r.json()


def set_description(api, pid, text):
    r = api.put(f"/api/pre-issues/{pid}", json={"description": text})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- CA08 / auth
@pytest.mark.parametrize(
    "path",
    [
        "/api/clients",
        "/api/issues",
        "/api/recurrences",
        "/api/service-models",
        "/api/issuer",
        "/api/system",
        f"/api/pre-issues?competence={COMP}",
    ],
)
def test_ca08_rotas_protegidas(api, path):
    assert api.get(path).status_code == 401


def test_login_logout_me(api, seeded):
    assert api.post("/api/auth/login", json={"email": "admin@enthus.test", "password": "errada"}).status_code == 401
    r = api.post("/api/auth/login", json={"email": "admin@enthus.test", "password": "SenhaForte#2026"})
    assert r.status_code == 200 and "nfse_session" in r.cookies
    assert "httponly" in r.headers["set-cookie"].lower()
    assert api.get("/api/auth/me").json()["email"] == "admin@enthus.test"
    api.post("/api/auth/logout")
    api.cookies.clear()
    assert api.get("/api/auth/me").status_code == 401


def test_rate_limit_login(api, seeded):
    for _ in range(5):
        api.post("/api/auth/login", json={"email": "admin@enthus.test", "password": "x"})
    r = api.post("/api/auth/login", json={"email": "admin@enthus.test", "password": "SenhaForte#2026"})
    assert r.status_code == 429


def test_bearer_token(api, seeded):
    tok = api.post("/api/auth/login", json={"email": "admin@enthus.test", "password": "SenhaForte#2026"}).json()[
        "access_token"
    ]
    api.cookies.clear()
    assert api.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 200


def test_health_e_headers(api):
    r = api.get("/api/health")
    assert r.json()["status"] == "ok" and r.headers["X-Content-Type-Options"] == "nosniff"
    assert len(r.headers["X-Correlation-ID"]) >= 8


# ---------------------------------------------------------------- CA01 / geração
def test_ca01_geracao_unica_e_total_21500(auth_api):
    g1 = generate(auth_api)
    assert g1["created"] == 5 and Decimal(g1["total_suggested"]) == Decimal("21500.00")
    assert all(i["status"] == "AGUARDANDO_REVISAO" for i in g1["items"])  # RF10
    delta = by_client(g1["items"], "DELTA")
    assert delta["description"] == "Processo de formação em IA - Etapa 1 - Treinamentos."
    g2 = generate(auth_api)
    assert g2["created"] == 0 and g2["skipped_existing"] == 5 and len(g2["items"]) == 5


def test_constraint_banco_bloqueia_duplicidade(seeded):
    db = seeded
    generate_service = __import__("app.services.preissue_service", fromlist=["generate"])
    generate_service.generate(db, issuer_service.default(db), COMP)
    pi = db.query(PreIssue).first()
    dup = PreIssue(
        issuer_id=pi.issuer_id,
        recurrence_id=pi.recurrence_id,
        client_id=pi.client_id,
        service_model_id=pi.service_model_id,
        competence_month=COMP,
        competence_date=pi.competence_date,
        amount=pi.amount,
        description="x",
        source=pi.source,
        status=pi.status,
        idempotency_key="outro" * 8,
    )
    db.add(dup)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_competencia_invalida(auth_api):
    assert auth_api.post("/api/pre-issues/generate", json={"competence": "10/2026"}).status_code == 422


# ---------------------------------------------------------------- CA02 / edição
def test_ca02_edicao_persistida_e_reabre_revisao(auth_api):
    items = generate(auth_api)["items"]
    alfa = by_client(items, "ALFA")
    assert validate(auth_api, alfa["id"])["valid"]
    r = auth_api.put(f"/api/pre-issues/{alfa['id']}", json={"amount": "3500.00", "description": "Nova desc"})
    body = r.json()
    assert Decimal(body["amount"]) == Decimal("3500.00") and body["description"] == "Nova desc"
    assert body["status"] == "AGUARDANDO_REVISAO"  # alteração exige nova validação
    assert auth_api.get(f"/api/pre-issues/{alfa['id']}").json()["amount"] == "3500.00"


def test_data_competencia_fora_do_mes(auth_api):
    alfa = by_client(generate(auth_api)["items"], "ALFA")
    r = auth_api.put(f"/api/pre-issues/{alfa['id']}", json={"competence_date": "2020-01-01"})
    assert r.status_code == 409


# ---------------------------------------------------------------- RF06 / cliente incompleto
def test_cliente_sem_endereco_completo_fica_incompleto(auth_api):
    """Nota não pode sair sem o endereço completo do tomador."""
    alfa = by_client(generate(auth_api)["items"], "ALFA")
    c = auth_api.get(f"/api/clients/{alfa['client_id']}").json()
    c.update(district=None)
    upd = auth_api.put(f"/api/clients/{c['id']}", json=c).json()
    assert upd["registration_status"] == "INCOMPLETO" and upd["missing_fields"] == ["district"]
    v = validate(auth_api, alfa["id"])
    assert not v["valid"] and any("bairro ausente" in e["message"] for e in v["errors"])


def test_cliente_incompleto_bloqueia_validacao(auth_api, seeded):
    items = generate(auth_api)["items"]
    alfa = by_client(items, "ALFA")
    c = auth_api.get(f"/api/clients/{alfa['client_id']}").json()
    c.update(uf=None, ibge_code=None)
    upd = auth_api.put(f"/api/clients/{c['id']}", json=c).json()
    assert upd["registration_status"] == "INCOMPLETO"
    v = validate(auth_api, alfa["id"])
    assert not v["valid"] and v["pre_issue"]["status"] == "AGUARDANDO_REVISAO"
    assert any("cliente" in (e["field"] or "") for e in v["errors"])


def test_emitente_sem_ptottribsn_bloqueia(auth_api, seeded):
    issuer = auth_api.get("/api/issuer").json()
    issuer["total_tax_sn_percent"] = None
    assert auth_api.put("/api/issuer", json=issuer).json()["missing_fields"] == ["total_tax_sn_percent"]
    v = validate(auth_api, by_client(generate(auth_api)["items"], "GAMA")["id"])
    assert not v["valid"]


# ---------------------------------------------------------------- emissão
def test_emissao_sem_validacao_e_bloqueada(auth_api):
    alfa = by_client(generate(auth_api)["items"], "ALFA")
    res = issue(auth_api, alfa["id"])
    assert res["failed"] == 1 and "VALIDADAS" in res["results"][0]["message"]
    assert get_mock_provider().calls == []


def test_ca05_sucesso_persistido_e_ca06_idempotencia(auth_api, seeded):
    alfa = by_client(generate(auth_api)["items"], "ALFA")
    validate(auth_api, alfa["id"])
    res = issue(auth_api, alfa["id"])
    item = res["results"][0]
    assert item["ok"] and item["status"] == "EMITIDO" and len(item["access_key"]) == 50
    pi = auth_api.get(f"/api/pre-issues/{alfa['id']}").json()
    assert pi["status"] == "EMITIDO" and pi["issue"]["nfse_number"] == item["nfse_number"]
    hist = auth_api.get("/api/issues", params={"access_key": item["access_key"]}).json()
    assert len(hist) == 1
    detail = auth_api.get(f"/api/issues/{hist[0]['id']}").json()
    assert detail["has_nfse_xml"] and detail["has_dps_xml"] and detail["xsd_version"] == "v1.01"
    xml = auth_api.get(f"/api/issues/{hist[0]['id']}/xml/nfse")
    assert xml.status_code == 200 and item["access_key"].encode() in xml.content
    # CA06 — nova tentativa bloqueada; nada é reenviado
    again = issue(auth_api, alfa["id"])
    assert again["failed"] == 1 and "já foi emitida" in again["results"][0]["message"]
    assert auth_api.put(f"/api/pre-issues/{alfa['id']}", json={"amount": "1.00"}).status_code == 409
    assert auth_api.delete(f"/api/pre-issues/{alfa['id']}").status_code == 409
    assert len(get_mock_provider().calls) == 1


def test_ca04_rejeicao_registrada_sem_emitir_e_corrigivel(auth_api):
    gama = by_client(generate(auth_api)["items"], "GAMA")
    set_description(auth_api, gama["id"], "Serviço [MOCK-REJEITAR]")
    validate(auth_api, gama["id"])
    res = issue(auth_api, gama["id"])["results"][0]
    assert not res["ok"] and res["status"] == "REJEITADO"
    pi = auth_api.get(f"/api/pre-issues/{gama['id']}").json()
    assert pi["status"] == "REJEITADO" and pi["issue"]["rejection_code"] == "E9999"
    assert pi["issue"]["access_key"] is None
    dps_number = pi["issue"]["dps_number"]
    # correção e reemissão com o mesmo número (rejeição não gera NFS-e)
    set_description(auth_api, gama["id"], "Serviço corrigido")
    assert validate(auth_api, gama["id"])["valid"]
    ok = issue(auth_api, gama["id"])["results"][0]
    assert ok["ok"]
    pi = auth_api.get(f"/api/pre-issues/{gama['id']}").json()
    assert pi["issue"]["dps_number"] == dps_number and pi["issue"]["attempts"] == 2


def test_ca03_xml_invalido_bloqueia_envio(auth_api, seeded):
    sm = seeded.query(ServiceModel).first()
    sm.nbs_code = "12345"  # formato inválido para o XSD (cNBS = 9 dígitos)
    seeded.commit()
    beta = by_client(generate(auth_api)["items"], "BETA")
    v = validate(auth_api, beta["id"])
    assert not v["valid"] and any(e["field"] == "xsd" for e in v["errors"])
    assert issue(auth_api, beta["id"])["failed"] == 1
    assert get_mock_provider().calls == []


def test_t0705_timeout_nao_reenvia_e_conciliacao_recupera(auth_api):
    delta = by_client(generate(auth_api)["items"], "DELTA")
    set_description(auth_api, delta["id"], "Formação [MOCK-TIMEOUT]")
    validate(auth_api, delta["id"])
    res = issue(auth_api, delta["id"])["results"][0]
    assert not res["ok"] and "conciliação" in res["message"]
    pi = auth_api.get(f"/api/pre-issues/{delta['id']}").json()
    assert pi["status"] == "EMITINDO" and pi["issue"]["status"] == "PENDENTE_CONCILIACAO"
    # nova tentativa é bloqueada (sem retry cego)
    assert issue(auth_api, delta["id"])["failed"] == 1
    assert len(get_mock_provider().calls) == 1
    rec = auth_api.post(f"/api/issues/reconcile/{delta['id']}").json()
    assert rec["ok"] and rec["status"] == "EMITIDO" and rec["access_key"]
    assert len(get_mock_provider().calls) == 1  # conciliação não reenvia


def test_timeout_nao_processado_concilia_e_libera_reenvio_mesmo_numero(auth_api):
    alfa = by_client(generate(auth_api)["items"], "ALFA")
    set_description(auth_api, alfa["id"], "Treinamento [MOCK-TIMEOUT-NP]")
    validate(auth_api, alfa["id"])
    issue(auth_api, alfa["id"])
    rec = auth_api.post(f"/api/issues/reconcile/{alfa['id']}").json()
    assert rec["ok"] and rec["status"] == "VALIDADO"
    first = auth_api.get(f"/api/pre-issues/{alfa['id']}").json()["issue"]
    # O marcador continua na descrição; editar exige revalidar.
    set_description(auth_api, alfa["id"], "Treinamento")
    validate(auth_api, alfa["id"])
    assert issue(auth_api, alfa["id"])["succeeded"] == 1
    final = auth_api.get(f"/api/pre-issues/{alfa['id']}").json()["issue"]
    assert final["dps_id"] == first["dps_id"]


def test_http_500_fica_pendente(auth_api):
    beta = by_client(generate(auth_api)["items"], "BETA")
    set_description(auth_api, beta["id"], "Serviço [MOCK-500]")
    validate(auth_api, beta["id"])
    res = issue(auth_api, beta["id"])["results"][0]
    assert res["status"] == "EMITINDO"
    assert auth_api.get("/api/issues", params={"status": "PENDENTE_CONCILIACAO"}).json()


def test_e0014_duplicidade_vai_para_conciliacao(auth_api, seeded):
    items = generate(auth_api)["items"]
    alfa = by_client(items, "ALFA")
    validate(auth_api, alfa["id"])
    issue(auth_api, alfa["id"])
    # Simula estado local perdido: a mesma DPS é reenviada após falha (não deveria ocorrer)
    issue_row = seeded.query(NfseIssue).filter_by(pre_issue_id=alfa["id"]).one()
    pi = seeded.get(PreIssue, alfa["id"])
    issue_row.status = "FALHA_TECNICA"
    pi.status = "VALIDADO"
    seeded.commit()
    res = issue(auth_api, alfa["id"])["results"][0]
    assert "E0014" in res["message"]
    rec = auth_api.post(f"/api/issues/reconcile/{alfa['id']}").json()
    assert rec["ok"] and rec["status"] == "EMITIDO"


def test_lote_nao_aborta_por_erro_individual(auth_api):
    items = generate(auth_api)["items"]
    alfa, gama, beta = (by_client(items, n) for n in ("ALFA", "GAMA", "BETA"))
    set_description(auth_api, gama["id"], "x [MOCK-REJEITAR]")
    for i in (alfa, gama):
        validate(auth_api, i["id"])
    res = issue(auth_api, alfa["id"], gama["id"], beta["id"], alfa["id"])
    statuses = [r["status"] for r in res["results"]]
    assert len(res["results"]) == 3 and statuses[0] == "EMITIDO" and statuses[1] == "REJEITADO"
    assert res["succeeded"] == 1 and res["failed"] == 2


def test_numeracao_dps_sequencial_e_conflito_sefin(auth_api, seeded):
    items = generate(auth_api)["items"]
    alfa, beta = by_client(items, "ALFA"), by_client(items, "BETA")
    mock = get_mock_provider()
    from app.domain.idempotency import build_dps_id

    mock._by_dps[build_dps_id("3170206", "10000001000190", "1", 1)] = "x" * 50  # nº 1 já usado fora do sistema
    for i in (alfa, beta):
        validate(auth_api, i["id"])
    issue(auth_api, alfa["id"], beta["id"])
    nums = sorted(r.dps_number for r in seeded.query(NfseIssue).all())
    assert nums == [2, 3]


def test_assina_dps_quando_certificado_configurado(seeded, cert_files, settings):
    pfx, pwd = cert_files
    s = Settings(**{**settings.model_dump(), "nfse_cert_path": str(pfx), "nfse_cert_password_file": str(pwd)})
    from app.services import preissue_service

    preissue_service.generate(seeded, issuer_service.default(seeded), COMP)
    pi = seeded.query(PreIssue).first()
    preissue_service.validate(seeded, pi, None)
    svc = IssueService(seeded, settings=s)
    assert svc.issue_one(pi.id, None).ok
    xml = svc.storage.read(seeded.get(PreIssue, pi.id).issue.dps_xml_storage_ref)
    assert verify_xml_signature(xml)


def test_certificado_invalido_falha_tecnica_sem_envio(seeded, settings, tmp_path):
    s = Settings(
        **{
            **settings.model_dump(),
            "nfse_cert_path": str(tmp_path / "x.pfx"),
            "nfse_cert_password_file": str(tmp_path / "p"),
        }
    )
    from app.services import preissue_service

    preissue_service.generate(seeded, issuer_service.default(seeded), COMP)
    pi = seeded.query(PreIssue).first()
    preissue_service.validate(seeded, pi, None)
    res = IssueService(seeded, settings=s).issue_one(pi.id, None)
    assert not res.ok and "certificado" in res.message.lower()
    assert seeded.get(PreIssue, pi.id).status.value == "VALIDADO"
    assert get_mock_provider().calls == []


# ---------------------------------------------------------------- CA07 / ambientes
def test_ca07_homologacao_por_padrao_e_producao_exige_confirmacao():
    s = Settings()
    assert s.nfse_env == "homologacao" and s.tp_amb == "2" and "producaorestrita" in s.sefin_base_url
    with pytest.raises(ValueError):
        Settings(nfse_env="producao", nfse_provider="sefin")
    with pytest.raises(ValueError):
        Settings(nfse_env="producao", nfse_production_confirmed=True, nfse_provider="mock")
    p = Settings(nfse_env="producao", nfse_production_confirmed=True, nfse_provider="sefin")
    assert p.tp_amb == "1" and "producaorestrita" not in p.sefin_base_url


# ---------------------------------------------------------------- CRUD / histórico / auditoria
def test_crud_cliente_modelo_recorrencia_e_manual(auth_api):
    c = auth_api.post(
        "/api/clients",
        json={
            "legal_name": "NOVO CLIENTE LTDA",
            "tax_id": "19.000.999/0001-05",
            "street": "RUA A",
            "number": "10",
            "district": "CENTRO",
            "city": "Uberlândia",
            "uf": "mg",
            "ibge_code": "3170206",
            "zip_code": "38405-323",
            "primary_email": "fin@novo.test",
            "extra_emails": ["b@novo.test"],
        },
    ).json()
    assert c["registration_status"] == "COMPLETO" and c["uf"] == "MG"
    assert auth_api.post("/api/clients", json={"legal_name": "X", "tax_id": "19000999000105"}).status_code == 409
    assert auth_api.get("/api/clients", params={"q": "1900"}).json()[0]["id"] == c["id"]
    c["is_active"] = False
    assert auth_api.put(f"/api/clients/{c['id']}", json=c).json()["is_active"] is False
    sm = auth_api.post(
        "/api/service-models",
        json={
            "name": "Consultoria",
            "national_tax_code": "17.01.01",
            "nbs_code": "1.1401.10.00",
            "default_description": "Consultoria",
        },
    ).json()
    assert sm["national_tax_code"] == "170101"
    bad = auth_api.post("/api/service-models", json={"name": "Y", "national_tax_code": "1", "default_description": "d"})
    assert bad.status_code == 422
    rec = auth_api.post(
        "/api/recurrences",
        json={
            "client_id": c["id"],
            "service_model_id": sm["id"],
            "default_amount": "100.00",
            "start_date": "2026-01-01",
        },
    ).json()
    assert rec["effective_description"] == "Consultoria"
    manual = auth_api.post(
        "/api/pre-issues",
        json={"client_id": c["id"], "service_model_id": sm["id"], "competence": COMP, "amount": "50.00"},
    ).json()
    assert manual["source"] == "MANUAL"
    assert auth_api.delete(f"/api/pre-issues/{manual['id']}").status_code == 204


def test_municipios_e_sistema(auth_api):
    r = auth_api.get("/api/municipalities", params={"q": "uberl"}).json()
    assert r[0]["codigo_ibge"] == "3170206"
    sysinfo = auth_api.get("/api/system").json()
    assert sysinfo["nfse_env"] == "homologacao" and sysinfo["xsd_version"] == "v1.01"


def test_auditoria_registra_emissao(auth_api):
    alfa = by_client(generate(auth_api)["items"], "ALFA")
    validate(auth_api, alfa["id"])
    issue(auth_api, alfa["id"])
    events = auth_api.get("/api/audit-events", params={"entity_type": "pre_issue", "entity_id": str(alfa["id"])}).json()
    types = {(e["event_type"], e["result"]) for e in events}
    assert ("issue.send", "started") in types and ("issue.send", "success") in types
    assert all(e["correlation_id"] != "-" for e in events)


def test_importacao_via_api(auth_api):
    from tests.unit.test_import import workbook_bytes

    r = auth_api.post("/api/clients/import", files={"file": ("Clientes.xlsx", workbook_bytes())})
    assert r.status_code == 200 and r.json()["created"] >= 8
    assert auth_api.post("/api/clients/import", files={"file": ("x.txt", b"a")}).status_code == 422
