from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_issuer, get_current_user
from app.api.serializers import pre_issue_out
from app.core.db import get_db
from app.domain.rules import parse_competence
from app.models import IssuerCompany, PreIssue, User
from app.schemas import (
    ErrorItem,
    GenerateRequest,
    GenerateResponse,
    PreIssueCreate,
    PreIssueOut,
    PreIssueUpdate,
    ValidateResponse,
)
from app.services import preissue_service

router = APIRouter(prefix="/api/pre-issues", tags=["pre-issues"], dependencies=[Depends(get_current_user)])


@router.post("/generate", response_model=GenerateResponse)
def generate(
    body: GenerateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> GenerateResponse:
    res = preissue_service.generate(db, issuer, body.competence, user)
    items = (
        db.scalars(
            select(PreIssue)
            .where(PreIssue.issuer_id == issuer.id, PreIssue.competence_month == body.competence)
            .order_by(PreIssue.id)
        )
        .unique()
        .all()
    )
    return GenerateResponse(
        competence=body.competence,
        created=len(res.created),
        skipped_existing=res.skipped_existing,
        skipped_inactive=res.skipped_inactive,
        total_suggested=sum((p.amount for p in res.created), Decimal("0")),
        items=[pre_issue_out(p, issuer) for p in items],
    )


@router.get("", response_model=list[PreIssueOut])
def list_pre_issues(
    competence: str = Query(...),
    status: str | None = None,
    db: Session = Depends(get_db),
    issuer: IssuerCompany = Depends(current_issuer),
) -> list[PreIssueOut]:
    parse_competence(competence)
    stmt = select(PreIssue).where(PreIssue.issuer_id == issuer.id, PreIssue.competence_month == competence)
    if status:
        stmt = stmt.where(PreIssue.status == status)
    items = db.scalars(stmt.order_by(PreIssue.id)).unique().all()
    return sorted((pre_issue_out(p, issuer) for p in items), key=lambda p: p.client_name)


@router.post("", response_model=PreIssueOut, status_code=201)
def create_manual(
    body: PreIssueCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> PreIssueOut:
    pi = preissue_service.create_manual(
        db,
        issuer,
        client_id=body.client_id,
        service_model_id=body.service_model_id,
        competence=body.competence,
        amount=body.amount,
        description=body.description,
        competence_date=body.competence_date,
        user=user,
    )
    return pre_issue_out(pi, issuer)


@router.get("/{pre_issue_id}", response_model=PreIssueOut)
def get_pre_issue(
    pre_issue_id: int, db: Session = Depends(get_db), issuer: IssuerCompany = Depends(current_issuer)
) -> PreIssueOut:
    return pre_issue_out(preissue_service.get(db, issuer, pre_issue_id), issuer)


@router.put("/{pre_issue_id}", response_model=PreIssueOut)
def update_pre_issue(
    pre_issue_id: int,
    body: PreIssueUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> PreIssueOut:
    pi = preissue_service.get(db, issuer, pre_issue_id)
    pi = preissue_service.update(
        db, pi, amount=body.amount, description=body.description, competence_date=body.competence_date, user=user
    )
    return pre_issue_out(pi, issuer)


@router.post("/{pre_issue_id}/validate", response_model=ValidateResponse)
def validate_pre_issue(
    pre_issue_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> ValidateResponse:
    pi = preissue_service.get(db, issuer, pre_issue_id)
    pi, errors = preissue_service.validate(db, pi, user)
    return ValidateResponse(
        pre_issue=pre_issue_out(pi, issuer), valid=not errors, errors=[ErrorItem(**e) for e in errors]
    )


@router.delete("/{pre_issue_id}", status_code=204)
def delete_pre_issue(
    pre_issue_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    issuer: IssuerCompany = Depends(current_issuer),
) -> Response:
    preissue_service.delete(db, preissue_service.get(db, issuer, pre_issue_id), user)
    return Response(status_code=204)
