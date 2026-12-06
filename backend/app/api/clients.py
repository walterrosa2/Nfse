from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import current_issuer, get_current_user
from app.api.serializers import client_out
from app.audit import service as audit
from app.core.db import get_db
from app.core.exceptions import DomainError, ValidationFailedError
from app.domain.enums import TaxIdType
from app.domain.rules import detect_tax_id_type, is_valid_email, normalize_cep, only_digits
from app.models import Client, IssuerCompany, User
from app.schemas import ClientCreate, ClientOut, ClientUpdate, ImportReportOut
from app.services import client_service, import_service, issuer_service

router = APIRouter(prefix="/api/clients", tags=["clients"], dependencies=[Depends(get_current_user)])

MAX_UPLOAD = 2 * 1024 * 1024


def _apply(c: Client, body: ClientCreate | ClientUpdate) -> None:
    t = detect_tax_id_type(body.tax_id)
    if t is None:
        raise ValidationFailedError("Documento deve ser CPF (11 dígitos) ou CNPJ (14 dígitos).")
    bad = [e for e in body.extra_emails if not is_valid_email(e)]
    if bad:
        raise ValidationFailedError("E-mails adicionais inválidos.", {"emails": bad})
    data = body.model_dump(exclude={"extra_emails", "email_to", "email_cc"})
    for k, v in data.items():
        setattr(c, k, v)
    c.tax_id_type = TaxIdType(t)
    c.zip_code = normalize_cep(body.zip_code)
    c.extra_emails_json = [e.strip().lower() for e in body.extra_emails]
    c.email_to_json = body.email_to
    c.email_cc_json = body.email_cc
    client_service.refresh_client_status(c)


@router.get("", response_model=list[ClientOut])
def list_clients(
    q: str | None = Query(None, max_length=100),
    status: str | None = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    issuer: IssuerCompany = Depends(current_issuer),
) -> list[ClientOut]:
    stmt = select(Client).where(Client.issuer_id == issuer.id).order_by(Client.legal_name)
    if not include_inactive:
        stmt = stmt.where(Client.is_active.is_(True))
    if status:
        stmt = stmt.where(Client.registration_status == status)
    if q:
        like = f"%{q.strip()}%"
        digits = only_digits(q)
        conds = [Client.legal_name.ilike(like), Client.primary_email.ilike(like), Client.city.ilike(like)]
        if digits:
            conds.append(Client.tax_id.like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    return [client_out(c) for c in db.scalars(stmt).all()]


@router.post("", response_model=ClientOut, status_code=201)
def create_client(
    body: ClientCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> ClientOut:
    c = Client(is_active=True, issuer_id=issuer.id)
    _apply(c, body)
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise DomainError("Já existe cliente com este documento.") from None
    audit.record(
        db,
        action="client.create",
        result="success",
        user=user,
        entity_type="client",
        entity_id=c.id,
        issuer_id=issuer.id,
    )
    db.commit()
    return client_out(c)


@router.get("/{client_id}", response_model=ClientOut)
def get_client(
    client_id: int, db: Session = Depends(get_db), issuer: IssuerCompany = Depends(current_issuer)
) -> ClientOut:
    return client_out(issuer_service.get_scoped(db, Client, client_id, issuer, "Cliente não encontrado."))


@router.put("/{client_id}", response_model=ClientOut)
def update_client(
    client_id: int,
    body: ClientUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> ClientOut:
    c = issuer_service.get_scoped(db, Client, client_id, issuer, "Cliente não encontrado.")
    _apply(c, body)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise DomainError("Já existe cliente com este documento.") from None
    audit.record(
        db,
        action="client.update",
        result="success",
        user=user,
        entity_type="client",
        entity_id=c.id,
        issuer_id=issuer.id,
        metadata={"status": c.registration_status.value, "active": c.is_active},
    )
    db.commit()
    return client_out(c)


@router.post("/import", response_model=ImportReportOut)
async def import_clients(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> ImportReportOut:
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise ValidationFailedError("Envie um arquivo .xlsx.")
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise ValidationFailedError("Arquivo excede 2 MB.")
    try:
        report = import_service.import_clients(db, content, user, issuer)
    except (ValueError, KeyError, OSError) as exc:
        db.rollback()
        raise ValidationFailedError(f"Planilha inválida: {type(exc).__name__}") from None
    return ImportReportOut(**report.as_dict())
