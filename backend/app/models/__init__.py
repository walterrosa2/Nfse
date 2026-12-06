"""Modelos ORM (ARCHITECTURE §5)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.domain.enums import (
    Frequency,
    IssueStatus,
    PreIssueSource,
    PreIssueStatus,
    RegistrationStatus,
    TaxIdType,
)


def utcnow() -> datetime:
    return datetime.now(UTC)


def _enum(e, name: str) -> SAEnum:
    # native_enum=False -> VARCHAR + CHECK constraint (portável SQLite/PostgreSQL)
    return SAEnum(
        e,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda x: [m.value for m in x],
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class IssuerCompany(TimestampMixin, Base):
    __tablename__ = "issuer_company"
    id: Mapped[int] = mapped_column(primary_key=True)
    legal_name: Mapped[str] = mapped_column(String(300), nullable=False)
    cnpj: Mapped[str] = mapped_column(String(14), nullable=False, unique=True)
    municipal_registration: Mapped[str | None] = mapped_column(String(15))
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    uf: Mapped[str] = mapped_column(String(2), nullable=False)
    ibge_code: Mapped[str] = mapped_column(String(7), nullable=False)
    zip_code: Mapped[str | None] = mapped_column(String(8))
    address: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(20))
    # TSOpSimpNac: 1 Não optante; 2 MEI; 3 ME/EPP
    simples_option: Mapped[str] = mapped_column(String(1), nullable=False, default="3")
    # TSRegimeApuracaoSimpNac: 1 tudo pelo SN; 2 federais SN + ISS fora; 3 tudo fora
    tax_regime: Mapped[str | None] = mapped_column(String(1), default="1")
    # TSRegEspTrib
    special_tax_regime: Mapped[str] = mapped_column(String(1), nullable=False, default="0")
    # pTotTribSN: percentual aproximado dos tributos do Simples (obrigatório p/ ME/EPP)
    total_tax_sn_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    # pAliq usado quando o tomador retém o ISS: alíquota do ISS na faixa do Simples Nacional
    # (LC 123, art. 21, §4º). Obrigatória nesse cenário (E0621: mín. 1,80%; E0595: máx. 5,00%).
    issqn_sn_rate_percent: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    dps_series: Mapped[str] = mapped_column(String(5), nullable=False, default="1")
    environment: Mapped[str] = mapped_column(String(20), nullable=False, default="homologacao")
    certificate_path_ref: Mapped[str | None] = mapped_column(String(255))
    # Modelo padrão do e-mail de faturamento (placeholders: ver services/email_service.py)
    email_subject_template: Mapped[str | None] = mapped_column(String(300))
    email_body_template: Mapped[str | None] = mapped_column(Text)
    # Multi-emitente (v0.4.0). O emitente padrão é o usado quando a requisição não indica outro (ENTHUS).
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default="1")
    display_name: Mapped[str | None] = mapped_column(String(60))  # rótulo curto do seletor
    # Remetente/resposta do e-mail de faturamento (a conta SMTP continua única). Nulo = usa o global.
    email_from_name: Mapped[str | None] = mapped_column(String(120))
    email_reply_to: Mapped[str | None] = mapped_column(String(120))
    # Envio automático pós-emissão: emitente novo nasce desligado (a migração liga para o existente).
    email_auto_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")

    __table_args__ = (
        CheckConstraint("simples_option IN ('1','2','3')", name="ck_issuer_simples"),
        CheckConstraint("special_tax_regime IN ('0','1','2','3','4','5','6','9')", name="ck_issuer_regesp"),
        # no máximo um emitente padrão
        Index(
            "uq_issuer_single_default",
            "is_default",
            unique=True,
            sqlite_where=text("is_default = 1"),
            postgresql_where=text("is_default"),
        ),
    )


def _issuer_fk(*, nullable: bool = False) -> Mapped[int]:
    return mapped_column(ForeignKey("issuer_company.id"), nullable=nullable, index=True)


class Client(TimestampMixin, Base):
    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer_id: Mapped[int] = _issuer_fk()
    legal_name: Mapped[str] = mapped_column(String(300), nullable=False)
    tax_id: Mapped[str] = mapped_column(String(14), nullable=False)
    tax_id_type: Mapped[TaxIdType] = mapped_column(_enum(TaxIdType, "tax_id_type"), nullable=False)
    address_raw: Mapped[str | None] = mapped_column(String(300))
    street: Mapped[str | None] = mapped_column(String(255))
    number: Mapped[str | None] = mapped_column(String(60))
    complement: Mapped[str | None] = mapped_column(String(156))
    district: Mapped[str | None] = mapped_column(String(60))
    city: Mapped[str | None] = mapped_column(String(100))
    uf: Mapped[str | None] = mapped_column(String(2))
    ibge_code: Mapped[str | None] = mapped_column(String(7))
    zip_code: Mapped[str | None] = mapped_column(String(8))
    primary_email: Mapped[str | None] = mapped_column(String(80))
    extra_emails_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(120))
    registration_status: Mapped[RegistrationStatus] = mapped_column(
        _enum(RegistrationStatus, "registration_status"), nullable=False, default=RegistrationStatus.INCOMPLETO
    )
    missing_fields_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    # E-mail de faturamento por cliente
    email_auto_send: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default="1")
    email_to_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False, server_default="[]")
    email_cc_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False, server_default="[]")
    email_subject_template: Mapped[str | None] = mapped_column(String(300))
    email_body_template: Mapped[str | None] = mapped_column(Text)
    # O tomador retém o ISS (substituto tributário): a DPS sai com tpRetISSQN=2 e pAliq do emitente.
    issqn_withheld: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (UniqueConstraint("issuer_id", "tax_id", name="uq_clients_issuer_tax_id"),)


class ServiceModel(TimestampMixin, Base):
    __tablename__ = "service_models"
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer_id: Mapped[int] = _issuer_fk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    national_tax_code: Mapped[str] = mapped_column(String(6), nullable=False)  # cTribNac (6 díg.)
    nbs_code: Mapped[str | None] = mapped_column(String(9))  # cNBS (9 díg.)
    municipal_tax_code: Mapped[str | None] = mapped_column(String(3))  # cTribMun
    default_description: Mapped[str] = mapped_column(String(2000), nullable=False)
    issqn_tax_type: Mapped[str] = mapped_column(String(1), nullable=False, default="1")  # tribISSQN
    issqn_withholding_type: Mapped[str] = mapped_column(String(1), nullable=False, default="1")  # tpRetISSQN
    incidence_city_ibge: Mapped[str | None] = mapped_column(String(7))  # cLocPrestacao
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("issuer_id", "name", name="uq_service_models_issuer_name"),
        CheckConstraint("issqn_tax_type IN ('1','2','3','4')", name="ck_sm_trib"),
        CheckConstraint("issqn_withholding_type IN ('1','2','3')", name="ck_sm_ret"),
    )


class Recurrence(TimestampMixin, Base):
    __tablename__ = "recurrences"
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer_id: Mapped[int] = _issuer_fk()
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), nullable=False)
    service_model_id: Mapped[int] = mapped_column(ForeignKey("service_models.id"), nullable=False)
    frequency: Mapped[Frequency] = mapped_column(
        _enum(Frequency, "frequency"), default=Frequency.MENSAL, nullable=False
    )
    default_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    description_override: Mapped[str | None] = mapped_column(String(2000))
    suggested_issue_day: Mapped[int | None] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    client: Mapped[Client] = relationship(lazy="joined")
    service_model: Mapped[ServiceModel] = relationship(lazy="joined")

    __table_args__ = (CheckConstraint("default_amount > 0", name="ck_rec_amount"),)


class PreIssue(TimestampMixin, Base):
    __tablename__ = "pre_issues"
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer_id: Mapped[int] = _issuer_fk()
    recurrence_id: Mapped[int | None] = mapped_column(ForeignKey("recurrences.id"))
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), nullable=False)
    service_model_id: Mapped[int] = mapped_column(ForeignKey("service_models.id"), nullable=False)
    competence_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)  # AAAA-MM
    competence_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), nullable=False)
    source: Mapped[PreIssueSource] = mapped_column(_enum(PreIssueSource, "pre_issue_source"), nullable=False)
    status: Mapped[PreIssueStatus] = mapped_column(_enum(PreIssueStatus, "pre_issue_status"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    validation_errors_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    client: Mapped[Client] = relationship(lazy="joined")
    service_model: Mapped[ServiceModel] = relationship(lazy="joined")
    issue: Mapped[NfseIssue | None] = relationship(back_populates="pre_issue", uselist=False, lazy="joined")
    issuer: Mapped[IssuerCompany] = relationship(lazy="select")

    __table_args__ = (
        # RN01: no máximo uma pré-emissão automática por recorrência/competência.
        # (NULLs não colidem em UNIQUE, logo manuais não são afetadas.)
        UniqueConstraint("recurrence_id", "competence_month", name="uq_pre_issue_recurrence_competence"),
        CheckConstraint("amount > 0", name="ck_pre_issue_amount"),
    )


class DpsSequence(Base):
    """Controle próprio da numeração da DPS por emitente e série (RN05)."""

    __tablename__ = "dps_sequences"
    issuer_id: Mapped[int] = mapped_column(ForeignKey("issuer_company.id"), primary_key=True)
    series: Mapped[str] = mapped_column(String(5), primary_key=True)
    next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class NfseIssue(TimestampMixin, Base):
    __tablename__ = "nfse_issues"
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer_id: Mapped[int] = _issuer_fk()
    pre_issue_id: Mapped[int] = mapped_column(ForeignKey("pre_issues.id"), nullable=False, unique=True)
    dps_series: Mapped[str] = mapped_column(String(5), nullable=False)
    dps_number: Mapped[int] = mapped_column(Integer, nullable=False)
    dps_id: Mapped[str] = mapped_column(String(45), nullable=False, unique=True)
    environment: Mapped[str] = mapped_column(String(20), nullable=False)
    nfse_number: Mapped[str | None] = mapped_column(String(20))
    access_key: Mapped[str | None] = mapped_column(String(50), unique=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[IssueStatus] = mapped_column(_enum(IssueStatus, "issue_status"), nullable=False)
    rejection_code: Mapped[str | None] = mapped_column(String(20))
    rejection_message: Mapped[str | None] = mapped_column(Text)
    rejection_details_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dps_xml_storage_ref: Mapped[str | None] = mapped_column(String(255))
    nfse_xml_storage_ref: Mapped[str | None] = mapped_column(String(255))
    external_request_id: Mapped[str | None] = mapped_column(String(64))
    xsd_version: Mapped[str | None] = mapped_column(String(10))

    pre_issue: Mapped[PreIssue] = relationship(back_populates="issue")
    issuer: Mapped[IssuerCompany] = relationship(lazy="joined")
    emails: Mapped[list[EmailDispatch]] = relationship(
        order_by="EmailDispatch.id.desc()", lazy="selectin", viewonly=True
    )

    __table_args__ = (UniqueConstraint("issuer_id", "dps_series", "dps_number", name="uq_issue_issuer_series_number"),)


class EmailDispatch(Base):
    """Histórico de envios do e-mail de faturamento (uma linha por tentativa)."""

    __tablename__ = "email_dispatches"
    id: Mapped[int] = mapped_column(primary_key=True)
    nfse_issue_id: Mapped[int] = mapped_column(ForeignKey("nfse_issues.id"), nullable=False, index=True)
    trigger: Mapped[str] = mapped_column(String(20), nullable=False)  # AUTOMATICO | MANUAL
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # ENVIADO | FALHA
    to_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    cc_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    redirected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    pdf_source: Mapped[str | None] = mapped_column(String(20))  # OFICIAL | LOCAL
    error: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    issuer_id: Mapped[int | None] = _issuer_fk(nullable=True)  # nulo nos eventos anteriores ao v0.4.0
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
