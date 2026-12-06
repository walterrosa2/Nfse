"""Mapeia entidades internas -> DpsData e concentra as validações de negócio pré-envio.

Escopo fiscal (documentado em docs/DPS_MAPPING.md): prestador ME/EPP optante do Simples
Nacional com apuração pelo SN (opSimpNac=3, regApTribSN=1) ou MEI (opSimpNac=2), com ISSQN
tributável. O ISS é não retido, exceto para clientes de ME/EPP marcados como "ISS retido pelo
tomador" (tpRetISSQN=2), quando a DPS leva a alíquota do ISS no Simples em pAliq (Anexo I v1.01,
E0621/E0595). O MEI nunca tem retenção (E0583) nem pAliq (E0600). Outros cenários (intermediário,
não optante, regime fora do SN) seguem bloqueados.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app.domain.enums import TaxIdType
from app.domain.rules import is_valid_iss_sn_withholding_rate, withheld_issqn
from app.models import Client, IssuerCompany, PreIssue, ServiceModel
from app.services import client_service, ibge_service
from app.services.dps_xml_service import DpsData, DpsIssuer, DpsService, DpsTaker, build_dps_xml, sanitize
from app.services.xsd_validation_service import validate_xml

TZ = ZoneInfo("America/Sao_Paulo")

FIELD_LABELS = {
    "issuer": "Empresa emitente não cadastrada",
    "cnpj": "CNPJ inválido",
    "ibge_code": "Código IBGE do município inválido",
    "uf": "UF inválida",
    "simples_option": "Situação no Simples Nacional inválida",
    "tax_regime": "Regime de apuração do Simples Nacional não informado",
    "total_tax_sn_percent": "Percentual aproximado de tributos do Simples (pTotTribSN) não informado",
    "dps_series": "Série da DPS deve estar entre 1 e 49999 (aplicativo próprio)",
    "email": "E-mail inválido",
    "legal_name": "Razão social obrigatória",
    "tax_id": "CPF/CNPJ inválido",
    "primary_email": "E-mail principal inválido ou ausente",
    "zip_code": "CEP ausente ou inválido",
    "city": "Município ausente",
    "street": "Logradouro ausente",
    "number": "Número do endereço ausente",
    "district": "Bairro ausente",
}


def now_brt() -> datetime:
    return datetime.now(TZ)


def withholding_type(client: Client, service_model: ServiceModel) -> str:
    """tpRetISSQN efetivo. A retenção é atributo do TOMADOR (cadastro do cliente); o modelo de
    serviço só pode exigir retenção por conta própria se não for "1" (o que é bloqueado)."""
    return "2" if client.issqn_withheld else service_model.issqn_withholding_type


@dataclass(frozen=True)
class WithholdingProjection:
    withheld: bool
    rate: Decimal | None
    amount: Decimal | None
    net: Decimal


def project_withholding(pi: PreIssue, issuer: IssuerCompany | None) -> WithholdingProjection:
    """Valores esperados na NFS-e com o cadastro atual (a SEFIN calcula os oficiais)."""
    if issuer is not None and issuer.simples_option == "2":
        return WithholdingProjection(False, None, None, pi.amount)  # MEI: sem retenção (E0583)
    if not pi.client.issqn_withheld:
        return WithholdingProjection(False, None, None, pi.amount)
    rate = issuer.issqn_sn_rate_percent if issuer else None
    if not is_valid_iss_sn_withholding_rate(rate):
        return WithholdingProjection(True, rate, None, pi.amount)
    iss = withheld_issqn(pi.amount, rate)
    return WithholdingProjection(True, rate, iss, pi.amount - iss)


def _err(field: str, message: str) -> dict:
    return {"field": field, "message": message}


def business_errors(pi: PreIssue, issuer: IssuerCompany | None, today: date | None = None) -> list[dict]:
    today = today or now_brt().date()
    errors: list[dict] = []
    for f in client_service.issuer_missing_fields(issuer):
        errors.append(_err(f"emitente.{f}", f"Emitente: {FIELD_LABELS.get(f, f)}"))
    if issuer is not None:
        if issuer.simples_option != "2" and (issuer.simples_option != "3" or issuer.tax_regime != "1"):
            errors.append(
                _err(
                    "emitente.simples_option",
                    "Suportados: ME/EPP do Simples Nacional com apuração pelo SN (opSimpNac=3, regApTribSN=1) "
                    "ou MEI (opSimpNac=2).",
                )
            )
        if issuer.special_tax_regime != "0":
            errors.append(
                _err(
                    "emitente.special_tax_regime",
                    "Para ME/EPP com apuração pelo SN ou MEI o regime especial deve ser 'Nenhum' (E0174/E0175).",
                )
            )
    c = pi.client
    if c.issuer_id != pi.issuer_id or pi.service_model.issuer_id != pi.issuer_id:
        errors.append(_err("cliente", "Cliente ou modelo de serviço pertence a outra empresa emitente."))
    if not c.is_active:
        errors.append(_err("cliente", "Cliente inativo."))
    for f in client_service.client_missing_fields(c):
        label = FIELD_LABELS.get(f, f)
        errors.append(
            _err(
                f"cliente.{f}",
                f"Cliente: {label if label[:2].isupper() else label[0].lower() + label[1:]} (cadastro incompleto).",
            )
        )
    sm = pi.service_model
    if not sm.is_active:
        errors.append(_err("modelo", "Modelo de serviço inativo."))
    if sm.issqn_withholding_type != "1":
        errors.append(
            _err(
                "modelo.issqn_withholding_type",
                "O modelo de serviço deve ficar como 'Não retido'. A retenção do ISS pelo tomador é "
                "configurada no cadastro do cliente (Clientes → Editar → ISS retido pelo tomador).",
            )
        )
    is_mei = issuer is not None and issuer.simples_option == "2"
    if c.issqn_withheld and is_mei:
        errors.append(
            _err(
                "cliente.issqn_withheld",
                "Emitente MEI não pode ter ISS retido pelo tomador (a DPS do MEI vai com tpRetISSQN=1 e sem "
                "pAliq; E0583/E0600). Desmarque 'ISS retido' no cadastro do cliente.",
            )
        )
    elif c.issqn_withheld:
        rate = issuer.issqn_sn_rate_percent if issuer else None
        if not is_valid_iss_sn_withholding_rate(rate):
            errors.append(
                _err(
                    "emitente.issqn_sn_rate_percent",
                    "Cliente com ISS retido: informe em Configurações a alíquota do ISS no Simples Nacional "
                    "(pAliq), entre 1,80% e 5,00% (E0621/E0595).",
                )
            )
        if c.tax_id_type == TaxIdType.CPF:
            errors.append(
                _err(
                    "cliente.issqn_withheld",
                    "Retenção do ISS por tomador pessoa física (CPF) depende de autorização do município "
                    "(E0667) e não é suportada.",
                )
            )
    if sm.issqn_tax_type != "1":
        errors.append(_err("modelo.issqn_tax_type", "MVP suporta apenas operação tributável (tribISSQN=1)."))
    loc = sm.incidence_city_ibge or (issuer.ibge_code if issuer else None)
    if not ibge_service.is_valid_code(loc):
        errors.append(_err("modelo.incidence_city_ibge", "Local da prestação (IBGE) inválido."))
    if pi.amount is None or pi.amount <= 0:
        errors.append(_err("amount", "Valor do serviço deve ser maior que zero."))
    if not sanitize(pi.description, multiline=True):
        errors.append(_err("description", "Descrição do serviço obrigatória."))
    elif len(pi.description) > 2000:
        errors.append(_err("description", "Descrição excede 2000 caracteres."))
    if pi.competence_date.strftime("%Y-%m") != pi.competence_month:
        errors.append(_err("competence_date", "Data de competência fora do mês de competência."))
    if pi.competence_date > today:
        errors.append(_err("competence_date", "Data de competência não pode ser posterior à data de emissão (E0015)."))
    return errors


def build_dps_data(
    pi: PreIssue,
    issuer: IssuerCompany,
    settings: Settings,
    *,
    series: str,
    number: int,
    dh_emi: datetime,
    layout: str | None = None,
) -> DpsData:
    c = pi.client
    sm = pi.service_model
    return DpsData(
        tp_amb=settings.tp_amb,
        dh_emi=dh_emi,
        app_version=settings.nfse_app_version_tag,
        series=series,
        number=number,
        competence_date=pi.competence_date,
        layout_version=settings.nfse_layout_version,
        layout=layout or settings.dps_layout,
        issuer=DpsIssuer(
            cnpj=issuer.cnpj,
            ibge_code=issuer.ibge_code,
            municipal_registration=issuer.municipal_registration,
            phone=issuer.phone,
            email=issuer.email,
            simples_option=issuer.simples_option,
            tax_regime=issuer.tax_regime,
            special_tax_regime=issuer.special_tax_regime,
            total_tax_sn_percent=issuer.total_tax_sn_percent,
        ),
        taker=DpsTaker(
            tax_id=c.tax_id,
            legal_name=c.legal_name,
            email=c.primary_email,
            ibge_code=c.ibge_code,
            zip_code=c.zip_code,
            street=c.street,
            number=c.number,
            complement=c.complement,
            district=c.district,
            include_address=client_service.client_has_full_address(c),
        ),
        service=DpsService(
            national_tax_code=sm.national_tax_code,
            municipal_tax_code=sm.municipal_tax_code,
            nbs_code=sm.nbs_code,
            description=pi.description,
            issqn_tax_type=sm.issqn_tax_type,
            issqn_withholding_type=withholding_type(c, sm),
            service_city_ibge=sm.incidence_city_ibge or issuer.ibge_code,
            issqn_rate=issuer.issqn_sn_rate_percent if withholding_type(c, sm) != "1" else None,
        ),
        amount=pi.amount,
    )


def emission_datetime() -> datetime:
    """dhEmi com margem de 1 minuto para respeitar dhEmi <= dhProc (E0008)."""
    return (now_brt() - timedelta(minutes=1)).replace(microsecond=0)


def preview_xsd_errors(pi: PreIssue, issuer: IssuerCompany, settings: Settings) -> list[dict]:
    """Valida contra o XSD um XML de pré-visualização (número provisório)."""
    data = build_dps_data(pi, issuer, settings, series=issuer.dps_series, number=1, dh_emi=emission_datetime())
    return [{"field": "xsd", "message": e.message, "path": e.path} for e in validate_xml(build_dps_xml(data))]
