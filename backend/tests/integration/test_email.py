"""E-mail de faturamento: destinatários, modelos, redirecionamento fora de produção, histórico e falhas."""

import smtplib
from datetime import date

import pytest

from app.core.config import Settings, get_settings
from app.core.exceptions import DomainError
from app.models import Client, EmailDispatch, IssuerCompany, NfseIssue, PreIssue
from app.services import issuer_service, preissue_service
from app.services.danfse_service import parse_nfse
from app.services.email_service import EmailService, recipients, render
from app.services.issue_service import IssueService
from app.services.storage_service import XmlStorage

COMP = date.today().strftime("%Y-%m")


class FakeSender:
    def __init__(self, fail: bool = False):
        self.sent, self.fail = [], fail

    def __call__(self, mail, settings):
        if self.fail:
            raise smtplib.SMTPAuthenticationError(535, b"auth failed")
        self.sent.append(mail)


def _settings(**kw) -> Settings:
    base = {
        **get_settings().model_dump(),
        "email_enabled": True,
        "smtp_host": "smtp.test",
        "smtp_from": "fat@enthus.test",
        "danfse_source": "local",
    }
    return Settings(**{**base, **kw})


def _issued(db, name="ALFA") -> NfseIssue:
    preissue_service.generate(db, issuer_service.default(db), COMP)
    pi = next(p for p in db.query(PreIssue).all() if name in p.client.legal_name)
    preissue_service.validate(db, pi, None)
    assert IssueService(db).issue_one(pi.id, None).ok
    return db.get(PreIssue, pi.id).issue


def test_destinatarios_padrao_e_personalizados(seeded):
    c = seeded.query(Client).filter_by(tax_id="11000111000114").one()
    c.extra_emails_json = ["contato@alfa.example"]
    assert recipients(c) == (["financeiro@alfa.example", "contato@alfa.example"], [])
    c.email_to_json, c.email_cc_json = ["fin@alfa.example"], ["fin@alfa.example", "dir@alfa.example", "x"]
    assert recipients(c) == (["fin@alfa.example"], ["dir@alfa.example"])


def test_render_placeholders():
    assert render("NF {numero_nfse} {desconhecido}", {"numero_nfse": "7"}) == "NF 7 {desconhecido}"


def test_homologacao_redireciona_e_anexa_pdf_xml(seeded):
    issue = _issued(seeded)
    sender = FakeSender()
    d = EmailService(seeded, settings=_settings(), sender=sender).send_for_issue(issue.id, trigger="MANUAL")
    mail = sender.sent[0]
    assert d.status == "ENVIADO" and d.redirected and d.to_json == ["financeiro@alfa.example"]
    assert mail.to == ["fat@enthus.test"] and mail.cc == []  # nunca vai ao cliente fora de produção
    assert mail.subject.startswith("[HOMOLOGAÇÃO]") and issue.nfse_number in mail.subject
    names = [a[0] for a in mail.attachments]
    assert names == [f"NFSe-{issue.nfse_number}.pdf", f"NFSe-{issue.nfse_number}.xml"]
    assert mail.attachments[0][1].startswith(b"%PDF") and d.pdf_source == "LOCAL"
    assert "R$ 3.000,00" in mail.body and "EMPRESA ALFA CONSTRUCOES LTDA" in mail.body


def test_producao_envia_ao_cliente_com_modelo_do_cliente(seeded, cert_files):
    pfx, pwd = cert_files
    issue = _issued(seeded)
    c = issue.pre_issue.client
    c.email_to_json, c.email_cc_json = ["contato@alfa.example"], ["financeiro@alfa.example"]
    c.email_subject_template = "Faturamento {competencia} - NF {numero_nfse}"
    c.email_body_template = "Olá {cliente}, valor {valor}."
    seeded.commit()
    s = _settings(
        nfse_env="producao",
        nfse_production_confirmed=True,
        nfse_provider="sefin",
        nfse_cert_path=str(pfx),
        nfse_cert_password_file=str(pwd),
    )
    sender = FakeSender()
    d = EmailService(seeded, settings=s, sender=sender).send_for_issue(issue.id, trigger="MANUAL")
    mail = sender.sent[0]
    assert not d.redirected and mail.to == ["contato@alfa.example"] and mail.cc == ["financeiro@alfa.example"]
    assert mail.subject == f"Faturamento {COMP[5:]}/{COMP[:4]} - NF {issue.nfse_number}"
    assert mail.body == "Olá EMPRESA ALFA CONSTRUCOES LTDA, valor R$ 3.000,00."


def test_modelo_padrao_do_emitente(seeded):
    issue = _issued(seeded)
    seeded.query(IssuerCompany).one().email_subject_template = "Padrão ENTHUS {numero_nfse}"
    seeded.commit()
    sender = FakeSender()
    EmailService(seeded, settings=_settings(), sender=sender).send_for_issue(issue.id, trigger="MANUAL")
    assert sender.sent[0].subject == f"[HOMOLOGAÇÃO] Padrão ENTHUS {issue.nfse_number}"


def test_auto_send_idempotente_e_respeita_opcao_do_cliente(seeded):
    alfa, gama = _issued(seeded, "ALFA"), _issued(seeded, "GAMA")
    gama.pre_issue.client.email_auto_send = False
    seeded.commit()
    sender = FakeSender()
    svc = EmailService(seeded, settings=_settings(), sender=sender)
    assert len(svc.auto_send([alfa.id, gama.id])) == 1
    assert svc.auto_send([alfa.id]) == [] and len(sender.sent) == 1  # não reenvia


def test_falha_smtp_registrada_sem_afetar_emissao(seeded):
    issue = _issued(seeded)
    svc = EmailService(seeded, settings=_settings(), sender=FakeSender(fail=True))
    d = svc.send_for_issue(issue.id, trigger="MANUAL")
    assert d.status == "FALHA" and "SMTPAuthenticationError" in d.error
    assert seeded.get(NfseIssue, issue.id).status.value == "EMITIDO"
    assert seeded.query(EmailDispatch).count() == 1


def test_bloqueios(seeded):
    issue = _issued(seeded)
    with pytest.raises(DomainError):
        EmailService(seeded, settings=_settings(email_enabled=False), sender=FakeSender()).send_for_issue(
            issue.id, trigger="MANUAL"
        )
    c = issue.pre_issue.client
    c.primary_email, c.extra_emails_json, c.email_to_json = None, [], []
    seeded.commit()
    with pytest.raises(DomainError, match="sem e-mail"):
        EmailService(seeded, settings=_settings(), sender=FakeSender()).send_for_issue(issue.id, trigger="MANUAL")


def test_pdf_local_a_partir_do_xml(seeded):
    issue = _issued(seeded)
    d = parse_nfse(XmlStorage().read(issue.nfse_xml_storage_ref))
    assert d["numero"] == issue.nfse_number and d["toma_nome"] == "EMPRESA ALFA CONSTRUCOES LTDA"
    assert d["ctrib"] == "08.02.01" and d["nbs"] == "1.2205.19.00" and d["v_serv"] == "R$ 3.000,00"


@pytest.fixture
def email_on(monkeypatch):
    s = get_settings()
    for k, v in {
        "email_enabled": True,
        "smtp_host": "smtp.test",
        "smtp_from": "fat@enthus.test",
        "danfse_source": "local",
    }.items():
        monkeypatch.setattr(s, k, v)
    sender = FakeSender()
    monkeypatch.setattr("app.services.email_service.smtp_sender", sender)
    return sender


def test_api_emissao_dispara_email_automatico_e_endpoints(auth_api, email_on):
    items = auth_api.post("/api/pre-issues/generate", json={"competence": COMP}).json()["items"]
    alfa = next(i for i in items if "ALFA" in i["client_name"])
    auth_api.post(f"/api/pre-issues/{alfa['id']}/validate")
    assert auth_api.post("/api/issues", json={"pre_issue_ids": [alfa["id"]]}).json()["succeeded"] == 1
    assert len(email_on.sent) == 1  # background task executada pelo TestClient
    listed = auth_api.get("/api/issues").json()[0]
    assert listed["email_status"] == "ENVIADO"
    issue_id = listed["id"]
    pv = auth_api.get(f"/api/issues/{issue_id}/email/preview").json()
    assert pv["to"] == ["financeiro@alfa.example"] and pv["redirected_to"] == "fat@enthus.test"
    r = auth_api.get(f"/api/issues/{issue_id}/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF"
    assert auth_api.post(f"/api/issues/{issue_id}/email").json()["status"] == "ENVIADO"  # reenvio manual
    triggers = [e["trigger"] for e in auth_api.get(f"/api/issues/{issue_id}/emails").json()]
    assert triggers == ["MANUAL", "AUTOMATICO"]
    assert "numero_nfse" in auth_api.get("/api/email/placeholders").json()["placeholders"]


def test_api_cliente_salva_config_de_email(auth_api):
    c = next(x for x in auth_api.get("/api/clients").json() if "ALFA" in x["legal_name"])
    c.update(email_to=["Fin@Alfa.example"], email_cc=[], email_auto_send=False, email_body_template="  ")
    out = auth_api.put(f"/api/clients/{c['id']}", json=c).json()
    assert out["email_to"] == ["fin@alfa.example"] and out["email_auto_send"] is False
    assert out["email_body_template"] is None
    c["email_to"] = ["invalido"]
    assert auth_api.put(f"/api/clients/{c['id']}", json=c).status_code == 422
