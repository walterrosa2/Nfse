"""SefinNacionalProvider — cliente HTTP com mTLS (certificado A1 ICP-Brasil)."""

from __future__ import annotations

import time
from typing import Any

import httpx
from loguru import logger

from app.core.config import Settings, get_settings
from app.integrations.sefin import mapper
from app.integrations.sefin.adapter import IssueResult, NfseResult
from app.integrations.sefin.errors import (
    ProviderCertificateError,
    ProviderConnectionError,
    ProviderHttpClientError,
    ProviderProtocolError,
    ProviderServerError,
    ProviderTimeoutError,
)
from app.services.certificate_service import CertificateError, load_certificate, pem_files


class SefinNacionalProvider:
    name = "sefin"

    def __init__(
        self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None, issuer=None
    ) -> None:
        self.settings = settings or get_settings()
        self._transport = transport  # injetável em testes
        self.issuer = issuer  # emitente cujo certificado A1 assina/autentica (None = padrão/legado)

    # ------------------------------------------------------------------ http
    def _request(
        self, method: str, path: str, *, correlation_id: str, json: Any = None, sent_payload: bool = False
    ) -> httpx.Response:
        url = f"{self.settings.sefin_base_url}{path}"
        try:
            cert = load_certificate(self.settings, self.issuer)
        except CertificateError as exc:
            raise ProviderCertificateError(str(exc)) from None

        headers = {"Accept": "application/json", "X-Correlation-ID": correlation_id}
        started = time.monotonic()
        with pem_files(cert) as (cert_path, key_path):
            kwargs: dict[str, Any] = {
                "timeout": httpx.Timeout(self.settings.nfse_http_timeout, connect=10.0),
                "headers": headers,
            }
            if self._transport is not None:
                kwargs["transport"] = self._transport
            else:
                kwargs["cert"] = (cert_path, key_path)
            try:
                with httpx.Client(**kwargs) as client:
                    resp = client.request(method, url, json=json)
            except httpx.ConnectTimeout:
                raise ProviderConnectionError("Tempo de conexão esgotado (requisição não enviada).") from None
            except httpx.TimeoutException:
                # Timeout de leitura/escrita: a SEFIN pode ter processado.
                raise ProviderTimeoutError("Tempo de resposta esgotado; processamento incerto.") from None
            except httpx.ConnectError as exc:
                raise ProviderConnectionError(f"Falha de conexão: {type(exc).__name__}") from None
            except httpx.HTTPError as exc:
                if sent_payload:
                    raise ProviderProtocolError(f"Falha de transporte após envio: {type(exc).__name__}") from None
                raise ProviderConnectionError(f"Falha de transporte: {type(exc).__name__}") from None
        logger.info(
            "SEFIN {method} {path} -> {status} em {ms} ms",
            method=method,
            path=path.split("/")[1] if "/" in path else path,
            status=resp.status_code,
            ms=int((time.monotonic() - started) * 1000),
        )
        return resp

    @staticmethod
    def _json(resp: httpx.Response) -> Any:
        try:
            return resp.json()
        except ValueError:
            return None

    # ------------------------------------------------------------------ API
    def issue(self, signed_dps_xml: bytes, *, correlation_id: str) -> IssueResult:
        resp = self._request(
            "POST", "/nfse", correlation_id=correlation_id, json=mapper.encode_dps(signed_dps_xml), sent_payload=True
        )
        body = self._json(resp)
        if resp.status_code in (200, 201):
            if not isinstance(body, dict):
                raise ProviderProtocolError("Resposta de sucesso sem corpo JSON.", status_code=resp.status_code)
            result = mapper.parse_issue_success(body, resp.status_code)
            if not result.access_key:
                raise ProviderProtocolError("Resposta de sucesso sem chave de acesso.", status_code=resp.status_code)
            return result
        if resp.status_code >= 500:
            raise ProviderServerError(f"SEFIN indisponível (HTTP {resp.status_code}).", status_code=resp.status_code)
        rejections = mapper.parse_rejection(body)
        if rejections:  # rejeição fiscal/negocial (normalmente HTTP 400)
            return IssueResult(success=False, rejections=rejections, http_status=resp.status_code)
        raise ProviderHttpClientError(f"Requisição recusada (HTTP {resp.status_code}).", status_code=resp.status_code)

    def get_by_access_key(self, access_key: str, *, correlation_id: str) -> NfseResult:
        resp = self._request("GET", f"/nfse/{access_key}", correlation_id=correlation_id)
        if resp.status_code == 200 and isinstance(body := self._json(resp), dict):
            return mapper.parse_nfse_query(body)
        if resp.status_code >= 500:
            raise ProviderServerError(f"SEFIN indisponível (HTTP {resp.status_code}).", status_code=resp.status_code)
        raise ProviderHttpClientError(
            f"Consulta de NFS-e falhou (HTTP {resp.status_code}).", status_code=resp.status_code
        )

    def _is_malformed_dps_id(self, resp: httpx.Response) -> bool:
        """E2400 \"Identificador mal formado\" na consulta por DPS."""
        if resp.status_code != 400 or not isinstance(body := self._json(resp), dict):
            return False
        erro = body.get("erro") or body.get("erros") or {}
        erros = erro if isinstance(erro, list) else [erro]
        return any(isinstance(e, dict) and str(e.get("codigo") or e.get("Codigo")) == "E2400" for e in erros)

    def find_access_key_by_dps(self, dps_id: str, *, correlation_id: str) -> str | None:
        resp = self._request("GET", f"/dps/{dps_id}", correlation_id=correlation_id)
        if dps_id.startswith("DPS") and self._is_malformed_dps_id(resp):
            # SefinNacional 1.6.0 (produção restrita desde nov/2026): a consulta quer só os 42 dígitos, sem "DPS".
            # Só repete quando a SEFIN diz explicitamente que o identificador está mal formado (E2400).
            resp = self._request("GET", f"/dps/{dps_id[3:]}", correlation_id=correlation_id)
        if resp.status_code == 404:
            return None
        if resp.status_code == 200 and isinstance(body := self._json(resp), dict):
            chave = mapper._get(body, "chaveAcesso")
            return str(chave) if chave else None
        if resp.status_code >= 500:
            raise ProviderServerError(f"SEFIN indisponível (HTTP {resp.status_code}).", status_code=resp.status_code)
        raise ProviderHttpClientError(
            f"Consulta de DPS falhou (HTTP {resp.status_code}).", status_code=resp.status_code
        )
