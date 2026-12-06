"""Geração mensal, edição, validação e exclusão de pré-emissões (RF09–RF13, RN01, RN07, RN08)."""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import get_settings
from app.core.exceptions import DomainError, NotFoundError
from app.domain.enums import IssueStatus, PreIssueSource
from app.domain.enums import PreIssueStatus as S
from app.domain.idempotency import manual_idempotency_key, recurrence_idempotency_key
from app.domain.rules import (
    DELETABLE_STATUSES,
    EDITABLE_STATUSES,
    ensure_transition,
    parse_competence,
    recurrence_applies,
)
from app.models import Client, IssuerCompany, PreIssue, Recurrence, ServiceModel, User
from app.services import dps_factory, issuer_service


def default_competence_date(competence: str, today: date | None = None) -> date:
    """Mês corrente -> hoje; mês passado -> último dia do mês; mês futuro -> 1º dia."""
    today = today or dps_factory.now_brt().date()
    y, m = parse_competence(competence)
    first = date(y, m, 1)
    last = date(y, m, calendar.monthrange(y, m)[1])
    if first <= today <= last:
        return today
    return last if last < today else first


@dataclass
class GenerationResult:
    competence: str
    created: list[PreIssue] = field(default_factory=list)
    skipped_existing: int = 0
    skipped_inactive: int = 0


def generate(db: Session, issuer: IssuerCompany, competence: str, user: User | None = None) -> GenerationResult:
    parse_competence(competence)
    result = GenerationResult(competence=competence)
    recs = (
        db.scalars(
            select(Recurrence)
            .where(Recurrence.issuer_id == issuer.id, Recurrence.is_active.is_(True))
            .order_by(Recurrence.id)
        )
        .unique()
        .all()
    )
    existing = set(
        db.scalars(
            select(PreIssue.recurrence_id).where(
                PreIssue.issuer_id == issuer.id,
                PreIssue.competence_month == competence,
                PreIssue.recurrence_id.is_not(None),
            )
        ).all()
    )
    comp_date = default_competence_date(competence)
    for rec in recs:
        if not recurrence_applies(rec.start_date, rec.end_date, competence):
            continue
        if not rec.client.is_active or not rec.service_model.is_active:
            result.skipped_inactive += 1
            continue
        if rec.id in existing:
            result.skipped_existing += 1
            continue
        pi = PreIssue(
            issuer_id=issuer.id,
            recurrence_id=rec.id,
            client_id=rec.client_id,
            service_model_id=rec.service_model_id,
            competence_month=competence,
            competence_date=comp_date,
            amount=rec.default_amount,  # RN07: sugestão
            description=rec.description_override or rec.service_model.default_description,  # RN08
            source=PreIssueSource.RECORRENCIA,
            status=S.AGUARDANDO_REVISAO,  # RF10: exige revisão
            idempotency_key=recurrence_idempotency_key(issuer.cnpj, rec.client_id, rec.id, competence),
            validation_errors_json=[],
        )
        try:
            with db.begin_nested():  # RN01 garantido também pela UNIQUE do banco
                db.add(pi)
                db.flush()
        except IntegrityError:
            result.skipped_existing += 1
            continue
        result.created.append(pi)
    audit.record(
        db,
        action="pre_issue.generate",
        result="success",
        user=user,
        entity_type="competence",
        entity_id=competence,
        issuer_id=issuer.id,
        metadata={"created": len(result.created), "skipped_existing": result.skipped_existing},
    )
    db.commit()
    return result


def get(db: Session, issuer: IssuerCompany, pre_issue_id: int) -> PreIssue:
    """Pré-emissão do emitente informado; a de outro emitente responde como inexistente."""
    return issuer_service.get_scoped(db, PreIssue, pre_issue_id, issuer, "Pré-emissão não encontrada.")


def create_manual(
    db: Session,
    issuer: IssuerCompany,
    *,
    client_id: int,
    service_model_id: int,
    competence: str,
    amount: Decimal,
    description: str | None,
    competence_date: date | None,
    user: User | None,
) -> PreIssue:
    parse_competence(competence)
    client = db.get(Client, client_id)
    sm = db.get(ServiceModel, service_model_id)
    if client is None or sm is None or client.issuer_id != issuer.id or sm.issuer_id != issuer.id:
        raise NotFoundError("Cliente ou modelo de serviço não encontrado.")
    pi = PreIssue(
        issuer_id=issuer.id,
        client_id=client.id,
        service_model_id=sm.id,
        competence_month=competence,
        competence_date=competence_date or default_competence_date(competence),
        amount=amount,
        description=description or sm.default_description,
        source=PreIssueSource.MANUAL,
        status=S.AGUARDANDO_REVISAO,
        idempotency_key=manual_idempotency_key(issuer.cnpj, client.id, competence),
        validation_errors_json=[],
    )
    db.add(pi)
    db.flush()
    audit.record(
        db,
        action="pre_issue.create_manual",
        result="success",
        user=user,
        entity_type="pre_issue",
        entity_id=pi.id,
        issuer_id=issuer.id,
        metadata={"competence": competence, "amount": str(amount)},
    )
    db.commit()
    return pi


def update(
    db: Session,
    pi: PreIssue,
    *,
    amount: Decimal | None,
    description: str | None,
    competence_date: date | None,
    user: User | None,
) -> PreIssue:
    if pi.status not in EDITABLE_STATUSES:
        raise DomainError(f"Pré-emissão em estado {pi.status.value} não pode ser editada.")
    changes: dict = {}
    if amount is not None and amount != pi.amount:
        changes["amount"] = [str(pi.amount), str(amount)]
        pi.amount = amount
    if description is not None and description != pi.description:
        changes["description"] = True
        pi.description = description
    if competence_date is not None and competence_date != pi.competence_date:
        if competence_date.strftime("%Y-%m") != pi.competence_month:
            raise DomainError("A data de competência deve pertencer ao mês de competência.")
        changes["competence_date"] = [pi.competence_date.isoformat(), competence_date.isoformat()]
        pi.competence_date = competence_date
    if changes and pi.status in (S.VALIDADO, S.REJEITADO):
        pi.status = ensure_transition(pi.status, S.AGUARDANDO_REVISAO)  # alteração exige nova validação
    if changes:
        pi.validation_errors_json = []
    audit.record(
        db,
        action="pre_issue.update",
        result="success",
        user=user,
        entity_type="pre_issue",
        entity_id=pi.id,
        issuer_id=pi.issuer_id,
        metadata=changes,
    )
    db.commit()
    return pi


def validate(db: Session, pi: PreIssue, user: User | None) -> tuple[PreIssue, list[dict]]:
    if pi.status == S.REJEITADO:
        pi.status = ensure_transition(pi.status, S.AGUARDANDO_REVISAO)
    if pi.status == S.RASCUNHO:
        pi.status = ensure_transition(pi.status, S.AGUARDANDO_REVISAO)
    if pi.status == S.VALIDADO:
        pass  # revalidação idempotente
    elif pi.status != S.AGUARDANDO_REVISAO:
        raise DomainError(f"Pré-emissão em estado {pi.status.value} não pode ser validada.")
    issuer = db.get(IssuerCompany, pi.issuer_id)
    errors = dps_factory.business_errors(pi, issuer)
    if not errors and issuer is not None:
        errors = dps_factory.preview_xsd_errors(pi, issuer, get_settings())
    pi.validation_errors_json = errors
    if errors:
        if pi.status == S.VALIDADO:
            pi.status = ensure_transition(pi.status, S.AGUARDANDO_REVISAO)
    elif pi.status == S.AGUARDANDO_REVISAO:
        pi.status = ensure_transition(pi.status, S.VALIDADO)
    audit.record(
        db,
        action="pre_issue.validate",
        result="success" if not errors else "failure",
        user=user,
        entity_type="pre_issue",
        entity_id=pi.id,
        issuer_id=pi.issuer_id,
        metadata={"errors": len(errors)},
    )
    db.commit()
    return pi, errors


def delete(db: Session, pi: PreIssue, user: User | None) -> None:
    if pi.status not in DELETABLE_STATUSES:
        raise DomainError(f"Pré-emissão em estado {pi.status.value} não pode ser excluída.")
    if pi.issue is not None and pi.issue.status in (
        IssueStatus.EMITIDO,
        IssueStatus.PENDENTE_CONCILIACAO,
        IssueStatus.EMITINDO,
    ):
        raise DomainError("Há emissão vinculada pendente ou concluída; exclusão bloqueada.")
    if pi.issue is not None and pi.issue.attempts > 0:
        raise DomainError("Pré-emissão com tentativas de envio registradas não pode ser excluída (auditoria).")
    if pi.issue is not None:
        db.delete(pi.issue)
    audit.record(
        db,
        action="pre_issue.delete",
        result="success",
        user=user,
        entity_type="pre_issue",
        entity_id=pi.id,
        issuer_id=pi.issuer_id,
        metadata={"competence": pi.competence_month},
    )
    db.delete(pi)
    db.commit()
