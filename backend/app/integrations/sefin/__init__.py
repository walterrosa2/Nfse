"""Fábrica do provedor NFS-e conforme configuração."""

from __future__ import annotations

from app.core.config import get_settings
from app.integrations.sefin.adapter import NfseProvider


def get_provider(issuer=None) -> NfseProvider:
    settings = get_settings()
    if settings.nfse_provider == "sefin":
        from app.integrations.sefin.client import SefinNacionalProvider

        return SefinNacionalProvider(settings, issuer=issuer)
    from app.integrations.sefin.mock import get_mock_provider

    return get_mock_provider()
