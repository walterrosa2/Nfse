"""Configuração central da aplicação (12-factor, via variáveis de ambiente / .env)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

# Somente backend/.env (nunca o .env do Docker na raiz) e nunca durante os testes,
# para que nenhuma configuração de outro contexto sobrescreva o ambiente isolado.
if os.environ.get("APP_ENV") != "test":
    load_dotenv(BACKEND_DIR / ".env", override=True)

# Endpoints oficiais da SEFIN Nacional (Emissor Público Nacional - API).
# "Produção restrita" é o ambiente de homologação oficial (tpAmb=2).
SEFIN_URL_HOMOLOGACAO = "https://sefin.producaorestrita.nfse.gov.br/SefinNacional"
SEFIN_URL_PRODUCAO = "https://sefin.nfse.gov.br/SefinNacional"


# Leiaute da DPS "aprendido" em tempo de execução quando NFSE_DPS_LAYOUT=auto: se a SEFIN rejeitar a DPS por esquema
# (E1235 citando finNFSe/xDescServ), o IssueService reenvia no outro leiaute e, dando certo, grava aqui.
# Só vive em memória (reiniciar volta ao padrão por ambiente; custo: uma tentativa rejeitada a mais).
_runtime_dps_layout: str | None = None


def set_runtime_dps_layout(layout: str | None) -> None:
    global _runtime_dps_layout
    if layout not in (None, "nt004", "nt009"):
        raise ValueError(f"Leiaute de DPS desconhecido: {layout!r}")
    _runtime_dps_layout = layout


def get_runtime_dps_layout() -> str | None:
    return _runtime_dps_layout


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False)

    app_env: Literal["dev", "test", "prod"] = "dev"
    app_secret_key: str = Field(default="dev-insecure-change-me", min_length=16)
    app_version: str = "0.4.1"
    access_token_minutes: int = 480

    database_url: str = "sqlite:///./nfse_dev.db"
    cors_origins: str = "http://localhost:5173"
    cookie_secure: bool = False
    # Nome distinto por instalação: navegadores não isolam cookies por porta em localhost.
    cookie_name: str = Field(default="nfse_session", pattern=r"^[A-Za-z0-9_]{1,40}$")

    admin_email: str | None = None
    admin_password: str | None = None

    # Integração NFS-e
    nfse_env: Literal["homologacao", "producao"] = "homologacao"
    nfse_production_confirmed: bool = False
    nfse_provider: Literal["mock", "sefin"] = "mock"
    nfse_sefin_url_homologacao: str = SEFIN_URL_HOMOLOGACAO
    nfse_sefin_url_producao: str = SEFIN_URL_PRODUCAO
    nfse_cert_path: str | None = None
    nfse_cert_password_file: str | None = None
    # Certificados A1 por emitente: <dir>/<cnpj>/cert.pfx + <dir>/<cnpj>/password (somente leitura).
    # O emitente padrão (ENTHUS) continua usando NFSE_CERT_PATH/NFSE_CERT_PASSWORD_FILE se não houver pasta própria.
    nfse_certs_dir: str | None = "/run/nfse-certs"
    # CNPJ do certificado x CNPJ do emitente (só para certificados da pasta por emitente): block | warn | off
    nfse_cert_cnpj_guard: Literal["block", "warn", "off"] = "block"
    nfse_http_timeout: float = 30.0
    nfse_signature_algorithm: Literal["sha1", "sha256"] = "sha1"
    nfse_xsd_version: str = "v1.01"
    nfse_layout_version: str = "1.01"
    # Leiaute da DPS enviado à SEFIN (o atributo `versao` continua "1.01" nos dois):
    #   nt004 - NT 004 v2.0 / XSD v1.01 de 09/02/2026: o que a PRODUÇÃO real aceita até a virada anunciada pela SEFIN;
    #   nt009 - NT 009 (releases 1 e 2) / XSD da produção restrita de 24/11/2026: finNFSe e indDest obrigatórios
    #           em infDPS e xDescServ por último em cServ (a produção restrita já rejeita o leiaute antigo com E1235).
    #   auto  - ADAPTATIVO: começa em nt009 na homologação e em nt004 na produção; se a SEFIN rejeitar a DPS por esquema
    #           (E1235 citando finNFSe/xDescServ/indDest), reenvia a MESMA DPS no outro leiaute e lembra o resultado.
    #           Fixar nt004/nt009 desliga a adaptação (a rejeição é apenas registrada).
    nfse_dps_layout: Literal["auto", "nt004", "nt009"] = "auto"
    nfse_xsd_version_nt009: str = "v1.01-prodrest-20261124"
    nfse_app_version_tag: str = "ENTHUS-NFSE-0.1"

    xml_storage_dir: str = "./storage/xml"

    # E-mail de faturamento (SMTP)
    email_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_from_name: str = "ENTHUS Consultoria"
    smtp_starttls: bool = True
    smtp_timeout: float = 30.0
    # Fora de produção TODO e-mail vai para este endereço (nunca para clientes). Padrão: smtp_from.
    email_homolog_redirect: str | None = None
    # PDF da nota: DANFSe oficial (ADN) com fallback para PDF gerado do XML oficial
    danfse_source: Literal["oficial_com_fallback", "oficial", "local"] = "oficial_com_fallback"
    adn_url_producao: str = "https://adn.nfse.gov.br"
    adn_url_homologacao: str = "https://adn.producaorestrita.nfse.gov.br"
    log_dir: str = "./logs"

    @field_validator("nfse_dps_layout", mode="before")
    @classmethod
    def _normalize_dps_layout(cls, v: object) -> object:
        """Tolera caixa, espaços e aspas (ex.: 'NT009 '); vazio = auto. Valor desconhecido continua recusado."""
        if isinstance(v, str):
            v = v.strip().strip("'\"").strip().lower()
            return v or "auto"
        return v

    @model_validator(mode="after")
    def _guard(self) -> Settings:
        if self.app_env == "prod" and self.app_secret_key.startswith("dev-insecure"):
            raise ValueError("APP_SECRET_KEY deve ser definido em produção.")
        # CA07: produção só com confirmação explícita, evitando uso inadvertido.
        if self.nfse_env == "producao" and not self.nfse_production_confirmed:
            raise ValueError("NFSE_ENV=producao exige NFSE_PRODUCTION_CONFIRMED=true (gate de produção).")
        if self.nfse_env == "producao" and self.nfse_provider != "sefin":
            raise ValueError("NFSE_ENV=producao exige NFSE_PROVIDER=sefin.")
        return self

    @property
    def tp_amb(self) -> str:
        """tpAmb da DPS: 1 - Produção; 2 - Homologação (produção restrita)."""
        return "1" if self.nfse_env == "producao" else "2"

    @property
    def sefin_base_url(self) -> str:
        url = self.nfse_sefin_url_producao if self.nfse_env == "producao" else self.nfse_sefin_url_homologacao
        return url.rstrip("/")

    @property
    def adn_base_url(self) -> str:
        return (self.adn_url_producao if self.nfse_env == "producao" else self.adn_url_homologacao).rstrip("/")

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def dps_layout_adaptive(self) -> bool:
        """True com NFSE_DPS_LAYOUT=auto: o emissor pode trocar de leiaute sozinho (ver issue_service)."""
        return self.nfse_dps_layout == "auto"

    @property
    def dps_layout(self) -> Literal["nt004", "nt009"]:
        """Leiaute efetivo da DPS (resolve o 'auto': o aprendido em execução, senão o padrão do ambiente)."""
        if self.nfse_dps_layout == "auto":
            if _runtime_dps_layout in ("nt004", "nt009"):
                return _runtime_dps_layout  # type: ignore[return-value]
            return "nt009" if self.nfse_env == "homologacao" else "nt004"
        return self.nfse_dps_layout

    def xsd_dir_for(self, layout: str) -> Path:
        version = self.nfse_xsd_version_nt009 if layout == "nt009" else self.nfse_xsd_version
        return BACKEND_DIR / "xsd" / version

    def xsd_tag_for(self, layout: str) -> str:
        """Rótulo gravado em nfse_issues.xsd_version (coluna de 10 caracteres): 'v1.01' no leiaute atual."""
        return "nt009" if layout == "nt009" else self.nfse_xsd_version

    @property
    def xsd_dir(self) -> Path:
        return self.xsd_dir_for(self.dps_layout)

    @property
    def xsd_tag(self) -> str:
        return self.xsd_tag_for(self.dps_layout)


@lru_cache
def get_settings() -> Settings:
    return Settings()
