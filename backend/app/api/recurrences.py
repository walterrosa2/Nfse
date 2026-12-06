from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_issuer, get_current_user
from app.api.serializers import recurrence_out
from app.audit import service as audit
from app.core.db import get_db
from app.core.exceptions import ValidationFailedError
from app.models import Client, IssuerCompany, Recurrence, ServiceModel, User
from app.schemas import RecurrenceCreate, RecurrenceOut, RecurrenceUpdate
from app.services import issuer_service

router = APIRouter(prefix="/api/recurrences", tags=["recurrences"], dependencies=[Depends(get_current_user)])


def _check(db: Session, issuer: IssuerCompany, body: RecurrenceCreate | RecurrenceUpdate) -> None:
    # cliente e modelo precisam ser do MESMO emitente da recorrência
    issuer_service.get_scoped(db, Client, body.client_id, issuer, "Cliente não encontrado.")
    issuer_service.get_scoped(db, ServiceModel, body.service_model_id, issuer, "Modelo de serviço não encontrado.")
    if body.end_date and body.end_date < body.start_date:
        raise ValidationFailedError("Data fim anterior à data início.")


@router.get("", response_model=list[RecurrenceOut])
def list_recurrences(
    db: Session = Depends(get_db), issuer: IssuerCompany = Depends(current_issuer)
) -> list[RecurrenceOut]:
    recs = (
        db.scalars(select(Recurrence).where(Recurrence.issuer_id == issuer.id).order_by(Recurrence.id)).unique().all()
    )
    return sorted((recurrence_out(r) for r in recs), key=lambda r: r.client_name)


@router.post("", response_model=RecurrenceOut, status_code=201)
def create_recurrence(
    body: RecurrenceCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> RecurrenceOut:
    _check(db, issuer, body)
    r = Recurrence(**body.model_dump(), issuer_id=issuer.id)
    db.add(r)
    db.flush()
    audit.record(
        db,
        action="recurrence.create",
        result="success",
        user=user,
        entity_type="recurrence",
        entity_id=r.id,
        issuer_id=issuer.id,
        metadata={"amount": str(r.default_amount)},
    )
    db.commit()
    db.refresh(r)
    return recurrence_out(r)


@router.put("/{recurrence_id}", response_model=RecurrenceOut)
def update_recurrence(
    recurrence_id: int,
    body: RecurrenceUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> RecurrenceOut:
    r = issuer_service.get_scoped(db, Recurrence, recurrence_id, issuer, "Recorrência não encontrada.")
    _check(db, issuer, body)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    audit.record(
        db,
        action="recurrence.update",
        result="success",
        user=user,
        entity_type="recurrence",
        entity_id=r.id,
        issuer_id=issuer.id,
        metadata={"amount": str(r.default_amount), "active": r.is_active},
    )
    db.commit()
    db.refresh(r)
    return recurrence_out(r)
