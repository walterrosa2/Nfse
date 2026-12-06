"""Retenção do ISS pelo tomador (cliente exemplo): cadastro, validação, DPS, NFS-e, DANFSe e e-mail.

Referências: Anexo I SNNFSe v1.01 (E0621, E0595, E0625, E0237, E0667).
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from lxml import etree

from app.core.config import Settings, get_settings
from app.integrations.sefin.mock import get_mock_provider
from app.models import Client, IssuerCompany, NfseIssue, PreIssue
from app.services import issuer_service, preissue_service
from app.services.danfse_service import parse_nfse, render_local
from app.services.email_service import EmailService
from app.services.issue_service import IssueService
from app.services.storage_service import XmlStorage

COMP = date.today().strftime("%Y-%m")
NS = "{http://www.sped.fazenda.gov.br/nfse}"

TETA = {
    "legal_name": "EMPRESA TETA ALIMENTOS LTDA",
    "tax_id": "18.000.888/0001-28",
    "street": "RUA INDUSTRIAL",
    "number": "700",
    "district": "DISTRITO",
    "city": "Uberlândia",
    "uf": "MG",
    "ibge_code": "3170206",
    "zip_code": "38400-638",
    "primary_email": "financeiro@teta.example",
    "issqn_withheld": True,
}


def _model_id(api) -> int:
    return api.get("/api/service-models").json()[0]["id"]


def _set_rate(api, rate):
    issuer = api.get("/api/issuer").json()
    issuer["issqn_sn_rate_percent"] = rate
    r = api.put("/api/issuer", json=issuer)
    assert r.status_code == 200, r.text
    return r.json()


def _pre_issue(api, client_id, amount="11885.99"):
    r = api.post(
        "/api/pre-issues",
        json={"client_id": client_id, "service_model_id": _model_id(api), "competence": COMP, "amount": amount},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_cadastro_do_cliente_com_iss_retido(auth_api):
    c = auth_api.post("/api/clients", json=TETA).json()
    assert c["issqn_withheld"] is True and c["registration_status"] == "COMPLETO"
    c["issqn_withheld"] = False
    assert auth_api.put(f"/api/clients/{c['id']}", json=c).json()["issqn_withheld"] is False
    # padrão: não retém
    outro = {**TETA, "tax_id": "19.000.999/0001-05"}
    outro.pop("issqn_withheld")
    assert auth_api.post("/api/clients", json=outro).json()["issqn_withheld"] is False


def test_aliquota_do_emitente_limitada_a_5_por_cento_e0595(auth_api):
    issuer = auth_api.get("/api/issuer").json()
    assert issuer["issqn_sn_rate_percent"] is None
    issuer["issqn_sn_rate_percent"] = "5.01"
    assert auth_api.put("/api/issuer", json=issuer).status_code == 422
    assert Decimal(_set_rate(auth_api, "3.06")["issqn_sn_rate_percent"]) == Decimal("3.06")


def test_sem_aliquota_no_emitente_bloqueia_validacao(auth_api):
    c = auth_api.post("/api/clients", json=TETA).json()
    pi = _pre_issue(auth_api, c["id"])
    assert (
        pi["issqn_withheld"] is True and pi["issqn_amount"] is None and Decimal(pi["net_amount"]) == Decimal("11885.99")
    )
    v = auth_api.post(f"/api/pre-issues/{pi['id']}/validate").json()
    assert not v["valid"]
    assert any(e["field"] == "emitente.issqn_sn_rate_percent" for e in v["errors"])
    _set_rate(auth_api, "1.79")  # abaixo do mínimo da E0621
    assert not auth_api.post(f"/api/pre-issues/{pi['id']}/validate").json()["valid"]


def test_tomador_cpf_com_retencao_e_bloqueado_e0667(auth_api):
    _set_rate(auth_api, "3.06")
    pf = {**TETA, "legal_name": "FULANO DE TAL", "tax_id": "529.982.247-25"}
    c = auth_api.post("/api/clients", json=pf).json()
    v = auth_api.post(f"/api/pre-issues/{_pre_issue(auth_api, c['id'])['id']}/validate").json()
    assert not v["valid"] and any(e["field"] == "cliente.issqn_withheld" for e in v["errors"])


def test_modelo_de_servico_retido_orienta_para_o_cadastro_do_cliente(auth_api):
    sm = auth_api.get("/api/service-models").json()[0]
    sm["issqn_withholding_type"] = "2"
    assert auth_api.put(f"/api/service-models/{sm['id']}", json=sm).status_code == 200
    c = auth_api.post("/api/clients", json={**TETA, "issqn_withheld": False}).json()
    v = auth_api.post(f"/api/pre-issues/{_pre_issue(auth_api, c['id'])['id']}/validate").json()
    msg = next(e["message"] for e in v["errors"] if e["field"] == "modelo.issqn_withholding_type")
    assert "cadastro do cliente" in msg


def test_emissao_cliente_com_iss_retido_ponta_a_ponta(auth_api):
    _set_rate(auth_api, "3.06")
    c = auth_api.post("/api/clients", json=TETA).json()
    pi = _pre_issue(auth_api, c["id"])
    # projeção exibida antes de emitir
    assert Decimal(pi["issqn_rate"]) == Decimal("3.06")
    assert Decimal(pi["issqn_amount"]) == Decimal("363.71")
    assert Decimal(pi["net_amount"]) == Decimal("11522.28")
    assert auth_api.post(f"/api/pre-issues/{pi['id']}/validate").json()["valid"]
    res = auth_api.post("/api/issues", json={"pre_issue_ids": [pi["id"]]}).json()
    assert res["succeeded"] == 1, res
    issue_id = auth_api.get("/api/issues", params={"access_key": res["results"][0]["access_key"]}).json()[0]["id"]

    dps = etree.fromstring(auth_api.get(f"/api/issues/{issue_id}/xml/dps").content)
    tmun = dps.find(f".//{NS}tribMun")
    assert tmun.findtext(f"{NS}tpRetISSQN") == "2" and tmun.findtext(f"{NS}pAliq") == "3.06"
    assert dps.find(f".//{NS}toma/{NS}end/{NS}endNac") is not None  # E0237

    nfse_xml = auth_api.get(f"/api/issues/{issue_id}/xml/nfse").content
    d = parse_nfse(nfse_xml)
    assert d["retido"] and d["ret_issqn"] == "Retido pelo Tomador"
    assert (d["v_bc"], d["p_aliq"], d["v_issqn"], d["v_liq"]) == (
        "R$ 11.885,99",
        "3,06 %",
        "R$ 363,71",
        "R$ 11.522,28",
    )
    assert render_local(nfse_xml).startswith(b"%PDF")
    assert len(get_mock_provider().calls) == 1


def test_cliente_sem_retencao_continua_sem_paliq(auth_api):
    _set_rate(auth_api, "3.06")  # alíquota preenchida não afeta quem não retém (E0625)
    c = auth_api.post("/api/clients", json={**TETA, "issqn_withheld": False}).json()
    pi = _pre_issue(auth_api, c["id"], "3000.00")
    assert pi["issqn_withheld"] is False and Decimal(pi["net_amount"]) == Decimal("3000.00")
    assert auth_api.post(f"/api/pre-issues/{pi['id']}/validate").json()["valid"]
    res = auth_api.post("/api/issues", json={"pre_issue_ids": [pi["id"]]}).json()
    issue_id = auth_api.get("/api/issues", params={"access_key": res["results"][0]["access_key"]}).json()[0]["id"]
    dps = etree.fromstring(auth_api.get(f"/api/issues/{issue_id}/xml/dps").content)
    assert dps.findtext(f".//{NS}tpRetISSQN") == "1" and dps.find(f".//{NS}pAliq") is None


def test_email_usa_valores_oficiais_de_retencao(seeded):
    c = seeded.query(Client).filter_by(tax_id="11000111000114").one()
    c.issqn_withheld = True
    seeded.query(IssuerCompany).one().issqn_sn_rate_percent = Decimal("3.06")
    seeded.commit()
    preissue_service.generate(seeded, issuer_service.default(seeded), COMP)
    pi = next(p for p in seeded.query(PreIssue).all() if "ALFA" in p.client.legal_name)
    preissue_service.validate(seeded, pi, None)
    assert IssueService(seeded).issue_one(pi.id, None).ok
    issue = seeded.get(NfseIssue, seeded.get(PreIssue, pi.id).issue.id)
    c.email_body_template = "Valor {valor} | ISS retido {iss_retido} | Líquido {valor_liquido}"
    seeded.commit()
    settings = Settings(**{**get_settings().model_dump(), "email_enabled": True, "smtp_host": "smtp.test"})
    svc = EmailService(seeded, settings, sender=lambda m, s: None, storage=XmlStorage(settings.xml_storage_dir))
    iss = (pi.amount * Decimal("0.0306")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def brl(v: Decimal) -> str:
        return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    body = svc.preview(issue)["body"]
    assert body == f"Valor {brl(pi.amount)} | ISS retido {brl(iss)} | Líquido {brl(pi.amount - iss)}"
    # Sem o XML oficial, nada é inventado: líquido = valor e ISS retido zerado.
    issue.nfse_xml_storage_ref = None
    assert svc.preview(issue)["body"] == f"Valor {brl(pi.amount)} | ISS retido R$ 0,00 | Líquido {brl(pi.amount)}"
