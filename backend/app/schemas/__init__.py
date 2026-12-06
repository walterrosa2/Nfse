"""Contratos Pydantic da API interna. Espelhados em frontend/src/types/api.ts."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.rules import is_valid_email, only_digits, parse_competence

Money = Decimal


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorItem(BaseModel):
    field: str | None = None
    message: str
    path: str | None = None


class ErrorResponse(BaseModel):
    code: str
    message: str
    details: object | None = None


class MessageResponse(BaseModel):
    message: str


# ------------------------------------------------------------------ auth
class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=1, max_length=200)


class UserOut(ORM):
    id: int
    email: str


class LoginResponse(BaseModel):
    user: UserOut
    access_token: str
    token_type: Literal["bearer"] = "bearer"


# ------------------------------------------------------------------ sistema
class SystemInfo(BaseModel):
    app_version: str
    nfse_env: str
    nfse_provider: str
    tp_amb: str
    xsd_version: str
    layout_version: str
    # Leiaute efetivo da DPS: nt004 (NT 004 v2.0, produção) ou nt009 (XSD da produção restrita de 20/10/2026).
    dps_layout: str = "nt004"
    # True com NFSE_DPS_LAYOUT=auto: o emissor acompanha a SEFIN (reenvio no outro leiaute em caso de E1235).
    dps_layout_auto: bool = False
    certificate_configured: bool
    certificate: dict | None = None
    certificate_error: str | None = None
    email_enabled: bool = False
    email_from: str | None = None
    email_redirect_to: str | None = None
    danfse_source: str = "oficial_com_fallback"
    issuer_id: int | None = None


# ------------------------------------------------------------------ emitente
class IssuerBase(BaseModel):
    legal_name: str = Field(min_length=1, max_length=300)
    cnpj: str
    municipal_registration: str | None = Field(default=None, max_length=15)
    city: str = Field(min_length=1, max_length=100)
    uf: str = Field(min_length=2, max_length=2)
    ibge_code: str = Field(pattern=r"^\d{7}$")
    zip_code: str | None = None
    address: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, max_length=20)
    simples_option: Literal["1", "2", "3"]
    tax_regime: Literal["1", "2", "3"] | None = None
    special_tax_regime: Literal["0", "1", "2", "3", "4", "5", "6", "9"] = "0"
    total_tax_sn_percent: Decimal | None = Field(default=None, ge=0, lt=100, decimal_places=2)
    # pAliq para clientes que retêm o ISS (E0595: no máximo 5%; o mínimo de 1,80% da E0621 é
    # verificado na validação da pré-emissão, com mensagem própria).
    issqn_sn_rate_percent: Decimal | None = Field(default=None, ge=0, le=5, decimal_places=2)
    dps_series: str = Field(pattern=r"^\d{1,5}$")
    email_subject_template: str | None = Field(default=None, max_length=300)
    email_body_template: str | None = Field(default=None, max_length=10000)
    # multi-emitente (v0.4.0): rótulo do seletor e identidade do e-mail de faturamento da empresa
    display_name: str | None = Field(default=None, max_length=60)
    email_from_name: str | None = Field(default=None, max_length=120)
    email_reply_to: str | None = Field(default=None, max_length=120)
    email_auto_enabled: bool | None = None

    @field_validator("email_reply_to")
    @classmethod
    def _reply_to(cls, v: str | None) -> str | None:
        if v and not is_valid_email(v):
            raise ValueError("E-mail de resposta inválido.")
        return v.strip().lower() if v else None

    @field_validator("cnpj", "zip_code", "phone")
    @classmethod
    def _digits(cls, v: str | None) -> str | None:
        return only_digits(v) or None if v is not None else None

    @field_validator("uf")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v and not is_valid_email(v):
            raise ValueError("E-mail inválido.")
        return v.strip().lower() if v else None


class IssuerUpdate(IssuerBase):
    pass


class IssuerCreate(IssuerBase):
    pass


class IssuerOut(IssuerBase, ORM):
    id: int
    environment: str
    is_default: bool = False
    is_active: bool = True
    email_auto_enabled: bool = False
    certificate_configured: bool = False
    has_issued: bool = False
    missing_fields: list[str] = []
    updated_at: datetime


# ------------------------------------------------------------------ clientes
class ClientBase(BaseModel):
    legal_name: str = Field(min_length=1, max_length=300)
    tax_id: str
    street: str | None = Field(default=None, max_length=255)
    number: str | None = Field(default=None, max_length=60)
    complement: str | None = Field(default=None, max_length=156)
    district: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=100)
    uf: str | None = Field(default=None, max_length=2)
    ibge_code: str | None = Field(default=None, max_length=7)
    zip_code: str | None = None
    primary_email: str | None = Field(default=None, max_length=80)
    extra_emails: list[str] = []
    contact_name: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    email_auto_send: bool = True
    email_to: list[str] = []
    email_cc: list[str] = []
    email_subject_template: str | None = Field(default=None, max_length=300)
    email_body_template: str | None = Field(default=None, max_length=10000)
    issqn_withheld: bool = False

    @field_validator("email_to", "email_cc")
    @classmethod
    def _emails(cls, v: list[str]) -> list[str]:
        out = [e.strip().lower() for e in v if e and e.strip()]
        bad = [e for e in out if not is_valid_email(e)]
        if bad:
            raise ValueError(f"E-mail inválido: {', '.join(bad)}")
        return list(dict.fromkeys(out))

    @field_validator("email_subject_template", "email_body_template")
    @classmethod
    def _tpl(cls, v: str | None) -> str | None:
        return v if v and v.strip() else None

    @field_validator("tax_id", "zip_code")
    @classmethod
    def _digits(cls, v: str | None) -> str | None:
        return (only_digits(v) or None) if v is not None else None

    @field_validator("uf")
    @classmethod
    def _uf(cls, v: str | None) -> str | None:
        return v.upper().strip() or None if v else None

    @field_validator(
        "street", "number", "complement", "district", "city", "ibge_code", "primary_email", "contact_name", "notes"
    )
    @classmethod
    def _blank(cls, v: str | None) -> str | None:
        return v.strip() or None if isinstance(v, str) else v


class ClientCreate(ClientBase):
    pass


class ClientUpdate(ClientBase):
    is_active: bool = True


class ClientOut(ORM):
    id: int
    legal_name: str
    tax_id: str
    tax_id_type: str
    address_raw: str | None
    street: str | None
    number: str | None
    complement: str | None
    district: str | None
    city: str | None
    uf: str | None
    ibge_code: str | None
    zip_code: str | None
    primary_email: str | None
    extra_emails: list[str]
    contact_name: str | None
    notes: str | None
    email_auto_send: bool
    email_to: list[str]
    email_cc: list[str]
    email_subject_template: str | None
    email_body_template: str | None
    issqn_withheld: bool
    registration_status: str
    missing_fields: list[str]
    is_active: bool
    updated_at: datetime


class ImportReportOut(BaseModel):
    created: int
    updated: int
    merged_emails: int
    incomplete: list[str]
    errors: list[str]


class MunicipalityOut(BaseModel):
    codigo_ibge: str
    municipio: str
    uf: str


# ------------------------------------------------------------------ modelos de serviço
class ServiceModelBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    national_tax_code: str
    nbs_code: str | None = None
    municipal_tax_code: str | None = Field(default=None, pattern=r"^\d{3}$")
    default_description: str = Field(min_length=1, max_length=2000)
    issqn_tax_type: Literal["1", "2", "3", "4"] = "1"
    issqn_withholding_type: Literal["1", "2", "3"] = "1"
    incidence_city_ibge: str | None = Field(default=None, pattern=r"^\d{7}$")
    is_active: bool = True

    @field_validator("national_tax_code")
    @classmethod
    def _ctrib(cls, v: str) -> str:
        d = only_digits(v)
        if len(d) != 6:
            raise ValueError("Código de tributação nacional deve ter 6 dígitos (ex.: 08.02.01).")
        return d

    @field_validator("nbs_code")
    @classmethod
    def _nbs(cls, v: str | None) -> str | None:
        if not v:
            return None
        d = only_digits(v)
        if len(d) != 9:
            raise ValueError("NBS deve ter 9 dígitos (ex.: 1.2205.19.00).")
        return d


class ServiceModelCreate(ServiceModelBase):
    pass


class ServiceModelUpdate(ServiceModelBase):
    pass


class ServiceModelOut(ServiceModelBase, ORM):
    id: int
    updated_at: datetime


# ------------------------------------------------------------------ recorrências
class RecurrenceBase(BaseModel):
    client_id: int
    service_model_id: int
    default_amount: Money = Field(gt=0, max_digits=15, decimal_places=2)
    description_override: str | None = Field(default=None, max_length=2000)
    suggested_issue_day: int | None = Field(default=None, ge=1, le=31)
    start_date: date
    end_date: date | None = None
    is_active: bool = True

    @field_validator("description_override")
    @classmethod
    def _blank(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None


class RecurrenceCreate(RecurrenceBase):
    pass


class RecurrenceUpdate(RecurrenceBase):
    pass


class RecurrenceOut(ORM):
    id: int
    client_id: int
    client_name: str
    service_model_id: int
    service_model_name: str
    frequency: str
    default_amount: Money
    description_override: str | None
    effective_description: str
    suggested_issue_day: int | None
    start_date: date
    end_date: date | None
    is_active: bool


# ------------------------------------------------------------------ pré-emissões
def _competence(v: str) -> str:
    parse_competence(v)
    return v


class GenerateRequest(BaseModel):
    competence: str

    @field_validator("competence")
    @classmethod
    def _c(cls, v: str) -> str:
        return _competence(v)


class PreIssueCreate(BaseModel):
    client_id: int
    service_model_id: int
    competence: str
    amount: Money = Field(gt=0, max_digits=15, decimal_places=2)
    description: str | None = Field(default=None, max_length=2000)
    competence_date: date | None = None

    @field_validator("competence")
    @classmethod
    def _c(cls, v: str) -> str:
        return _competence(v)


class PreIssueUpdate(BaseModel):
    amount: Money | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)
    description: str | None = Field(default=None, min_length=1, max_length=2000)
    competence_date: date | None = None


class IssueSummary(ORM):
    id: int
    status: str
    dps_series: str
    dps_number: int
    dps_id: str
    nfse_number: str | None
    access_key: str | None
    issued_at: datetime | None
    rejection_code: str | None
    rejection_message: str | None
    last_error: str | None
    attempts: int


class PreIssueOut(ORM):
    id: int
    issuer_id: int
    recurrence_id: int | None
    client_id: int
    client_name: str
    client_tax_id: str
    client_status: str
    service_model_id: int
    service_model_name: str
    competence_month: str
    competence_date: date
    amount: Money
    description: str
    source: str
    status: str
    validation_errors: list[ErrorItem]
    issue: IssueSummary | None
    # Retenção do ISS pelo tomador: projeção com o cadastro ATUAL (cliente + alíquota do emitente).
    # Depois da emissão, os valores oficiais são os do XML da NFS-e.
    issqn_withheld: bool = False
    issqn_rate: Money | None = None
    issqn_amount: Money | None = None
    net_amount: Money
    created_at: datetime
    updated_at: datetime


class GenerateResponse(BaseModel):
    competence: str
    created: int
    skipped_existing: int
    skipped_inactive: int
    total_suggested: Money
    items: list[PreIssueOut]


class ValidateResponse(BaseModel):
    pre_issue: PreIssueOut
    valid: bool
    errors: list[ErrorItem]


# ------------------------------------------------------------------ emissão
class IssueRequest(BaseModel):
    pre_issue_ids: list[int] = Field(min_length=1, max_length=100)
    # Opcional: se informado, precisa ser o emitente selecionado (o backend confere também cada pré-emissão).
    issuer_id: int | None = None


class IssueItemResult(BaseModel):
    pre_issue_id: int
    ok: bool
    status: str
    message: str
    access_key: str | None = None
    nfse_number: str | None = None
    errors: list[dict] = []


class IssueBatchResponse(BaseModel):
    results: list[IssueItemResult]
    succeeded: int
    failed: int


class IssueListItem(BaseModel):
    id: int
    issuer_id: int
    issuer_name: str
    pre_issue_id: int
    competence_month: str
    client_id: int
    client_name: str
    client_tax_id: str
    amount: Money
    status: str
    dps_series: str
    dps_number: int
    nfse_number: str | None
    access_key: str | None
    issued_at: datetime | None
    environment: str
    rejection_code: str | None
    attempts: int
    updated_at: datetime
    email_status: str | None = None  # ENVIADO | FALHA | None (não enviado)


class IssueDetail(IssueListItem):
    description: str
    competence_date: date
    dps_id: str
    rejection_message: str | None
    rejection_details: list[dict]
    last_error: str | None
    xsd_version: str | None
    has_dps_xml: bool
    has_nfse_xml: bool
    pre_issue_status: str
    created_at: datetime


class EmailPreview(BaseModel):
    to: list[str]
    cc: list[str]
    subject: str
    body: str
    redirected_to: str | None
    enabled: bool


class EmailDispatchOut(ORM):
    id: int
    trigger: str
    status: str
    to_json: list[str]
    cc_json: list[str]
    redirected: bool
    subject: str
    pdf_source: str | None
    error: str | None
    created_at: datetime


class AuditEventOut(ORM):
    id: int
    actor: str
    correlation_id: str
    event_type: str
    entity_type: str | None
    entity_id: str | None
    result: str
    metadata_json: dict
    created_at: datetime
