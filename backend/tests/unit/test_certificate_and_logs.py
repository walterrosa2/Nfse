"""T06.01 / T00.03 / CA09 — certificado seguro e logs sem segredos."""

import os
from pathlib import Path

import pytest
from loguru import logger

from app.core.config import Settings
from app.core.logging import mask_document, redact, redact_text
from app.services.certificate_service import CertificateError, load_certificate, pem_files
from tests.conftest import CERT_PASSWORD, TMP_DIR, make_pfx


def _settings(pfx: Path | str | None, pwd: Path | str | None) -> Settings:
    return Settings(nfse_cert_path=str(pfx) if pfx else None, nfse_cert_password_file=str(pwd) if pwd else None)


def test_carrega_certificado_valido(cert_files):
    pfx, pwd = cert_files
    cert = load_certificate(_settings(pfx, pwd))
    info = cert.info()
    assert "10000001000190" in info["subject"] and info["expired"] is False
    assert "private" not in str(info).lower()


def test_senha_errada_falha_sem_vazar_senha(cert_files, tmp_path):
    pfx, _ = cert_files
    wrong = tmp_path / "wrong"
    wrong.write_text("senha-errada-123")
    with pytest.raises(CertificateError) as exc:
        load_certificate(_settings(pfx, wrong))
    assert "senha-errada-123" not in str(exc.value) and CERT_PASSWORD not in str(exc.value)


@pytest.mark.parametrize("case", ["sem_path", "arquivo_inexistente", "sem_senha", "senha_inexistente"])
def test_certificado_indisponivel(case, cert_files, tmp_path):
    pfx, pwd = cert_files
    s = {
        "sem_path": _settings(None, pwd),
        "arquivo_inexistente": _settings(tmp_path / "nao.pfx", pwd),
        "sem_senha": _settings(pfx, None),
        "senha_inexistente": _settings(pfx, tmp_path / "nao"),
    }[case]
    with pytest.raises(CertificateError):
        load_certificate(s)


def test_certificado_expirado(tmp_path):
    pfx = make_pfx(tmp_path / "exp.pfx", expired=True)
    pwd = tmp_path / "p"
    pwd.write_text(CERT_PASSWORD)
    with pytest.raises(CertificateError, match="expirado"):
        load_certificate(_settings(pfx, pwd))


def test_pem_temporario_removido(cert_files):
    cert = load_certificate(_settings(*cert_files))
    with pem_files(cert) as (c, k):
        assert os.path.exists(c) and os.path.exists(k)
    assert not os.path.exists(c) and not os.path.exists(k)


def test_redacao():
    assert redact({"password": "x", "nested": {"cert_password": "y"}, "ok": 1}) == {
        "password": "***",
        "nested": {"cert_password": "***"},
        "ok": 1,
    }
    assert "segredo" not in redact_text('{"senha": "segredo"}')
    assert "AAAA" not in redact_text("-----BEGIN PRIVATE KEY-----AAAA-----END PRIVATE KEY-----")
    assert redact(b"\x00\x01") == "<2 bytes>"
    assert mask_document("10000001000190") == "1000********90"


def test_log_em_arquivo_nao_contem_senha():
    logger.info("tentativa com password=SuperSecreta123 e Bearer abc.def.ghi")
    logger.complete()
    content = (TMP_DIR / "logs" / "app.log").read_text(encoding="utf-8")
    assert "SuperSecreta123" not in content and "abc.def.ghi" not in content
