"""Carga segura do certificado A1 (PFX) — somente backend (RN09, T06.01).

Regras: caminho e senha vêm de secrets/arquivos; nada sensível é logado ou retornado.
"""

from __future__ import annotations

import os
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import pkcs12
from loguru import logger

from app.core.config import Settings, get_settings


class CertificateError(Exception):
    """Falha de certificado. A mensagem nunca contém senha ou conteúdo do PFX."""


# OID ICP-Brasil do CNPJ da pessoa jurídica (otherName no SubjectAlternativeName do e-CNPJ).
OID_ICP_CNPJ = "2.16.76.1.3.3"


def _der_text(value: bytes) -> str:
    """Texto de um valor DER simples (UTF8String/PrintableString/IA5String)."""
    if len(value) < 2:
        return ""
    length, offset = value[1], 2
    if length & 0x80:
        n = length & 0x7F
        length, offset = int.from_bytes(value[2 : 2 + n], "big"), 2 + n
    return value[offset : offset + length].decode("ascii", errors="ignore")


@dataclass(frozen=True)
class LoadedCertificate:
    private_key: RSAPrivateKey
    certificate: x509.Certificate
    chain: tuple[x509.Certificate, ...]

    @property
    def cnpj(self) -> str | None:
        """CNPJ do titular, lido do OID ICP-Brasil 2.16.76.1.3.3 (fonte confiável); None se não houver."""
        try:
            san = self.certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        except x509.ExtensionNotFound:
            return None
        for other in san.get_values_for_type(x509.OtherName):
            if other.type_id.dotted_string == OID_ICP_CNPJ:
                digits = "".join(ch for ch in _der_text(other.value) if ch.isdigit())
                if len(digits) == 14:
                    return digits
        return None

    @property
    def subject(self) -> str:
        return self.certificate.subject.rfc4514_string()

    @property
    def not_valid_after(self) -> datetime:
        return self.certificate.not_valid_after_utc

    def info(self) -> dict:
        """Metadados públicos e seguros para exibição."""
        return {
            "subject": self.subject,
            "issuer": self.certificate.issuer.rfc4514_string(),
            "serial_number": format(self.certificate.serial_number, "x"),
            "not_valid_before": self.certificate.not_valid_before_utc.isoformat(),
            "not_valid_after": self.not_valid_after.isoformat(),
            "expired": self.not_valid_after < datetime.now(UTC),
        }


def _is_file(path: Path) -> bool:
    """Path.is_file() que não propaga erro de acesso (ex.: pasta ilegível para o usuário do container).

    Sem isso, uma pasta de certificado sem permissão de leitura derrubaria /api/issuers, /api/issuer e
    /api/system para TODAS as empresas, inclusive a ENTHUS. Tratada como "arquivo ausente", com aviso no log.
    """
    try:
        return path.is_file()
    except OSError as exc:
        logger.warning("Certificado: sem acesso a {p} ({e}); tratado como ausente.", p=path.name, e=type(exc).__name__)
        return False


def _read_password(password_file: str | None) -> bytes:
    if not password_file:
        raise CertificateError("Arquivo de senha do certificado não configurado (NFSE_CERT_PASSWORD_FILE).")
    p = Path(password_file)
    if not _is_file(p):
        raise CertificateError("Arquivo de senha do certificado não encontrado.")
    return p.read_bytes().strip()


@dataclass(frozen=True)
class CertificateSource:
    """De onde vem o certificado de um emitente. `per_issuer` = pasta própria <NFSE_CERTS_DIR>/<cnpj>/."""

    path: str | None
    password_file: str | None
    per_issuer: bool


def resolve_certificate_source(issuer, settings: Settings | None = None) -> CertificateSource:
    """1) pasta própria do emitente; 2) só o emitente PADRÃO usa NFSE_CERT_PATH (legado, como na v0.3.0)."""
    settings = settings or get_settings()
    if issuer is not None and settings.nfse_certs_dir:
        folder = Path(settings.nfse_certs_dir) / "".join(ch for ch in issuer.cnpj if ch.isdigit())
        pfx, pwd = folder / "cert.pfx", folder / "password"
        if _is_file(pfx) and _is_file(pwd):
            return CertificateSource(str(pfx), str(pwd), True)
    if issuer is None or issuer.is_default:
        return CertificateSource(settings.nfse_cert_path or None, settings.nfse_cert_password_file, False)
    return CertificateSource(None, None, False)


def certificate_configured(issuer, settings: Settings | None = None) -> bool:
    return bool(resolve_certificate_source(issuer, settings).path)


def load_certificate(settings: Settings | None = None, issuer=None) -> LoadedCertificate:
    settings = settings or get_settings()
    source = resolve_certificate_source(issuer, settings)
    who = f" para {issuer.legal_name}" if issuer is not None and not issuer.is_default else ""
    if not source.path:
        raise CertificateError(f"Certificado A1 não configurado{who} (NFSE_CERT_PATH ou pasta do emitente).")
    path = Path(source.path)
    if not _is_file(path):
        raise CertificateError("Arquivo do certificado A1 não encontrado.")
    password = _read_password(source.password_file)
    try:
        key, cert, extra = pkcs12.load_key_and_certificates(path.read_bytes(), password)
    except ValueError:
        raise CertificateError("Não foi possível abrir o certificado: senha inválida ou arquivo corrompido.") from None
    if key is None or cert is None:
        raise CertificateError("PFX sem chave privada ou certificado.")
    if not isinstance(key, RSAPrivateKey):
        raise CertificateError("Somente certificados RSA são suportados.")
    now = datetime.now(UTC)
    if cert.not_valid_after_utc < now:
        raise CertificateError(f"Certificado expirado em {cert.not_valid_after_utc:%d/%m/%Y}.")
    if cert.not_valid_before_utc > now:
        raise CertificateError("Certificado ainda não é válido.")
    loaded = LoadedCertificate(key, cert, tuple(extra or ()))
    if issuer is not None and source.per_issuer and settings.nfse_cert_cnpj_guard != "off":
        cert_cnpj = loaded.cnpj
        issuer_cnpj = "".join(ch for ch in issuer.cnpj if ch.isdigit())
        if cert_cnpj and cert_cnpj != issuer_cnpj:
            msg = (
                f"O CNPJ do certificado ({cert_cnpj[:2]}.***.***/****-{cert_cnpj[-2:]}) não é o do emitente "
                f"{issuer.legal_name}. Use o e-CNPJ A1 da própria empresa."
            )
            if settings.nfse_cert_cnpj_guard == "block":
                raise CertificateError(msg)
            logger.warning(msg)
        elif cert_cnpj is None:
            logger.warning(
                "Certificado de {n}: CNPJ não identificável no OID ICP-Brasil; conferência ignorada.",
                n=issuer.legal_name,
            )
    return loaded


@contextmanager
def pem_files(cert: LoadedCertificate) -> Iterator[tuple[str, str]]:
    """Grava cert/chave PEM em diretório temporário privado para mTLS e apaga ao sair."""
    tmpdir = tempfile.mkdtemp(prefix="nfse-mtls-")
    cert_path = os.path.join(tmpdir, "cert.pem")
    key_path = os.path.join(tmpdir, "key.pem")
    try:
        with open(cert_path, "wb") as fh:
            fh.write(cert.certificate.public_bytes(serialization.Encoding.PEM))
            for c in cert.chain:
                fh.write(c.public_bytes(serialization.Encoding.PEM))
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "wb") as fh:
            fh.write(
                cert.private_key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.TraditionalOpenSSL,
                    serialization.NoEncryption(),
                )
            )
        yield cert_path, key_path
    finally:
        for p in (key_path, cert_path):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass
        os.rmdir(tmpdir)
