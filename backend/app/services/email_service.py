"""E-mail de faturamento: envia ao tomador o PDF e o XML da NFS-e emitida.

Regras:
- Destinatários por cliente (email_to_json); vazio -> e-mail principal + adicionais.
- Assunto/corpo: modelo do cliente > modelo padrão do emitente > modelo do sistema.
- Fora de produção, TODO envio é redirecionado (email_homolog_redirect/smtp_from) e marcado.
- Falha de e-mail nunca afeta a emissão; fica registrada em email_dispatches para reenvio.
"""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import Settings, get_settings
from app.core.exceptions import DomainError, NotFoundError
from app.domain.enums import IssueStatus
from app.domain.rules import is_valid_email
from app.models import Client, EmailDispatch, IssuerCompany, NfseIssue, User
from app.services import danfse_service
from app.services.storage_service import XmlStorage

DEFAULT_SUBJECT = "NFS-e nº {numero_nfse} - {empresa} - Competência {competencia}"
DEFAULT_BODY = """Prezados(as), {cliente}

Informamos o faturamento referente à competência {competencia}.

Segue em anexo a Nota Fiscal de Serviço eletrônica (NFS-e) nº {numero_nfse}, emitida em {data_emissao}, no valor de {valor}.

Descrição: {descricao}

Chave de acesso: {chave}
Consulta pública (informe a chave de acesso): {link_consulta}

Em caso de dúvidas, estamos à disposição.

Atenciosamente,
{empresa}"""

PLACEHOLDERS = {
    "cliente": "Razão social do cliente",
    "competencia": "Mês/ano de competência (ex.: 10/2026)",
    "numero_nfse": "Número da NFS-e",
    "valor": "Valor do serviço (R$)",
    "valor_liquido": "Valor líquido da NFS-e (R$), já descontado o ISS retido",
    "iss_retido": "ISS retido pelo tomador (R$); R$ 0,00 quando não há retenção",
    "descricao": "Descrição do serviço",
    "data_emissao": "Data de emissão da NFS-e",
    "chave": "Chave de acesso (50 dígitos)",
    "link_consulta": "Endereço da consulta pública (informar a chave)",
    "empresa": "Razão social da empresa emitente",
}


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:  # placeholder desconhecido permanece literal
        return "{" + key + "}"


def render(template: str, values: dict) -> str:
    return template.format_map(_SafeDict(values))


def _money(v) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def template_values(issue: NfseIssue, issuer: IssuerCompany | None, nfse_xml: bytes | None = None) -> dict:
    pi = issue.pre_issue
    y, m = pi.competence_month.split("-")
    # Retenção: valores oficiais do XML da NFS-e (a SEFIN é quem calcula vISSQN e vLiq).
    ret = {"v_liq": _money(pi.amount), "v_issqn": "R$ 0,00"}
    if nfse_xml:
        try:
            ret = danfse_service.withholding_summary(nfse_xml)
        except Exception as exc:  # XML ilegível não pode impedir o e-mail
            logger.warning("Retenção não lida do XML da NFS-e {n}: {e}", n=issue.nfse_number, e=type(exc).__name__)
    return {
        "cliente": pi.client.legal_name,
        "competencia": f"{m}/{y}",
        "numero_nfse": issue.nfse_number or "",
        "valor": _money(pi.amount),
        "valor_liquido": ret["v_liq"],
        "iss_retido": ret["v_issqn"],
        "descricao": pi.description,
        "data_emissao": issue.issued_at.strftime("%d/%m/%Y") if issue.issued_at else "",
        "chave": issue.access_key or "",
        "link_consulta": danfse_service.CONSULTA_URL,
        "empresa": issuer.legal_name if issuer else "",
    }


def recipients(client: Client) -> tuple[list[str], list[str]]:
    to = [e for e in (client.email_to_json or []) if is_valid_email(e)]
    if not to:
        to = [e for e in [client.primary_email, *(client.extra_emails_json or [])] if is_valid_email(e)]
    cc = [e for e in (client.email_cc_json or []) if is_valid_email(e) and e not in to]
    return list(dict.fromkeys(to)), cc


def compose(issue: NfseIssue, issuer: IssuerCompany | None, nfse_xml: bytes | None = None) -> tuple[str, str]:
    c = issue.pre_issue.client
    subject_t = c.email_subject_template or (issuer.email_subject_template if issuer else None) or DEFAULT_SUBJECT
    body_t = c.email_body_template or (issuer.email_body_template if issuer else None) or DEFAULT_BODY
    values = template_values(issue, issuer, nfse_xml)
    return render(subject_t, values).replace("\n", " ").strip(), render(body_t, values)


@dataclass
class OutgoingEmail:
    to: list[str]
    cc: list[str]
    subject: str
    body: str
    attachments: list[tuple[str, bytes, str, str]] = field(default_factory=list)  # nome, conteúdo, tipo, subtipo
    # Identidade do emitente (a conta SMTP é única): nulo = usa o remetente/resposta globais (SMTP_FROM*).
    from_name: str | None = None
    reply_to: str | None = None


Sender = Callable[[OutgoingEmail, Settings], None]


def smtp_sender(mail: OutgoingEmail, s: Settings) -> None:
    msg = EmailMessage()
    msg["From"] = formataddr((mail.from_name or s.smtp_from_name, s.smtp_from))
    msg["To"] = ", ".join(mail.to)
    if mail.cc:
        msg["Cc"] = ", ".join(mail.cc)
    msg["Reply-To"] = mail.reply_to or s.smtp_from
    msg["Subject"] = mail.subject
    msg["Message-ID"] = make_msgid(domain=(s.smtp_from or "localhost").split("@")[-1])
    msg.set_content(mail.body)
    for name, content, maintype, subtype in mail.attachments:
        msg.add_attachment(content, maintype=maintype, subtype=subtype, filename=name)
    ctx = ssl.create_default_context()
    if s.smtp_port == 465:
        server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout, context=ctx)
    else:
        server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout)
    with server:
        if s.smtp_port != 465 and s.smtp_starttls:
            server.starttls(context=ctx)
        if s.smtp_user:
            server.login(s.smtp_user, s.smtp_password or "")
        server.send_message(msg, to_addrs=[*mail.to, *mail.cc])


class EmailService:
    def __init__(
        self,
        db: Session,
        settings: Settings | None = None,
        sender: Sender | None = None,
        storage: XmlStorage | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.sender = sender or smtp_sender
        self.storage = storage or XmlStorage(self.settings.xml_storage_dir)

    def _issuer(self, issue: NfseIssue) -> IssuerCompany | None:
        return self.db.get(IssuerCompany, issue.issuer_id)

    def _nfse_xml(self, issue: NfseIssue) -> bytes | None:
        if not issue.nfse_xml_storage_ref:
            return None
        try:
            return self.storage.read(issue.nfse_xml_storage_ref)
        except (OSError, ValueError):
            return None

    def preview(self, issue: NfseIssue) -> dict:
        to, cc = recipients(issue.pre_issue.client)
        subject, body = compose(issue, self._issuer(issue), self._nfse_xml(issue))
        redirect = self._redirect_target()
        return {
            "to": to,
            "cc": cc,
            "subject": subject,
            "body": body,
            "redirected_to": redirect,
            "enabled": self.settings.email_enabled and self.settings.smtp_configured,
        }

    def _redirect_target(self) -> str | None:
        if self.settings.nfse_env == "producao":
            return None
        return self.settings.email_homolog_redirect or self.settings.smtp_from

    def already_sent(self, issue_id: int) -> bool:
        return (
            self.db.scalars(
                select(EmailDispatch.id).where(
                    EmailDispatch.nfse_issue_id == issue_id, EmailDispatch.status == "ENVIADO"
                )
            ).first()
            is not None
        )

    def send_for_issue(self, issue_id: int, *, trigger: str, user: User | None = None) -> EmailDispatch:
        issue = self.db.get(NfseIssue, issue_id)
        if issue is None:
            raise NotFoundError("Emissão não encontrada.")
        if issue.status != IssueStatus.EMITIDO:
            raise DomainError("Só é possível enviar e-mail de NFS-e emitida.")
        if not (self.settings.email_enabled and self.settings.smtp_configured):
            raise DomainError("Envio de e-mail desabilitado ou SMTP não configurado (EMAIL_ENABLED/SMTP_*).")
        client = issue.pre_issue.client
        to, cc = recipients(client)
        if not to:
            raise DomainError(f"Cliente {client.legal_name} sem e-mail válido para faturamento.")
        issuer = self._issuer(issue)
        subject, body = compose(issue, issuer, self._nfse_xml(issue))
        redirect = self._redirect_target()
        real_to, real_cc = to, cc
        if redirect:
            body = f"[HOMOLOGAÇÃO - destinatários reais: {', '.join(to + cc)}]\n\n{body}"
            subject = f"[HOMOLOGAÇÃO] {subject}"
            to, cc = [redirect], []
        dispatch = EmailDispatch(
            nfse_issue_id=issue.id,
            trigger=trigger,
            status="FALHA",
            to_json=real_to,
            cc_json=real_cc,
            redirected=bool(redirect),
            subject=subject[:300],
            user_id=user.id if user else None,
        )
        try:
            pdf = danfse_service.get_pdf(issue, self.settings, self.storage)
            dispatch.pdf_source = pdf.source
            mail = OutgoingEmail(
                to=to,
                cc=cc,
                subject=subject,
                body=body,
                from_name=issuer.email_from_name if issuer else None,
                reply_to=issuer.email_reply_to if issuer else None,
                attachments=[
                    (f"NFSe-{issue.nfse_number}.pdf", pdf.content, "application", "pdf"),
                    (
                        f"NFSe-{issue.nfse_number}.xml",
                        self.storage.read(issue.nfse_xml_storage_ref),
                        "application",
                        "xml",
                    ),
                ],
            )
            self.sender(mail, self.settings)
            dispatch.status = "ENVIADO"
        except (smtplib.SMTPException, OSError, RuntimeError, ValueError) as exc:
            dispatch.error = f"{type(exc).__name__}: {str(exc)[:500]}"
            logger.warning("Falha no e-mail da NFS-e {n}: {e}", n=issue.nfse_number, e=dispatch.error)
        self.db.add(dispatch)
        audit.record(
            self.db,
            action="email.send",
            result="success" if dispatch.status == "ENVIADO" else "failure",
            user=user,
            entity_type="nfse_issue",
            entity_id=issue.id,
            issuer_id=issue.issuer_id,
            metadata={
                "trigger": trigger,
                "redirected": dispatch.redirected,
                "pdf": dispatch.pdf_source,
                "destinatarios": len(real_to) + len(real_cc),
            },
        )
        self.db.commit()
        return dispatch

    def auto_send(self, issue_ids: list[int]) -> list[EmailDispatch]:
        """Envio automático pós-emissão: respeita a opção do cliente e não reenvia o que já foi enviado."""
        out = []
        if not (self.settings.email_enabled and self.settings.smtp_configured):
            return out
        for iid in issue_ids:
            issue = self.db.get(NfseIssue, iid)
            if issue is None or issue.status != IssueStatus.EMITIDO or self.already_sent(iid):
                continue
            issuer = self._issuer(issue)
            if issuer is None or not issuer.email_auto_enabled:
                continue  # emitente novo nasce com o envio automático desligado
            if not issue.pre_issue.client.email_auto_send:
                continue
            try:
                out.append(self.send_for_issue(iid, trigger="AUTOMATICO"))
            except DomainError as exc:
                logger.warning("E-mail automático não enviado (emissão {i}): {e}", i=iid, e=exc.message)
        return out
