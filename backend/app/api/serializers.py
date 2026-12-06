"""Conversão ORM -> schemas de saída."""

from __future__ import annotations

from app.models import Client, IssuerCompany, NfseIssue, PreIssue, Recurrence
from app.schemas import (
    ClientOut,
    ErrorItem,
    IssueDetail,
    IssueListItem,
    IssuerOut,
    IssueSummary,
    PreIssueOut,
    RecurrenceOut,
)
from app.services import certificate_service, client_service, dps_factory


def client_out(c: Client) -> ClientOut:
    return ClientOut(
        id=c.id,
        legal_name=c.legal_name,
        tax_id=c.tax_id,
        tax_id_type=c.tax_id_type.value,
        address_raw=c.address_raw,
        street=c.street,
        number=c.number,
        complement=c.complement,
        district=c.district,
        city=c.city,
        uf=c.uf,
        ibge_code=c.ibge_code,
        zip_code=c.zip_code,
        primary_email=c.primary_email,
        extra_emails=list(c.extra_emails_json or []),
        contact_name=c.contact_name,
        notes=c.notes,
        email_auto_send=c.email_auto_send,
        email_to=list(c.email_to_json or []),
        email_cc=list(c.email_cc_json or []),
        email_subject_template=c.email_subject_template,
        email_body_template=c.email_body_template,
        issqn_withheld=c.issqn_withheld,
        registration_status=c.registration_status.value,
        missing_fields=list(c.missing_fields_json or []),
        is_active=c.is_active,
        updated_at=c.updated_at,
    )


def issuer_out(i: IssuerCompany, *, has_issued: bool = False) -> IssuerOut:
    return IssuerOut(
        id=i.id,
        is_default=i.is_default,
        is_active=i.is_active,
        display_name=i.display_name,
        email_from_name=i.email_from_name,
        email_reply_to=i.email_reply_to,
        email_auto_enabled=i.email_auto_enabled,
        certificate_configured=certificate_service.certificate_configured(i),
        has_issued=has_issued,
        legal_name=i.legal_name,
        cnpj=i.cnpj,
        municipal_registration=i.municipal_registration,
        city=i.city,
        uf=i.uf,
        ibge_code=i.ibge_code,
        zip_code=i.zip_code,
        address=i.address,
        email=i.email,
        phone=i.phone,
        simples_option=i.simples_option,
        tax_regime=i.tax_regime,
        special_tax_regime=i.special_tax_regime,
        total_tax_sn_percent=i.total_tax_sn_percent,
        issqn_sn_rate_percent=i.issqn_sn_rate_percent,
        dps_series=i.dps_series,
        environment=i.environment,
        email_subject_template=i.email_subject_template,
        email_body_template=i.email_body_template,
        missing_fields=client_service.issuer_missing_fields(i),
        updated_at=i.updated_at,
    )


def recurrence_out(r: Recurrence) -> RecurrenceOut:
    return RecurrenceOut(
        id=r.id,
        client_id=r.client_id,
        client_name=r.client.legal_name,
        service_model_id=r.service_model_id,
        service_model_name=r.service_model.name,
        frequency=r.frequency.value,
        default_amount=r.default_amount,
        description_override=r.description_override,
        effective_description=r.description_override or r.service_model.default_description,
        suggested_issue_day=r.suggested_issue_day,
        start_date=r.start_date,
        end_date=r.end_date,
        is_active=r.is_active,
    )


def issue_summary(i: NfseIssue | None) -> IssueSummary | None:
    if i is None or i.attempts == 0:
        return None
    return IssueSummary.model_validate(i)


def pre_issue_out(p: PreIssue, issuer: IssuerCompany | None = None) -> PreIssueOut:
    w = dps_factory.project_withholding(p, issuer)
    return PreIssueOut(
        id=p.id,
        issuer_id=p.issuer_id,
        recurrence_id=p.recurrence_id,
        client_id=p.client_id,
        client_name=p.client.legal_name,
        client_tax_id=p.client.tax_id,
        client_status=p.client.registration_status.value,
        service_model_id=p.service_model_id,
        service_model_name=p.service_model.name,
        competence_month=p.competence_month,
        competence_date=p.competence_date,
        amount=p.amount,
        description=p.description,
        source=p.source.value,
        status=p.status.value,
        validation_errors=[ErrorItem(**e) for e in (p.validation_errors_json or [])],
        issue=issue_summary(p.issue),
        issqn_withheld=w.withheld,
        issqn_rate=w.rate,
        issqn_amount=w.amount,
        net_amount=w.net,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def issue_list_item(i: NfseIssue) -> IssueListItem:
    p = i.pre_issue
    return IssueListItem(
        id=i.id,
        issuer_id=i.issuer_id,
        issuer_name=i.issuer.display_name or i.issuer.legal_name,
        pre_issue_id=p.id,
        competence_month=p.competence_month,
        client_id=p.client_id,
        client_name=p.client.legal_name,
        client_tax_id=p.client.tax_id,
        amount=p.amount,
        status=i.status.value,
        dps_series=i.dps_series,
        dps_number=i.dps_number,
        nfse_number=i.nfse_number,
        access_key=i.access_key,
        issued_at=i.issued_at,
        environment=i.environment,
        rejection_code=i.rejection_code,
        email_status=i.emails[0].status if i.emails else None,
        attempts=i.attempts,
        updated_at=i.updated_at,
    )


def issue_detail(i: NfseIssue) -> IssueDetail:
    p = i.pre_issue
    base = issue_list_item(i).model_dump()
    return IssueDetail(
        **base,
        description=p.description,
        competence_date=p.competence_date,
        dps_id=i.dps_id,
        rejection_message=i.rejection_message,
        rejection_details=list(i.rejection_details_json or []),
        last_error=i.last_error,
        xsd_version=i.xsd_version,
        has_dps_xml=bool(i.dps_xml_storage_ref),
        has_nfse_xml=bool(i.nfse_xml_storage_ref),
        pre_issue_status=p.status.value,
        created_at=i.created_at,
    )
