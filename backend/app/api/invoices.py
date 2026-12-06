from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import current_issuer, get_current_user
from app.api.serializers import issue_detail, issue_list_item
from app.audit import service as audit
from app.core.db import SessionLocal, get_db
from app.core.exceptions import AppError, NotFoundError
from app.models import Client, EmailDispatch, IssuerCompany, NfseIssue, PreIssue, User
from app.schemas import (
    EmailDispatchOut,
    EmailPreview,
    IssueBatchResponse,
    IssueDetail,
    IssueItemResult,
    IssueListItem,
    IssueRequest,
)
from app.services import danfse_service, issuer_service
from app.services.email_service import EmailService
from app.services.issue_service import IssueService
from app.services.storage_service import XmlStorage


def _normalize_key(value: str) -> str:
    """Chave de acesso sem separadores. A NT 009 (release 3) prevê letras na chave: não descartar."""
    return re.sub(r"[^0-9A-Za-z]", "", value or "").upper()


router = APIRouter(prefix="/api/issues", tags=["issues"], dependencies=[Depends(get_current_user)])


def auto_email_job(pre_issue_ids: list[int]) -> None:
    """Envio automático do e-mail de faturamento, fora da requisição de emissão (sessão própria)."""
    with SessionLocal() as db:
        ids = list(db.scalars(select(NfseIssue.id).where(NfseIssue.pre_issue_id.in_(pre_issue_ids))))
        EmailService(db).auto_send(ids)


@router.post("", response_model=IssueBatchResponse)
def issue(
    body: IssueRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> IssueBatchResponse:
    if body.issuer_id is not None and body.issuer_id != issuer.id:
        raise AppError("O emitente do lote difere do emitente selecionado; nada foi enviado.")
    # CA15: o lote inteiro é recusado, antes de alocar número ou enviar, se houver pré-emissão de outro emitente.
    results = IssueService(db).issue_many(body.pre_issue_ids, user, issuer=issuer)
    items = [IssueItemResult(**r.as_dict()) for r in results]
    ok = [r.pre_issue_id for r in items if r.ok]
    if ok:
        background.add_task(auto_email_job, ok)
    return IssueBatchResponse(results=items, succeeded=len(ok), failed=len(items) - len(ok))


@router.post("/reconcile/{pre_issue_id}", response_model=IssueItemResult)
def reconcile(
    pre_issue_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> IssueItemResult:
    issuer_service.get_scoped(db, PreIssue, pre_issue_id, issuer, "Pré-emissão não encontrada.")
    result = IssueService(db).reconcile(pre_issue_id, user)
    if result.ok and result.access_key:
        background.add_task(auto_email_job, [pre_issue_id])
    return IssueItemResult(**result.as_dict())


def _get_issue(db: Session, issuer: IssuerCompany, issue_id: int) -> NfseIssue:
    return issuer_service.get_scoped(db, NfseIssue, issue_id, issuer, "Emissão não encontrada.")


@router.get("/{issue_id}/pdf")
def download_pdf(
    issue_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> Response:
    i = _get_issue(db, issuer, issue_id)
    if not i.nfse_xml_storage_ref or not i.access_key:
        raise NotFoundError("NFS-e sem XML oficial; PDF indisponível.")
    pdf = danfse_service.get_pdf(i)
    audit.record(
        db,
        action="issue.download_pdf",
        result="success",
        user=user,
        entity_type="nfse_issue",
        entity_id=i.id,
        issuer_id=issuer.id,
        metadata={"source": pdf.source},
    )
    db.commit()
    return Response(
        pdf.content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="NFSe-{i.nfse_number}.pdf"',
            "Cache-Control": "no-store",
            "X-PDF-Source": pdf.source,
        },
    )


@router.get("/{issue_id}/email/preview", response_model=EmailPreview)
def email_preview(
    issue_id: int, db: Session = Depends(get_db), issuer: IssuerCompany = Depends(current_issuer)
) -> EmailPreview:
    return EmailPreview(**EmailService(db).preview(_get_issue(db, issuer, issue_id)))


@router.post("/{issue_id}/email", response_model=EmailDispatchOut)
def send_email(
    issue_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> EmailDispatchOut:
    _get_issue(db, issuer, issue_id)
    return EmailDispatchOut.model_validate(EmailService(db).send_for_issue(issue_id, trigger="MANUAL", user=user))


@router.get("/{issue_id}/emails", response_model=list[EmailDispatchOut])
def list_emails(
    issue_id: int, db: Session = Depends(get_db), issuer: IssuerCompany = Depends(current_issuer)
) -> list[EmailDispatchOut]:
    _get_issue(db, issuer, issue_id)
    rows = db.scalars(
        select(EmailDispatch).where(EmailDispatch.nfse_issue_id == issue_id).order_by(EmailDispatch.id.desc())
    ).all()
    return [EmailDispatchOut.model_validate(r) for r in rows]


@router.get("", response_model=list[IssueListItem])
def list_issues(
    competence: str | None = None,
    client_id: int | None = None,
    status: str | None = None,
    nfse_number: str | None = None,
    access_key: str | None = None,
    q: str | None = Query(None, max_length=100),
    db: Session = Depends(get_db),
    issuer: IssuerCompany = Depends(current_issuer),
) -> list[IssueListItem]:
    stmt = (
        select(NfseIssue)
        .join(PreIssue, NfseIssue.pre_issue_id == PreIssue.id)
        .join(Client, PreIssue.client_id == Client.id)
        .where(NfseIssue.issuer_id == issuer.id, NfseIssue.attempts > 0)
    )
    if competence:
        stmt = stmt.where(PreIssue.competence_month == competence)
    if client_id:
        stmt = stmt.where(PreIssue.client_id == client_id)
    if status:
        stmt = stmt.where(NfseIssue.status == status)
    if nfse_number:
        stmt = stmt.where(NfseIssue.nfse_number == nfse_number.strip())
    if access_key:
        stmt = stmt.where(NfseIssue.access_key == _normalize_key(access_key))
    if q:
        stmt = stmt.where(
            or_(Client.legal_name.ilike(f"%{q}%"), NfseIssue.access_key.like(f"%{_normalize_key(q) or q}%"))
        )
    rows = db.scalars(stmt.order_by(NfseIssue.updated_at.desc())).unique().all()
    return [issue_list_item(i) for i in rows]


@router.get("/{issue_id}", response_model=IssueDetail)
def get_issue(
    issue_id: int, db: Session = Depends(get_db), issuer: IssuerCompany = Depends(current_issuer)
) -> IssueDetail:
    return issue_detail(_get_issue(db, issuer, issue_id))


@router.get("/{issue_id}/xml/{kind}")
def download_xml(
    issue_id: int,
    kind: Literal["dps", "nfse"],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> Response:
    i = _get_issue(db, issuer, issue_id)
    ref = i.dps_xml_storage_ref if kind == "dps" else i.nfse_xml_storage_ref
    if not ref:
        raise NotFoundError("XML não disponível.")
    content = XmlStorage().read(ref)
    name = f"{i.dps_id}.xml" if kind == "dps" else f"NFSe-{i.nfse_number or i.access_key}.xml"
    audit.record(
        db,
        action="issue.download_xml",
        result="success",
        user=user,
        entity_type="nfse_issue",
        entity_id=i.id,
        issuer_id=issuer.id,
        metadata={"kind": kind},
    )
    db.commit()
    return Response(
        content,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )
