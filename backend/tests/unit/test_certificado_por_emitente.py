"""Certificado A1 por emitente (v0.4.0): resolução, legado da ENTHUS intacto e guarda de CNPJ (CA03, CA13, CA14)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from app.core.config import Settings
from app.integrations.sefin.client import SefinNacionalProvider
from app.integrations.sefin.errors import ProviderCertificateError
from app.services.certificate_service import (
    OID_ICP_CNPJ,
    CertificateError,
    certificate_configured,
    load_certificate,
    resolve_certificate_source,
)
from tests.conftest import CERT_PASSWORD

CNPJ_A = "10000001000190"  # ENTHUS (padrão)
CNPJ_B = "11222333000181"
CNPJ_X = "11444777000161"


def issuer(cnpj: str, *, default: bool = False, name: str = "EMPRESA") -> SimpleNamespace:
    return SimpleNamespace(cnpj=cnpj, is_default=default, legal_name=name)


def make_pfx(path: Path, cnpj_oid: str | None, password: str = CERT_PASSWORD) -> Path:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "EMPRESA TESTE")])
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
    )
    if cnpj_oid:
        der = bytes([0x0C, len(cnpj_oid)]) + cnpj_oid.encode()  # UTF8String
        san = x509.SubjectAlternativeName([x509.OtherName(x509.ObjectIdentifier(OID_ICP_CNPJ), der)])
        builder = builder.add_extension(san, critical=False)
    cert = builder.sign(key, hashes.SHA256())
    path.write_bytes(
        pkcs12.serialize_key_and_certificates(
            b"t", key, cert, None, serialization.BestAvailableEncryption(password.encode())
        )
    )
    return path


def put_folder(base: Path, cnpj: str, cnpj_oid: str | None) -> None:
    d = base / cnpj
    d.mkdir(parents=True)
    make_pfx(d / "cert.pfx", cnpj_oid)
    (d / "password").write_text(CERT_PASSWORD)


def cfg(tmp_path, **kw) -> Settings:
    return Settings(nfse_certs_dir=str(tmp_path / "emitentes"), **kw)


# ---------------------------------------------------------------- resolução
def test_emitente_padrao_usa_o_certificado_legado_como_na_v030(tmp_path, cert_files):
    pfx, pwd = cert_files
    s = cfg(tmp_path, nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    src = resolve_certificate_source(issuer(CNPJ_A, default=True), s)
    assert (src.path, src.password_file, src.per_issuer) == (str(pfx), str(pwd), False)
    assert certificate_configured(issuer(CNPJ_A, default=True), s)
    assert load_certificate(s, issuer(CNPJ_A, default=True)).subject  # carrega sem nenhuma pasta nova


def test_sem_emitente_informado_mantem_o_comportamento_antigo(tmp_path, cert_files):
    pfx, pwd = cert_files
    s = cfg(tmp_path, nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    assert load_certificate(s).subject
    assert certificate_configured(None, s)


def test_emitente_nao_padrao_nunca_usa_o_certificado_da_enthus(tmp_path, cert_files):
    pfx, pwd = cert_files
    s = cfg(tmp_path, nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    other = issuer(CNPJ_B, name="EMPRESA B")
    assert not certificate_configured(other, s)
    with pytest.raises(CertificateError, match="não configurado para EMPRESA B"):
        load_certificate(s, other)


def test_pasta_do_emitente_tem_prioridade_e_assina_com_o_certificado_dele(tmp_path, cert_files):
    pfx, pwd = cert_files
    put_folder(tmp_path / "emitentes", CNPJ_B, CNPJ_B)
    s = cfg(tmp_path, nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    src = resolve_certificate_source(issuer(CNPJ_B), s)
    assert src.per_issuer and Path(src.path) == tmp_path / "emitentes" / CNPJ_B / "cert.pfx"
    loaded = load_certificate(s, issuer(CNPJ_B))
    assert loaded.cnpj == CNPJ_B


# ---------------------------------------------------------------- guarda de CNPJ (CA14)
def test_cnpj_do_certificado_diferente_bloqueia(tmp_path):
    put_folder(tmp_path / "emitentes", CNPJ_B, CNPJ_X)  # certificado de OUTRA empresa na pasta da B
    with pytest.raises(CertificateError, match="não é o do emitente"):
        load_certificate(cfg(tmp_path), issuer(CNPJ_B, name="EMPRESA B"))


def test_mensagem_da_guarda_nao_expoe_o_cnpj_inteiro(tmp_path):
    put_folder(tmp_path / "emitentes", CNPJ_B, CNPJ_X)
    with pytest.raises(CertificateError) as exc:
        load_certificate(cfg(tmp_path), issuer(CNPJ_B))
    assert CNPJ_X not in str(exc.value)


def test_guarda_em_modo_warn_ou_off_nao_bloqueia(tmp_path):
    put_folder(tmp_path / "emitentes", CNPJ_B, CNPJ_X)
    for mode in ("warn", "off"):
        assert load_certificate(cfg(tmp_path, nfse_cert_cnpj_guard=mode), issuer(CNPJ_B)).cnpj == CNPJ_X


def test_certificado_sem_oid_de_cnpj_apenas_avisa(tmp_path):
    put_folder(tmp_path / "emitentes", CNPJ_B, None)  # CNPJ não identificável: não bloqueia
    loaded = load_certificate(cfg(tmp_path), issuer(CNPJ_B))
    assert loaded.cnpj is None


def test_legado_da_enthus_nunca_e_bloqueado_pela_guarda(tmp_path):
    """Premissa: o certificado atual da ENTHUS (NFSE_CERT_PATH) não passa por esta guarda."""
    pfx = make_pfx(tmp_path / "legado.pfx", CNPJ_X)  # OID diferente do CNPJ da ENTHUS
    pwd = tmp_path / "pwd"
    pwd.write_text(CERT_PASSWORD)
    s = cfg(tmp_path, nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    assert load_certificate(s, issuer(CNPJ_A, default=True)).cnpj == CNPJ_X


def test_senha_errada_na_pasta_do_emitente_so_afeta_aquele_emitente(tmp_path, cert_files):
    pfx, pwd = cert_files
    d = tmp_path / "emitentes" / CNPJ_B
    d.mkdir(parents=True)
    make_pfx(d / "cert.pfx", CNPJ_B)
    (d / "password").write_text("senha-errada")
    s = cfg(tmp_path, nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    with pytest.raises(CertificateError, match="senha inválida"):
        load_certificate(s, issuer(CNPJ_B))
    assert load_certificate(s, issuer(CNPJ_A, default=True)).subject  # EC03: a ENTHUS segue emitindo


# ---------------------------------------------------------------- provedor SEFIN (CA13)
def test_provedor_sem_certificado_do_emitente_falha_so_para_ele(tmp_path, cert_files):
    pfx, pwd = cert_files
    s = cfg(tmp_path, nfse_provider="sefin", nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    handler = httpx.MockTransport(lambda req: httpx.Response(404))
    b = SefinNacionalProvider(s, transport=handler, issuer=issuer(CNPJ_B, name="EMPRESA B"))
    with pytest.raises(ProviderCertificateError, match="EMPRESA B"):
        b.find_access_key_by_dps("DPS1", correlation_id="c")
    a = SefinNacionalProvider(s, transport=handler, issuer=issuer(CNPJ_A, default=True))
    assert a.find_access_key_by_dps("DPS1", correlation_id="c") is None  # 404 = DPS inexistente; certificado ok


def test_provedor_usa_o_certificado_da_pasta_do_emitente(tmp_path):
    put_folder(tmp_path / "emitentes", CNPJ_B, CNPJ_B)
    s = cfg(tmp_path, nfse_provider="sefin")
    p = SefinNacionalProvider(s, transport=httpx.MockTransport(lambda r: httpx.Response(404)), issuer=issuer(CNPJ_B))
    assert p.find_access_key_by_dps("DPS1", correlation_id="c") is None


# ---------------------------------------------------------------- robustez (revisão adversarial)
def _sem_permissao(monkeypatch):
    real = Path.is_file

    def boom(self):
        if "emitentes" in str(self):
            raise PermissionError(13, "negado")
        return real(self)

    monkeypatch.setattr(Path, "is_file", boom)


def test_pasta_ilegivel_nao_derruba_nem_a_enthus(tmp_path, cert_files, monkeypatch):
    """EACCES na pasta do emitente é tratado como 'sem certificado próprio': a ENTHUS cai no legado."""
    pfx, pwd = cert_files
    s = cfg(tmp_path, nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    _sem_permissao(monkeypatch)
    enthus = issuer(CNPJ_A, default=True)
    assert not resolve_certificate_source(enthus, s).per_issuer
    assert certificate_configured(enthus, s) and load_certificate(s, enthus).subject
    other = issuer(CNPJ_B, name="EMPRESA B")
    assert not certificate_configured(other, s)
    with pytest.raises(CertificateError, match="não configurado"):
        load_certificate(s, other)


def test_api_responde_200_com_pasta_ilegivel(auth_api, tmp_path, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("NFSE_CERTS_DIR", str(tmp_path / "emitentes"))
    get_settings.cache_clear()
    try:
        _sem_permissao(monkeypatch)
        for path in ("/api/issuers", "/api/issuer", "/api/system"):
            assert auth_api.get(path).status_code == 200, path
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
