"""Emitentes (multi-emitente, v0.4.0): consulta, cadastro, edição e ativação.

Regras (specify.md CA08, EC07, EC08):
- um emitente é o PADRÃO (ENTHUS): é usado quando a requisição não indica outro;
- CNPJ único; não há exclusão, só desativação;
- depois da 1ª emissão, CNPJ e município (IBGE) ficam bloqueados;
- não se desativa o emitente padrão, o único ativo, nem um com nota em EMITINDO/PENDENTE_CONCILIACAO.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import get_settings
from app.core.exceptions import AppError, DomainError, NotFoundError, ValidationFailedError
from app.domain.enums import IssueStatus
from app.domain.rules import is_valid_cnpj, only_digits
from app.models import IssuerCompany, NfseIssue, User

LOCKED_AFTER_FIRST_ISSUE = ("cnpj", "ibge_code")


def default(db: Session) -> IssuerCompany | None:
    """Emitente padrão. Se (por dado legado) nenhum estiver marcado, o de menor id, como na v0.3.0."""
    found = db.scalars(select(IssuerCompany).where(IssuerCompany.is_default.is_(True)).limit(1)).first()
    if found is not None:
        return found
    return db.scalars(select(IssuerCompany).order_by(IssuerCompany.id).limit(1)).first()


def list_all(db: Session, *, include_inactive: bool = True) -> list[IssuerCompany]:
    stmt = select(IssuerCompany).order_by(IssuerCompany.is_default.desc(), IssuerCompany.legal_name)
    if not include_inactive:
        stmt = stmt.where(IssuerCompany.is_active.is_(True))
    return list(db.scalars(stmt).all())


def resolve(db: Session, issuer_id: int | None) -> IssuerCompany:
    """Emitente da requisição: o indicado (ativo) ou o padrão. Nunca devolve None."""
    if issuer_id is None:
        issuer = default(db)
        if issuer is None:
            raise NotFoundError("Empresa emitente não cadastrada.")
        return issuer
    issuer = db.get(IssuerCompany, issuer_id)
    if issuer is None or not issuer.is_active:
        raise AppError("Emitente inválido ou inativo.")
    return issuer


def get_scoped(db: Session, model, obj_id: int, issuer: IssuerCompany, not_found: str):
    """Busca por id restrita ao emitente: registro de outro emitente responde como inexistente (404)."""
    obj = db.get(model, obj_id)
    if obj is None or obj.issuer_id != issuer.id:
        raise NotFoundError(not_found)
    return obj


def has_issued(db: Session, issuer: IssuerCompany) -> bool:
    """Há emissão OU número de DPS já reservado: o Id da DPS embute CNPJ e município, então a identidade trava."""
    return (db.scalar(select(func.count(NfseIssue.id)).where(NfseIssue.issuer_id == issuer.id)) or 0) > 0


def _validate_identity(cnpj: str) -> str:
    digits = only_digits(cnpj)
    if not is_valid_cnpj(digits):
        raise ValidationFailedError("CNPJ do emitente inválido.")
    return digits


def create(db: Session, data: dict, user: User | None) -> IssuerCompany:
    data = dict(data)
    data["cnpj"] = _validate_identity(data["cnpj"])
    data.pop("email_auto_enabled", None)
    data.setdefault("environment", get_settings().nfse_env)
    issuer = IssuerCompany(**data, is_default=False, is_active=True, email_auto_enabled=False)
    db.add(issuer)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise DomainError("Já existe emitente com este CNPJ.") from None
    audit.record(
        db,
        action="issuer.create",
        result="success",
        user=user,
        entity_type="issuer",
        entity_id=issuer.id,
        issuer_id=issuer.id,
        metadata={"email_auto_enabled": False},
    )
    db.commit()
    return issuer


def update(db: Session, issuer: IssuerCompany, changes: dict, user: User | None) -> IssuerCompany:
    changes = dict(changes)
    if "cnpj" in changes:
        changes["cnpj"] = _validate_identity(changes["cnpj"])
    locked = [f for f in LOCKED_AFTER_FIRST_ISSUE if f in changes and changes[f] != getattr(issuer, f)]
    if locked and has_issued(db, issuer):
        raise DomainError(
            "CNPJ e município do emitente não podem ser alterados depois da primeira emissão "
            "(ou da reserva de um número de DPS)."
        )
    for k, v in changes.items():
        setattr(issuer, k, v)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise DomainError("Já existe emitente com este CNPJ.") from None
    audit.record(
        db,
        action="issuer.update",
        result="success",
        user=user,
        entity_type="issuer",
        entity_id=issuer.id,
        issuer_id=issuer.id,
    )
    db.commit()
    return issuer


def set_active(db: Session, issuer: IssuerCompany, active: bool, user: User | None) -> IssuerCompany:
    if not active:
        if issuer.is_default:
            raise DomainError("O emitente padrão não pode ser desativado.")
        others = db.scalar(
            select(func.count(IssuerCompany.id)).where(IssuerCompany.is_active.is_(True), IssuerCompany.id != issuer.id)
        )
        if not others:
            raise DomainError("Não é possível desativar o único emitente ativo.")
        pending = db.scalar(
            select(func.count(NfseIssue.id)).where(
                NfseIssue.issuer_id == issuer.id,
                NfseIssue.status.in_([IssueStatus.EMITINDO, IssueStatus.PENDENTE_CONCILIACAO]),
            )
        )
        if pending:
            raise DomainError("Há nota em EMITINDO/PENDENTE_CONCILIACAO neste emitente: concilie antes de desativar.")
    issuer.is_active = active
    audit.record(
        db,
        action="issuer.activate" if active else "issuer.deactivate",
        result="success",
        user=user,
        entity_type="issuer",
        entity_id=issuer.id,
        issuer_id=issuer.id,
    )
    db.commit()
    return issuer
