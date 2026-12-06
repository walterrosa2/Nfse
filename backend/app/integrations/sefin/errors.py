"""Classificação de erros da integração (T06.04).

Distingue falhas em que a SEFIN COMPROVADAMENTE não processou a DPS (seguro reenviar)
de falhas em que o processamento é INCERTO (exige conciliação antes de qualquer reenvio).
"""

from __future__ import annotations


class ProviderError(Exception):
    """Base. `processing_uncertain` indica se a DPS pode ter sido processada."""

    processing_uncertain = False
    kind = "PROVIDER_ERROR"

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class ProviderConnectionError(ProviderError):
    """Conexão não estabelecida (DNS, recusa, handshake TLS) — requisição não chegou."""

    kind = "CONEXAO"


class ProviderCertificateError(ProviderError):
    kind = "CERTIFICADO"


class ProviderHttpClientError(ProviderError):
    """4xx técnico (401/403/404/415...) — servidor recusou sem processar a DPS."""

    kind = "HTTP_4XX"


class ProviderTimeoutError(ProviderError):
    kind = "TIMEOUT"
    processing_uncertain = True


class ProviderServerError(ProviderError):
    kind = "HTTP_5XX"
    processing_uncertain = True


class ProviderProtocolError(ProviderError):
    """Resposta inesperada/ilegível após envio — tratar como incerto."""

    kind = "RESPOSTA_INVALIDA"
    processing_uncertain = True
