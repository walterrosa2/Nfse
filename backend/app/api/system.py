from __future__ import annotations

import smtplib

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import current_issuer, get_current_user, optional_issuer
from app.api.serializers import issuer_out
from app.core.config import get_settings
from app.core.db import get_db
from app.core.exceptions import DomainError
from app.models import AuditEvent, IssuerCompany, User
from app.schemas import AuditEventOut, IssuerOut, IssuerUpdate, MessageResponse, MunicipalityOut, SystemInfo
from app.services import ibge_service, issuer_service
from app.services.certificate_service import CertificateError, certificate_configured, load_certificate
from app.services.email_service import DEFAULT_BODY, DEFAULT_SUBJECT, PLACEHOLDERS, OutgoingEmail, smtp_sender

router = APIRouter(prefix="/api", tags=["system"], dependencies=[Depends(get_current_user)])


@router.get("/system", response_model=SystemInfo)
def system_info(issuer: IssuerCompany | None = Depends(optional_issuer)) -> SystemInfo:
    s = get_settings()
    configured = certificate_configured(issuer, s)
    cert_info, cert_error = None, None
    if configured:
        try:
            cert_info = load_certificate(s, issuer).info()  # somente metadados públicos (RNF01)
        except CertificateError as exc:
            cert_error = str(exc)
    return SystemInfo(
        app_version=s.app_version,
        nfse_env=s.nfse_env,
        nfse_provider=s.nfse_provider,
        tp_amb=s.tp_amb,
        xsd_version=s.xsd_dir.name,
        layout_version=s.nfse_layout_version,
        dps_layout=s.dps_layout,
        dps_layout_auto=s.dps_layout_adaptive,
        certificate_configured=configured,
        certificate=cert_info,
        certificate_error=cert_error,
        email_enabled=s.email_enabled and s.smtp_configured,
        email_from=s.smtp_from,
        email_redirect_to=None if s.nfse_env == "producao" else (s.email_homolog_redirect or s.smtp_from),
        danfse_source=s.danfse_source,
        issuer_id=issuer.id if issuer else None,
    )


@router.get("/email/placeholders")
def email_placeholders() -> dict:
    return {"placeholders": PLACEHOLDERS, "default_subject": DEFAULT_SUBJECT, "default_body": DEFAULT_BODY}


@router.post("/email/test", response_model=MessageResponse)
def email_test(
    user: User = Depends(get_current_user), issuer: IssuerCompany | None = Depends(optional_issuer)
) -> MessageResponse:
    """Envia um e-mail simples ao remetente configurado (valida SMTP sem envolver clientes)."""
    s = get_settings()
    if not s.smtp_configured:
        raise DomainError("SMTP não configurado.")
    target = s.email_homolog_redirect or s.smtp_from
    try:
        smtp_sender(
            OutgoingEmail(
                to=[target],
                cc=[],
                subject="[Emissor NFS-e] Teste de configuração de e-mail",
                body=f"E-mail de teste enviado por {user.email} (ambiente {s.nfse_env}).",
                from_name=issuer.email_from_name if issuer else None,
                reply_to=issuer.email_reply_to if issuer else None,
            ),
            s,
        )
    except (smtplib.SMTPException, OSError) as exc:
        raise DomainError(f"Falha no SMTP: {type(exc).__name__}: {str(exc)[:300]}") from None
    return MessageResponse(message=f"E-mail de teste enviado para {target}.")


@router.get("/issuer", response_model=IssuerOut)
def get_issuer_endpoint(db: Session = Depends(get_db), issuer: IssuerCompany = Depends(current_issuer)) -> IssuerOut:
    return issuer_out(issuer, has_issued=issuer_service.has_issued(db, issuer))


@router.put("/issuer", response_model=IssuerOut)
def update_issuer(
    body: IssuerUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> IssuerOut:
    changes = body.model_dump(exclude_unset=True)
    if changes.get("email_auto_enabled") is None:
        changes.pop("email_auto_enabled", None)
    issuer_service.update(db, issuer, changes, user)
    return issuer_out(issuer, has_issued=issuer_service.has_issued(db, issuer))


@router.get("/municipalities", response_model=list[MunicipalityOut])
def municipalities(q: str = Query(min_length=2, max_length=60), uf: str | None = None) -> list[MunicipalityOut]:
    by_name, _ = ibge_service._table()
    nq = ibge_service._norm(q)
    out = []
    for (u, name), code in by_name.items():
        if (uf is None or u == uf.upper()) and nq in name:
            mun, muf = ibge_service.describe(code)
            out.append(MunicipalityOut(codigo_ibge=code, municipio=mun, uf=muf))
    out.sort(key=lambda m: (not ibge_service._norm(m.municipio).startswith(nq), m.municipio))
    return out[:20]


@router.get("/audit-events", response_model=list[AuditEventOut])
def audit_events(
    limit: int = Query(100, le=500),
    entity_type: str | None = None,
    entity_id: str | None = None,
    db: Session = Depends(get_db),
    issuer: IssuerCompany = Depends(current_issuer),
) -> list[AuditEventOut]:
    # Eventos anteriores à v0.4.0 não têm emitente: pertencem ao emitente padrão (ENTHUS).
    scope = AuditEvent.issuer_id == issuer.id
    if issuer.is_default:
        scope = or_(scope, AuditEvent.issuer_id.is_(None))
    stmt = select(AuditEvent).where(scope).order_by(AuditEvent.id.desc()).limit(limit)
    if entity_type:
        stmt = stmt.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    return [AuditEventOut.model_validate(e) for e in db.scalars(stmt).all()]
