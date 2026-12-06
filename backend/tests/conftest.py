"""Fixtures de teste: ambiente isolado, banco limpo por teste, certificado A1 sintético."""

from __future__ import annotations

import os
import tempfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="nfse-tests-"))
os.environ.update(
    {
        "APP_ENV": "test",
        "APP_SECRET_KEY": "test-secret-key-0123456789abcdef",
        "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", f"sqlite:///{(_TMP / 'test.db').as_posix()}"),
        "LOG_DIR": str(_TMP / "logs"),
        "XML_STORAGE_DIR": str(_TMP / "xml"),
        "NFSE_ENV": "homologacao",
        "NFSE_PROVIDER": "mock",
        # A suíte base valida o leiaute em PRODUÇÃO (NT 004). O leiaute novo (nt009) é coberto em test_dps_layout_nt009.py.
        "NFSE_DPS_LAYOUT": "nt004",
        "NFSE_CERT_PATH": "",
        "NFSE_CERT_PASSWORD_FILE": "",
        "ADMIN_EMAIL": "admin@enthus.test",
        "ADMIN_PASSWORD": "SenhaForte#2026",
        "CORS_ORIGINS": "http://localhost:5173",
    }
)

import pytest  # noqa: E402
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.hazmat.primitives.serialization import pkcs12  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings, set_runtime_dps_layout  # noqa: E402
from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.core.security import login_rate_limiter  # noqa: E402
from app.domain.enums import TaxIdType  # noqa: E402
from app.integrations.sefin.mock import get_mock_provider  # noqa: E402
from app.models import Client, IssuerCompany  # noqa: E402
from app.services import client_service, seed_service  # noqa: E402

TMP_DIR = _TMP
CERT_PASSWORD = "senha-do-certificado-XYZ"
setup_logging(os.environ["LOG_DIR"])


def make_pfx(path: Path, password: str = CERT_PASSWORD, *, days: int = 365, expired: bool = False) -> Path:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ENTHUS CONSULTORIA LTDA:10000001000190")])
    now = datetime.now(UTC)
    start, end = (
        (now - timedelta(days=30), now - timedelta(days=1))
        if expired
        else (now - timedelta(days=1), now + timedelta(days=days))
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(end)
        .sign(key, hashes.SHA256())
    )
    data = pkcs12.serialize_key_and_certificates(
        b"test", key, cert, None, serialization.BestAvailableEncryption(password.encode())
    )
    path.write_bytes(data)
    return path


@pytest.fixture
def cert_files(tmp_path: Path) -> tuple[Path, Path]:
    pfx = make_pfx(tmp_path / "cert.pfx")
    pwd = tmp_path / "cert_password"
    pwd.write_text(CERT_PASSWORD)
    return pfx, pwd


@pytest.fixture
def settings():
    return get_settings()


@pytest.fixture(autouse=True)
def _clean_state():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    get_mock_provider().reset()
    set_runtime_dps_layout(None)
    login_rate_limiter.reset()
    yield
    set_runtime_dps_layout(None)


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def seeded(db):
    """Admin + emitente configurado + modelo + 4 clientes completos + recorrências de referência."""
    seed_service.ensure_admin(db)
    default_issuer = seed_service.ensure_default_issuer(db)
    db.commit()
    clients = [
        (
            "EMPRESA ALFA CONSTRUCOES LTDA",
            "11000111000114",
            "financeiro@alfa.example",
            "3170206",
            "Uberlândia",
            "MG",
            "38400058",
        ),
        (
            "EMPRESA BETA CONSULTORIA LTDA",
            "12000222000193",
            "financeiro@beta.example",
            "3170107",
            "Uberaba",
            "MG",
            "38045370",
        ),
        (
            "EMPRESA GAMA AUDITORIA LTDA",
            "13000333000162",
            "financeiro@gama.example",
            "3550308",
            "São Paulo",
            "SP",
            "04603905",
        ),
        (
            "EMPRESA DELTA URBANISMO LTDA",
            "14000444000131",
            "financeiro@delta.test",
            "3170206",
            "Uberlândia",
            "MG",
            "38400000",
        ),
    ]
    for name, doc, email, ibge, city, uf, cep in clients:
        c = Client(
            issuer_id=default_issuer.id,
            legal_name=name,
            tax_id=doc,
            tax_id_type=TaxIdType.CNPJ,
            primary_email=email,
            ibge_code=ibge,
            city=city,
            uf=uf,
            zip_code=cep,
            street="RUA TESTE",
            number="100",
            district="CENTRO",
            extra_emails_json=[],
            is_active=True,
        )
        client_service.refresh_client_status(c)
        db.add(c)
    db.commit()
    seed_service.seed_reference(db)
    issuer = db.query(IssuerCompany).first()
    issuer.total_tax_sn_percent = Decimal("6.00")
    issuer.email = "financeiro@enthus.test"
    db.commit()
    return db


@pytest.fixture
def api() -> TestClient:
    from app.main import app

    return TestClient(app)


@pytest.fixture
def auth_api(api: TestClient, seeded) -> TestClient:
    r = api.post("/api/auth/login", json={"email": "admin@enthus.test", "password": "SenhaForte#2026"})
    assert r.status_code == 200, r.text
    return api
