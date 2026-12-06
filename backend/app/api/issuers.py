"""Cadastro de empresas emitentes (multi-emitente, v0.4.0). Não há exclusão: só desativação."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.serializers import issuer_out
from app.core.db import get_db
from app.core.exceptions import NotFoundError
from app.models import IssuerCompany, User
from app.schemas import IssuerCreate, IssuerOut, IssuerUpdate
from app.services import issuer_service

router = APIRouter(prefix="/api/issuers", tags=["issuers"], dependencies=[Depends(get_current_user)])


def _get(db: Session, issuer_id: int) -> IssuerCompany:
    issuer = db.get(IssuerCompany, issuer_id)
    if issuer is None:
        raise NotFoundError("Emitente não encontrado.")
    return issuer


def _out(db: Session, issuer: IssuerCompany) -> IssuerOut:
    return issuer_out(issuer, has_issued=issuer_service.has_issued(db, issuer))


@router.get("", response_model=list[IssuerOut])
def list_issuers(include_inactive: bool = Query(True), db: Session = Depends(get_db)) -> list[IssuerOut]:
    return [_out(db, i) for i in issuer_service.list_all(db, include_inactive=include_inactive)]


@router.post("", response_model=IssuerOut, status_code=201)
def create_issuer(
    body: IssuerCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> IssuerOut:
    """Cria o emitente com o envio automático de e-mail DESLIGADO e sem ser o padrão."""
    return _out(db, issuer_service.create(db, body.model_dump(exclude_unset=True), user))


@router.get("/{issuer_id}", response_model=IssuerOut)
def get_issuer(issuer_id: int, db: Session = Depends(get_db)) -> IssuerOut:
    return _out(db, _get(db, issuer_id))


@router.put("/{issuer_id}", response_model=IssuerOut)
def update_issuer(
    issuer_id: int, body: IssuerUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> IssuerOut:
    changes = body.model_dump(exclude_unset=True)
    if changes.get("email_auto_enabled") is None:
        changes.pop("email_auto_enabled", None)
    return _out(db, issuer_service.update(db, _get(db, issuer_id), changes, user))


@router.post("/{issuer_id}/deactivate", response_model=IssuerOut)
def deactivate(issuer_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> IssuerOut:
    return _out(db, issuer_service.set_active(db, _get(db, issuer_id), False, user))


@router.post("/{issuer_id}/activate", response_model=IssuerOut)
def activate(issuer_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> IssuerOut:
    return _out(db, issuer_service.set_active(db, _get(db, issuer_id), True, user))
