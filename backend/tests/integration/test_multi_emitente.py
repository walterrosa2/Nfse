"""Multi-emitente (v0.4.0): isolamento, emitente por requisição, numeração, lote, e-mail e ciclo de vida.

Cada teste cita o critério de aceite (CA/EC) de .specify/memory/specify.md.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.models import AuditEvent, Client, DpsSequence, IssuerCompany, NfseIssue, PreIssue, ServiceModel
from app.services import issuer_service, seed_service
from app.services.email_service import EmailService
from tests.integration.test_email import FakeSender

COMP = date.today().strftime("%Y-%m")
CNPJ_B = "11222333000181"
CNPJ_C = "11444777000161"


def issuer_payload(cnpj=CNPJ_B, name="EMPRESA B LTDA", **kw):
    return {
        "legal_name": name,
        "cnpj": cnpj,
        "city": "Uberlândia",
        "uf": "MG",
        "ibge_code": "3170206",
        "simples_option": "3",
        "tax_regime": "1",
        "special_tax_regime": "0",
        "total_tax_sn_percent": "6.00",
        "dps_series": "1",
        "display_name": name.split()[0] + " " + name.split()[1],
        "email": "fin@empresab.test",
        **kw,
    }


CLIENT = {
    "legal_name": "TOMADOR UM LTDA",
    "tax_id": "11000111000114",
    "street": "RUA TESTE",
    "number": "10",
    "district": "CENTRO",
    "city": "Uberlândia",
    "uf": "MG",
    "ibge_code": "3170206",
    "zip_code": "38400000",
    "primary_email": "tomador@teste.test",
}
MODEL = {
    "name": "Consultoria",
    "national_tax_code": "170101",
    "default_description": "Consultoria mensal",
}


def hdr(issuer_id: int) -> dict:
    return {"X-Issuer-Id": str(issuer_id)}


@pytest.fixture
def two(auth_api, seeded):
    """(api, id da ENTHUS, id da empresa B)."""
    r = auth_api.post("/api/issuers", json=issuer_payload())
    assert r.status_code == 201, r.text
    a = issuer_service.default(seeded)
    return auth_api, a.id, r.json()["id"]


def setup_b(api, b):
    """Cliente, modelo e recorrência da empresa B."""
    c = api.post("/api/clients", json=CLIENT, headers=hdr(b)).json()
    m = api.post("/api/service-models", json=MODEL, headers=hdr(b)).json()
    r = api.post(
        "/api/recurrences",
        json={
            "client_id": c["id"],
            "service_model_id": m["id"],
            "default_amount": "1500.00",
            "start_date": "2026-01-01",
        },
        headers=hdr(b),
    )
    assert r.status_code == 201, r.text
    return c, m, r.json()


# ---------------------------------------------------------------- cadastro de emitentes (CA08)
def test_cadastro_de_emitente_nasce_sem_privilegios(two):
    api, a, b = two
    row = api.get(f"/api/issuers/{b}").json()
    assert row["is_default"] is False and row["is_active"] is True
    assert row["email_auto_enabled"] is False  # CA18: nasce com o envio automático desligado
    assert row["cnpj"] == CNPJ_B and row["certificate_configured"] is False
    assert row["environment"] == get_settings().nfse_env
    ids = [i["id"] for i in api.get("/api/issuers").json()]
    assert ids[0] == a and set(ids) == {a, b}  # o padrão vem primeiro


def test_cnpj_unico_e_valido(two):
    api, *_ = two
    assert api.post("/api/issuers", json=issuer_payload()).status_code == 409
    assert api.post("/api/issuers", json=issuer_payload(cnpj="11222333000182")).status_code == 422


def test_cnpj_e_municipio_travam_depois_da_primeira_emissao(two, seeded):
    api, a, b = two
    c, m, rec = setup_b(api, b)
    assert api.put(f"/api/issuers/{b}", json=issuer_payload(cnpj=CNPJ_C)).status_code == 200  # ainda livre
    assert api.put(f"/api/issuers/{b}", json=issuer_payload()).status_code == 200
    pi = api.post("/api/pre-issues/generate", json={"competence": COMP}, headers=hdr(b)).json()["items"][0]
    assert api.post(f"/api/pre-issues/{pi['id']}/validate", headers=hdr(b)).json()["valid"] is True
    res = api.post("/api/issues", json={"pre_issue_ids": [pi["id"]]}, headers=hdr(b)).json()
    assert res["succeeded"] == 1
    r = api.put(f"/api/issuers/{b}", json=issuer_payload(cnpj=CNPJ_C))
    assert r.status_code == 409 and "primeira emissão" in r.json()["message"]
    assert api.put(f"/api/issuers/{b}", json=issuer_payload(display_name="Novo rótulo")).status_code == 200
    assert api.get(f"/api/issuers/{b}").json()["has_issued"] is True


# ---------------------------------------------------------------- emitente por requisição (CA05, EC02)
def test_sem_cabecalho_usa_o_emitente_padrao(two):
    api, a, b = two
    assert api.get("/api/issuer").json()["id"] == a
    assert api.get("/api/issuer", headers=hdr(b)).json()["id"] == b
    assert api.get("/api/system").json()["issuer_id"] == a


def test_cabecalho_invalido_ou_inativo_e_recusado(two):
    api, a, b = two
    assert api.get("/api/clients", headers={"X-Issuer-Id": "abc"}).status_code == 400
    assert api.get("/api/clients", headers=hdr(9999)).status_code == 400
    assert api.post(f"/api/issuers/{b}/deactivate").status_code == 200
    r = api.get("/api/clients", headers=hdr(b))
    assert r.status_code == 400 and "inativo" in r.json()["message"]


# ---------------------------------------------------------------- isolamento (CA10, CA11)
def test_clientes_e_modelos_separados_por_emitente(two):
    api, a, b = two
    cb, mb, _ = setup_b(api, b)
    # o mesmo CNPJ de tomador (a ALFA já é cliente da ENTHUS pelo seed) e o mesmo nome de modelo
    # coexistem em emitentes diferentes (EC04)
    assert CLIENT["tax_id"] in {c["tax_id"] for c in api.get("/api/clients", headers=hdr(a)).json()}
    ma = api.post("/api/service-models", json={**MODEL, "name": mb["name"]}, headers=hdr(a))
    assert ma.status_code == 201
    # mas não se repetem dentro do mesmo emitente
    assert api.post("/api/clients", json=CLIENT, headers=hdr(b)).status_code == 409
    assert api.post("/api/service-models", json=MODEL, headers=hdr(b)).status_code == 409
    # cada emitente enxerga só o que é seu
    names_a = {c["tax_id"] for c in api.get("/api/clients", headers=hdr(a)).json()}
    assert CLIENT["tax_id"] in names_a and len(api.get("/api/clients", headers=hdr(b)).json()) == 1
    assert [m["id"] for m in api.get("/api/service-models", headers=hdr(b)).json()] == [mb["id"]]


def test_acesso_por_id_a_outro_emitente_responde_404(two):
    api, a, b = two
    cb, mb, rb = setup_b(api, b)
    assert api.get(f"/api/clients/{cb['id']}", headers=hdr(a)).status_code == 404
    assert api.put(f"/api/clients/{cb['id']}", json=CLIENT, headers=hdr(a)).status_code == 404
    assert api.put(f"/api/service-models/{mb['id']}", json=MODEL, headers=hdr(a)).status_code == 404
    body = {"client_id": cb["id"], "service_model_id": mb["id"], "default_amount": "1.00", "start_date": "2026-01-01"}
    assert api.put(f"/api/recurrences/{rb['id']}", json=body, headers=hdr(a)).status_code == 404
    assert api.get(f"/api/clients/{cb['id']}", headers=hdr(b)).status_code == 200


def test_recorrencia_exige_cliente_e_modelo_do_mesmo_emitente(two, seeded):
    api, a, b = two
    cb, mb, _ = setup_b(api, b)
    ma = seeded.query(ServiceModel).filter_by(issuer_id=a).first()
    body = {"client_id": cb["id"], "service_model_id": ma.id, "default_amount": "10.00", "start_date": "2026-01-01"}
    assert api.post("/api/recurrences", json=body, headers=hdr(b)).status_code == 404
    assert api.post("/api/recurrences", json={**body, "service_model_id": mb["id"]}, headers=hdr(a)).status_code == 404
    assert len(api.get("/api/recurrences", headers=hdr(b)).json()) == 1


def test_geracao_mensal_por_emitente(two):
    api, a, b = two
    setup_b(api, b)
    before_a = len(api.get(f"/api/pre-issues?competence={COMP}", headers=hdr(a)).json())
    g = api.post("/api/pre-issues/generate", json={"competence": COMP}, headers=hdr(b)).json()
    assert g["created"] == 1 and {i["issuer_id"] for i in g["items"]} == {b}
    again = api.post("/api/pre-issues/generate", json={"competence": COMP}, headers=hdr(b)).json()
    assert again["created"] == 0 and again["skipped_existing"] == 1  # RN01 por emitente
    assert len(api.get(f"/api/pre-issues?competence={COMP}", headers=hdr(a)).json()) == before_a
    pid = g["items"][0]["id"]
    assert api.get(f"/api/pre-issues/{pid}", headers=hdr(a)).status_code == 404
    assert api.delete(f"/api/pre-issues/{pid}", headers=hdr(a)).status_code == 404


def test_pre_emissao_avulsa_exige_cliente_do_emitente(two, seeded):
    api, a, b = two
    cb, mb, _ = setup_b(api, b)
    body = {"client_id": cb["id"], "service_model_id": mb["id"], "competence": COMP, "amount": "10.00"}
    assert api.post("/api/pre-issues", json=body, headers=hdr(a)).status_code == 404
    assert api.post("/api/pre-issues", json=body, headers=hdr(b)).status_code == 201


# ---------------------------------------------------------------- emissão, numeração e lote (CA12, CA15)
def _validated(api, issuer_id, competence=COMP):
    api.post("/api/pre-issues/generate", json={"competence": competence}, headers=hdr(issuer_id))
    items = api.get(f"/api/pre-issues?competence={competence}", headers=hdr(issuer_id)).json()
    for it in items:
        if it["status"] == "AGUARDANDO_REVISAO":
            assert api.post(f"/api/pre-issues/{it['id']}/validate", headers=hdr(issuer_id)).json()["valid"], it
    return [i["id"] for i in api.get(f"/api/pre-issues?competence={competence}", headers=hdr(issuer_id)).json()]


def test_numeracao_de_dps_independente_por_emitente(two, seeded):
    api, a, b = two
    setup_b(api, b)
    ids_a = _validated(api, a)
    ids_b = _validated(api, b)
    first_a = api.post("/api/issues", json={"pre_issue_ids": ids_a[:1]}, headers=hdr(a)).json()
    assert first_a["succeeded"] == 1
    seq_a = seeded.get(DpsSequence, (a, "1"))
    next_a = seq_a.next_number
    res_b = api.post("/api/issues", json={"pre_issue_ids": ids_b}, headers=hdr(b)).json()
    assert res_b["succeeded"] == 1
    seeded.expire_all()
    # a empresa B começa em 1; emitir por ela não mexe na sequência da ENTHUS
    issue_b = seeded.query(NfseIssue).filter_by(issuer_id=b).one()
    assert issue_b.dps_number == 1 and CNPJ_B in issue_b.dps_id and issue_b.issuer_id == b
    assert seeded.get(DpsSequence, (a, "1")).next_number == next_a
    assert seeded.get(DpsSequence, (b, "1")).next_number == 2
    issue_a = seeded.query(NfseIssue).filter_by(issuer_id=a).one()
    assert issue_a.dps_number == next_a - 1 and "10000001000190" in issue_a.dps_id


def test_lote_misto_e_recusado_antes_de_enviar(two, seeded):
    api, a, b = two
    setup_b(api, b)
    ids_a, ids_b = _validated(api, a), _validated(api, b)
    seq_before = seeded.get(DpsSequence, (a, "1"))
    before = seq_before.next_number if seq_before else None
    r = api.post("/api/issues", json={"pre_issue_ids": [ids_a[0], ids_b[0]]}, headers=hdr(a))
    assert r.status_code == 409 and "Nada foi enviado" in r.json()["message"]
    seeded.expire_all()
    assert seeded.query(NfseIssue).count() == 0  # nenhuma DPS alocada, nenhum envio
    seq_after = seeded.get(DpsSequence, (a, "1"))
    assert (seq_after.next_number if seq_after else None) == before
    # emitente do corpo diferente do selecionado
    r2 = api.post("/api/issues", json={"pre_issue_ids": [ids_a[0]], "issuer_id": b}, headers=hdr(a))
    assert r2.status_code == 400
    # a pré-emissão de B enviada com o cabeçalho de A é recusada (EC01: duas abas)
    assert api.post("/api/issues", json={"pre_issue_ids": ids_b}, headers=hdr(a)).status_code == 409


def test_servico_recusa_lote_misto_mesmo_sem_emitente_informado(two, seeded):
    from app.core.exceptions import DomainError
    from app.services.issue_service import IssueService

    api, a, b = two
    setup_b(api, b)
    ids_a, ids_b = _validated(api, a), _validated(api, b)
    with pytest.raises(DomainError):
        IssueService(seeded).issue_many([ids_a[0], ids_b[0]], None)


def test_historico_e_downloads_isolados(two, seeded):
    api, a, b = two
    setup_b(api, b)
    ids_b = _validated(api, b)
    api.post("/api/issues", json={"pre_issue_ids": ids_b}, headers=hdr(b))
    issues_b = api.get("/api/issues", headers=hdr(b)).json()
    assert len(issues_b) == 1 and issues_b[0]["issuer_id"] == b and issues_b[0]["issuer_name"] == "EMPRESA B"
    iid = issues_b[0]["id"]
    assert api.get("/api/issues", headers=hdr(a)).json() == []
    for path in (
        f"/api/issues/{iid}",
        f"/api/issues/{iid}/xml/dps",
        f"/api/issues/{iid}/pdf",
        f"/api/issues/{iid}/emails",
    ):
        assert api.get(path, headers=hdr(a)).status_code == 404, path
    assert api.get(f"/api/issues/{iid}/xml/dps", headers=hdr(b)).status_code == 200


# ---------------------------------------------------------------- seeds (EC10) e auditoria (CA20)
def test_seed_nunca_cria_dados_em_outro_emitente(two, seeded):
    api, a, b = two
    seed_service.seed_reference(seeded)
    seed_service.seed_reference(seeded)
    for t in (Client, ServiceModel):
        assert seeded.query(t).filter_by(issuer_id=b).count() == 0
    assert seeded.query(IssuerCompany).count() == 2


def test_auditoria_registra_o_emitente(two, seeded):
    api, a, b = two
    api.post("/api/clients", json=CLIENT, headers=hdr(b))
    ev = seeded.query(AuditEvent).filter_by(event_type="client.create").order_by(AuditEvent.id.desc()).first()
    assert ev.issuer_id == b
    types_b = {e["event_type"] for e in api.get("/api/audit-events", headers=hdr(b)).json()}
    assert "client.create" in types_b and "seed.reference" not in types_b
    # eventos antigos (sem emitente) pertencem à ENTHUS (padrão)
    assert "seed.reference" in {e["event_type"] for e in api.get("/api/audit-events", headers=hdr(a)).json()}


# ---------------------------------------------------------------- ciclo de vida (EC07, EC08)
def test_desativar_regras(two, seeded):
    api, a, b = two
    r = api.post(f"/api/issuers/{a}/deactivate")
    assert r.status_code == 409 and "padrão" in r.json()["message"]
    assert api.post(f"/api/issuers/{b}/deactivate").status_code == 200
    assert api.post(f"/api/issuers/{b}/activate").json()["is_active"] is True
    # nota pendente de conciliação bloqueia a desativação
    setup_b(api, b)
    ids_b = _validated(api, b)
    api.post("/api/issues", json={"pre_issue_ids": ids_b}, headers=hdr(b))
    issue = seeded.query(NfseIssue).filter_by(issuer_id=b).one()
    from app.domain.enums import IssueStatus

    issue.status = IssueStatus.PENDENTE_CONCILIACAO
    seeded.commit()
    r = api.post(f"/api/issuers/{b}/deactivate")
    assert r.status_code == 409 and "concilie" in r.json()["message"]


def test_unico_emitente_ativo_nao_desativa(auth_api, seeded):
    a = issuer_service.default(seeded).id
    assert auth_api.post(f"/api/issuers/{a}/deactivate").status_code == 409


def test_um_so_emitente_padrao(two, seeded):
    from sqlalchemy.exc import IntegrityError

    _, a, b = two
    seeded.get(IssuerCompany, b).is_default = True
    with pytest.raises(IntegrityError):
        seeded.commit()
    seeded.rollback()


# ---------------------------------------------------------------- e-mail por emitente (CA18)
def _settings(**kw) -> Settings:
    base = {
        **get_settings().model_dump(),
        "email_enabled": True,
        "smtp_host": "smtp.test",
        "smtp_from": "fat@enthus.test",
    }
    return Settings(**{**base, "danfse_source": "local", **kw})


def _issue_for(api, seeded, issuer_id):
    ids = _validated(api, issuer_id)
    api.post("/api/issues", json={"pre_issue_ids": ids[:1]}, headers=hdr(issuer_id))
    return seeded.query(NfseIssue).filter_by(issuer_id=issuer_id).order_by(NfseIssue.id).first()


def test_email_da_enthus_continua_com_a_identidade_global(auth_api, seeded):
    a = issuer_service.default(seeded).id
    issue = _issue_for(auth_api, seeded, a)
    sender = FakeSender()
    EmailService(seeded, settings=_settings(), sender=sender).send_for_issue(issue.id, trigger="MANUAL")
    assert sender.sent[0].from_name is None and sender.sent[0].reply_to is None  # => SMTP_FROM_NAME / SMTP_FROM


def test_email_do_emitente_usa_nome_e_resposta_proprios(two, seeded):
    api, a, b = two
    api.put(
        f"/api/issuers/{b}",
        json=issuer_payload(email_from_name="Empresa B Consultoria", email_reply_to="Fin@EmpresaB.test"),
    )
    setup_b(api, b)
    issue = _issue_for(api, seeded, b)
    sender = FakeSender()
    EmailService(seeded, settings=_settings(), sender=sender).send_for_issue(issue.id, trigger="MANUAL")
    assert sender.sent[0].from_name == "Empresa B Consultoria" and sender.sent[0].reply_to == "fin@empresab.test"
    assert "EMPRESA B LTDA" in sender.sent[0].body  # {empresa} = razão social do emitente da nota


def test_envio_automatico_exige_o_emitente_ligado(two, seeded):
    api, a, b = two
    setup_b(api, b)
    issue = _issue_for(api, seeded, b)
    sender = FakeSender()
    svc = EmailService(seeded, settings=_settings(), sender=sender)
    assert svc.auto_send([issue.id]) == []  # emitente novo: desligado
    api.put(f"/api/issuers/{b}", json=issuer_payload(email_auto_enabled=True))
    seeded.expire_all()
    assert len(svc.auto_send([issue.id])) == 1 and len(sender.sent) == 1


def test_envio_automatico_da_enthus_segue_ligado(auth_api, seeded):
    a = issuer_service.default(seeded).id
    issue = _issue_for(auth_api, seeded, a)
    sender = FakeSender()
    assert len(EmailService(seeded, settings=_settings(), sender=sender).auto_send([issue.id])) == 1


# ---------------------------------------------------------------- varredura (D4): nenhuma consulta sem escopo
def test_varredura_nao_resta_consulta_ao_primeiro_emitente():
    from pathlib import Path

    app_dir = Path(__file__).resolve().parents[2] / "app"
    proibidos = ("select(IssuerCompany).limit(1)", "get_issuer(db", "select(IssuerCompany)).first()")
    for f in app_dir.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        for p in proibidos:
            assert p not in text, f"{f.name}: {p}"


def test_varredura_toda_rota_de_dados_usa_o_emitente_da_requisicao():
    from pathlib import Path

    api_dir = Path(__file__).resolve().parents[2] / "app" / "api"
    for name in ("clients", "service_models", "recurrences", "preissues", "invoices"):
        text = (api_dir / f"{name}.py").read_text(encoding="utf-8")
        routes = text.count("@router.")
        assert routes and text.count("Depends(current_issuer)") >= routes, name
    # e nenhuma consulta direta por id em modelos escopados sem passar por get_scoped/emitente
    for name in ("clients", "service_models", "recurrences", "preissues", "invoices"):
        text = (api_dir / f"{name}.py").read_text(encoding="utf-8")
        assert "db.get(Client," not in text and "db.get(NfseIssue," not in text and "db.get(PreIssue," not in text, name


def test_sequencias_nao_vazam_entre_emitentes(two, seeded):
    _, a, b = two
    seeded.add(DpsSequence(issuer_id=a, series="1", next_number=50))
    seeded.add(DpsSequence(issuer_id=b, series="1", next_number=7))
    seeded.commit()
    assert [s.next_number for s in seeded.scalars(select(DpsSequence).order_by(DpsSequence.issuer_id)).all()] == [50, 7]


# ---------------------------------------------------------------- empresa MEI ponta a ponta (F7)
def test_empresa_mei_emite_ponta_a_ponta(auth_api):
    api = auth_api
    r = api.post("/api/issuers", json=issuer_payload(simples_option="2", tax_regime=None, total_tax_sn_percent=None))
    assert r.status_code == 201, r.text
    mei = r.json()
    assert mei["missing_fields"] == []  # MEI não exige regime de apuração nem pTotTribSN
    b = mei["id"]
    setup_b(api, b)
    ids = _validated(api, b)
    res = api.post("/api/issues", json={"pre_issue_ids": ids}, headers=hdr(b)).json()
    assert res["succeeded"] == 1, res
    issue = api.get("/api/issues", headers=hdr(b)).json()[0]
    xml = api.get(f"/api/issues/{issue['id']}/xml/dps", headers=hdr(b)).content.decode()
    assert "<opSimpNac>2</opSimpNac>" in xml and "<indTotTrib>0</indTotTrib>" in xml
    for proibido in ("regApTribSN", "pTotTribSN", "pAliq"):
        assert proibido not in xml
    pdf = api.get(f"/api/issues/{issue['id']}/pdf", headers=hdr(b))
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")  # DANFSe local sem campos de retenção


def test_cliente_retentor_de_emitente_mei_e_bloqueado_na_validacao(auth_api):
    api = auth_api
    b = api.post(
        "/api/issuers", json=issuer_payload(simples_option="2", tax_regime=None, total_tax_sn_percent=None)
    ).json()["id"]
    c = api.post("/api/clients", json={**CLIENT, "issqn_withheld": True}, headers=hdr(b)).json()
    m = api.post("/api/service-models", json=MODEL, headers=hdr(b)).json()
    pi = api.post(
        "/api/pre-issues",
        json={"client_id": c["id"], "service_model_id": m["id"], "competence": COMP, "amount": "100.00"},
        headers=hdr(b),
    ).json()
    out = api.post(f"/api/pre-issues/{pi['id']}/validate", headers=hdr(b)).json()
    assert out["valid"] is False and [e["field"] for e in out["errors"]] == ["cliente.issqn_withheld"]


def test_links_de_download_aceitam_o_emitente_na_query(two, seeded):
    """O navegador abre XML/PDF por link, sem cabeçalhos: ?issuer_id= substitui X-Issuer-Id (header vence)."""
    api, a, b = two
    setup_b(api, b)
    api.post("/api/issues", json={"pre_issue_ids": _validated(api, b)}, headers=hdr(b))
    iid = api.get("/api/issues", headers=hdr(b)).json()[0]["id"]
    assert api.get(f"/api/issues/{iid}/xml/dps").status_code == 404  # sem emitente: cai no padrão (ENTHUS)
    r = api.get(f"/api/issues/{iid}/xml/dps?issuer_id={b}")
    assert r.status_code == 200 and b"<DPS" in r.content
    assert api.get(f"/api/issues/{iid}/pdf?issuer_id={b}").status_code == 200
    # o cabeçalho tem precedência sobre a query
    assert api.get(f"/api/issues/{iid}/xml/dps?issuer_id={b}", headers=hdr(a)).status_code == 404


# ---------------------------------------------------------------- correções da revisão adversarial
def test_identidade_trava_assim_que_um_numero_de_dps_e_reservado(two, seeded):
    """O Id da DPS embute CNPJ e município: editar o IBGE entre uma tentativa e outra deixaria a nota presa."""
    from app.services.issue_service import IssueService

    api, a, b = two
    setup_b(api, b)
    ids_b = _validated(api, b)
    pi = seeded.get(PreIssue, ids_b[0])
    IssueService(seeded)._ensure_dps_number(pi)  # reserva o número; nenhuma tentativa de envio (attempts=0)
    assert seeded.query(NfseIssue).filter_by(issuer_id=b).one().attempts == 0
    assert api.get(f"/api/issuers/{b}").json()["has_issued"] is True
    r = api.put(f"/api/issuers/{b}", json=issuer_payload(ibge_code="3170107"))
    assert r.status_code == 409 and "número de DPS" in r.json()["message"]


def test_cabecalho_enorme_e_recusado_e_em_branco_usa_a_query(two):
    api, a, b = two
    assert api.get("/api/clients", headers={"X-Issuer-Id": "9" * 30}).status_code == 400
    assert api.get("/api/clients", headers={"X-Issuer-Id": "2147483648"}).status_code == 400
    assert api.get(f"/api/issuer?issuer_id={b}", headers={"X-Issuer-Id": "   "}).json()["id"] == b


def test_pre_emissao_com_cliente_de_outra_empresa_nao_valida(two, seeded):
    from app.services import dps_factory

    api, a, b = two
    cb, mb, _ = setup_b(api, b)
    from app.models import ServiceModel as SM

    sm_a = seeded.query(SM).filter_by(issuer_id=a).first()
    cliente_b = seeded.get(Client, cb["id"])
    pi = PreIssue(
        issuer_id=a,
        client=cliente_b,
        service_model=sm_a,
        competence_month=COMP,
        competence_date=date.today(),
        amount=1,
        description="x",
    )
    errors = dps_factory.business_errors(pi, seeded.get(IssuerCompany, a))
    assert any("outra empresa emitente" in e["message"] for e in errors)
