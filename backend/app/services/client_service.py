"""Regras cadastrais de clientes (RF04/RF06) e da empresa emitente."""

from __future__ import annotations

from app.domain.enums import RegistrationStatus
from app.domain.rules import is_valid_email, is_valid_tax_id, normalize_cep
from app.models import Client, IssuerCompany
from app.services import ibge_service

UFS = {
    "AC",
    "AL",
    "AM",
    "AP",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MG",
    "MS",
    "MT",
    "PA",
    "PB",
    "PE",
    "PI",
    "PR",
    "RJ",
    "RN",
    "RO",
    "RR",
    "RS",
    "SC",
    "SE",
    "SP",
    "TO",
}


def client_missing_fields(c: Client) -> list[str]:
    """Campos obrigatórios para emissão. Endereço detalhado é opcional no XSD (toma/end)."""
    missing: list[str] = []
    if not (c.legal_name or "").strip():
        missing.append("legal_name")
    if not is_valid_tax_id(c.tax_id):
        missing.append("tax_id")
    if not is_valid_email(c.primary_email):
        missing.append("primary_email")
    if not normalize_cep(c.zip_code):
        missing.append("zip_code")
    if not (c.city or "").strip():
        missing.append("city")
    if (c.uf or "") not in UFS:
        missing.append("uf")
    if not ibge_service.is_valid_code(c.ibge_code):
        missing.append("ibge_code")
    elif c.uf and ibge_service.describe(c.ibge_code)[1] != c.uf:
        missing.append("ibge_code")
    # Endereço do tomador: opcional no XSD, mas as notas emitidas pelo portal sempre o trazem.
    # Exigido para não emitir nota sem endereço silenciosamente.
    for f in ("street", "number", "district"):
        if not (getattr(c, f) or "").strip():
            missing.append(f)
    return missing


def client_has_full_address(c: Client) -> bool:
    """O grupo toma/end exige xLgr, nro e xBairro além de cMun e CEP."""
    return (
        all((x or "").strip() for x in (c.street, c.number, c.district))
        and bool(normalize_cep(c.zip_code))
        and ibge_service.is_valid_code(c.ibge_code)
    )


def refresh_client_status(c: Client) -> Client:
    missing = client_missing_fields(c)
    c.missing_fields_json = missing
    c.registration_status = RegistrationStatus.INCOMPLETO if missing else RegistrationStatus.COMPLETO
    return c


def issuer_missing_fields(i: IssuerCompany | None) -> list[str]:
    if i is None:
        return ["issuer"]
    missing: list[str] = []
    if not is_valid_tax_id(i.cnpj) or len(i.cnpj) != 14:
        missing.append("cnpj")
    if not ibge_service.is_valid_code(i.ibge_code):
        missing.append("ibge_code")
    if i.uf not in UFS:
        missing.append("uf")
    if i.simples_option not in {"1", "2", "3"}:
        missing.append("simples_option")
    if i.simples_option == "3":
        # Só ME/EPP exige regime de apuração e pTotTribSN; MEI ("2") e não optante ("1") não os enviam (E0162/E0710).
        if i.tax_regime not in {"1", "2", "3"}:
            missing.append("tax_regime")
        # E0712: ME/EPP não pode usar indTotTrib -> usamos pTotTribSN (TSDec2V2).
        if i.total_tax_sn_percent is None or not (0 <= i.total_tax_sn_percent < 100):
            missing.append("total_tax_sn_percent")
    if not (i.dps_series or "").isdigit() or not (1 <= int(i.dps_series) <= 49999):
        # E0010: série 00001-49999 = emissão por aplicativo próprio.
        missing.append("dps_series")
    if i.email and not is_valid_email(i.email):
        missing.append("email")
    return missing
