from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import current_issuer, get_current_user
from app.audit import service as audit
from app.core.db import get_db
from app.core.exceptions import DomainError
from app.models import IssuerCompany, ServiceModel, User
from app.schemas import ServiceModelCreate, ServiceModelOut, ServiceModelUpdate
from app.services import issuer_service

router = APIRouter(prefix="/api/service-models", tags=["service-models"], dependencies=[Depends(get_current_user)])


@router.get("", response_model=list[ServiceModelOut])
def list_models(
    include_inactive: bool = True, db: Session = Depends(get_db), issuer: IssuerCompany = Depends(current_issuer)
) -> list[ServiceModelOut]:
    stmt = select(ServiceModel).where(ServiceModel.issuer_id == issuer.id).order_by(ServiceModel.name)
    if not include_inactive:
        stmt = stmt.where(ServiceModel.is_active.is_(True))
    return [ServiceModelOut.model_validate(m) for m in db.scalars(stmt).all()]


@router.post("", response_model=ServiceModelOut, status_code=201)
def create_model(
    body: ServiceModelCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> ServiceModelOut:
    m = ServiceModel(**body.model_dump(), issuer_id=issuer.id)
    db.add(m)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise DomainError("Já existe modelo com este nome.") from None
    audit.record(
        db,
        action="service_model.create",
        result="success",
        user=user,
        entity_type="service_model",
        entity_id=m.id,
        issuer_id=issuer.id,
    )
    db.commit()
    return ServiceModelOut.model_validate(m)


@router.put("/{model_id}", response_model=ServiceModelOut)
def update_model(
    model_id: int,
    body: ServiceModelUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> ServiceModelOut:
    """Alterações afetam apenas emissões futuras: NFS-e emitidas ficam preservadas no XML armazenado."""
    m = issuer_service.get_scoped(db, ServiceModel, model_id, issuer, "Modelo não encontrado.")
    for k, v in body.model_dump().items():
        setattr(m, k, v)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise DomainError("Já existe modelo com este nome.") from None
    audit.record(
        db,
        action="service_model.update",
        result="success",
        user=user,
        entity_type="service_model",
        entity_id=m.id,
        issuer_id=issuer.id,
    )
    db.commit()
    return ServiceModelOut.model_validate(m)
