"""Interface interna do provedor NFS-e (ARCHITECTURE §7) e tipos de retorno."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class RejectionItem:
    code: str
    description: str
    complement: str | None = None

    def as_dict(self) -> dict:
        return {"code": self.code, "description": self.description, "complement": self.complement}


@dataclass(frozen=True)
class IssueResult:
    success: bool
    access_key: str | None = None
    nfse_xml: bytes | None = None
    nfse_number: str | None = None
    processed_at: datetime | None = None
    rejections: list[RejectionItem] = field(default_factory=list)
    alerts: list[RejectionItem] = field(default_factory=list)
    http_status: int | None = None


@dataclass(frozen=True)
class NfseResult:
    access_key: str
    nfse_xml: bytes
    nfse_number: str | None
    processed_at: datetime | None


class NfseProvider(Protocol):
    name: str

    def issue(self, signed_dps_xml: bytes, *, correlation_id: str) -> IssueResult: ...

    def get_by_access_key(self, access_key: str, *, correlation_id: str) -> NfseResult: ...

    def find_access_key_by_dps(self, dps_id: str, *, correlation_id: str) -> str | None:
        """GET /dps/{id}: chave de acesso da NFS-e gerada pela DPS, ou None se inexistente."""
        ...
