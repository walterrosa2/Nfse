"""Seeds idempotentes de referência (T02.02, T03.02, T04.02) e usuário admin (T01.03)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import get_settings
from app.core.security import hash_password
from app.domain.enums import TaxIdType
from app.models import Client, IssuerCompany, Recurrence, ServiceModel, User
from app.services import client_service, issuer_service

ISSUER = {
    "legal_name": "ENTHUS CONSULTORIA LTDA",
    "cnpj": "10000001000190",
    "city": "Uberlândia",
    "uf": "MG",
    "ibge_code": "3170206",
    "simples_option": "3",
    "tax_regime": "1",
    "special_tax_regime": "0",
    "dps_series": "1",
    "phone": "34999990001",
    "email": "contato@enthus.example",
    "zip_code": "38400000",
    "address": "RUA EXEMPLO, 100, CENTRO",
    "total_tax_sn_percent": Decimal("6.00"),
}

SERVICE_MODEL = {
    "name": "Treinamento / Implantação IA",
    "national_tax_code": "080201",  # 08.02.01
    "nbs_code": "122051900",  # 1.2205.19.00
    "default_description": "Treinamento e implantação de soluções baseadas em IA",
    "issqn_tax_type": "1",  # operação tributável
    "issqn_withholding_type": "1",  # não retido
}

# Clientes de exemplo adicionais para demonstracao do sistema.
EXTRA_CLIENTS = [
    {
        "legal_name": "EMPRESA DELTA URBANISMO LTDA",
        "tax_id": "14000444000131",
        "street": "RUA DAS ACACIAS",
        "number": "400",
        "complement": "SALA 101",
        "district": "JARDIM",
        "city": "Uberlândia",
        "uf": "MG",
        "ibge_code": "3170206",
        "zip_code": "38400000",
        "primary_email": "financeiro@delta.example",
        "notes": "Cliente exemplo de treinamento.",
    },
    {
        "legal_name": "EMPRESA EPSILON CAPITAL LTDA",
        "tax_id": "15000555000100",
        "street": "RUA DOS PINHEIROS",
        "number": "500",
        "complement": "SALA 501",
        "district": "JARDIM SUL",
        "city": "Uberlândia",
        "uf": "MG",
        "ibge_code": "3170206",
        "zip_code": "38400000",
        "primary_email": "financeiro@epsilon.example",
        "notes": "Cliente exemplo de consultoria.",
    },
]

# Saneamento aplicado apenas a clientes importados com endereço incompleto
# (não sobrescreve cadastros já corrigidos).
CLIENT_PATCHES = {
    "11000111000114": {  # EMPRESA ALFA
        "street": "AVENIDA CENTRAL",
        "number": "100",
        "complement": "ANEXO",
        "district": "CENTRO",
    },
    "13000333000162": {  # EMPRESA GAMA
        "street": "AVENIDA PAULISTA",
        "number": "300",
        "complement": "CONJ 12",
        "district": "BELA VISTA",
    },
    "16000666000180": {  # EMPRESA ZETA
        "legal_name": "EMPRESA ZETA DISTRIBUICAO S.A.",
        "street": "AVENIDA BRASIL",
        "number": "600",
        "complement": "LOJA 1",
        "district": "CENTRO",
        "city": "Uberlândia",
        "uf": "MG",
        "ibge_code": "3170206",
        "zip_code": "38400452",
    },
    "17000777000159": {  # EMPRESA ETA
        "street": "SEGUNDA AVENIDA",
        "number": "S/N",
        "complement": "QUADRA 1 LOTE 1",
        "district": "CENTRO",
        "city": "Aparecida de Goiânia",
        "uf": "GO",
        "ibge_code": "5201405",
    },
}

RECURRENCES = [
    ("11000111000114", Decimal("3000.00"), None),
    ("12000222000193", Decimal("7000.00"), None),
    ("13000333000162", Decimal("2000.00"), None),
    ("14000444000131", Decimal("5000.00"), "Processo de formação em IA - Etapa 1 - Treinamentos."),
    ("15000555000100", Decimal("4500.00"), None),
]


def ensure_admin(db: Session) -> User | None:
    s = get_settings()
    if db.scalar(select(func.count(User.id))):
        return None
    if not s.admin_email or not s.admin_password:
        logger.warning("Nenhum usuário cadastrado e ADMIN_EMAIL/ADMIN_PASSWORD não definidos.")
        return None
    if len(s.admin_password) < 10:
        raise ValueError("ADMIN_PASSWORD deve ter ao menos 10 caracteres.")
    user = User(email=s.admin_email.lower().strip(), password_hash=hash_password(s.admin_password))
    db.add(user)
    audit.record(
        db, action="user.bootstrap_admin", result="success", actor="system", entity_type="user", entity_id=user.email
    )
    db.commit()
    return user


def ensure_default_issuer(db: Session) -> IssuerCompany:
    """Emitente padrão (ENTHUS): criado só se a instalação ainda não tiver nenhum emitente."""
    issuer = issuer_service.default(db)
    if issuer is None:
        issuer = IssuerCompany(
            **ISSUER,
            environment=get_settings().nfse_env,
            is_default=True,
            is_active=True,
            display_name="ENTHUS",
            email_auto_enabled=True,
        )
        db.add(issuer)
        db.flush()
    return issuer


def seed_reference(db: Session) -> dict:
    """Seeds de referência SOMENTE do emitente padrão (nunca criam dados em outro emitente)."""
    s = get_settings()
    out = {"issuer": False, "service_model": False, "clients": [], "recurrences": 0}
    out["issuer"] = issuer_service.default(db) is None
    issuer = ensure_default_issuer(db)
    issuer.environment = s.nfse_env  # reflete o ambiente efetivo (somente leitura na UI)

    sm = db.scalars(
        select(ServiceModel).where(ServiceModel.issuer_id == issuer.id, ServiceModel.name == SERVICE_MODEL["name"])
    ).first()
    if sm is None:
        sm = ServiceModel(**SERVICE_MODEL, issuer_id=issuer.id)
        db.add(sm)
        out["service_model"] = True

    for data in EXTRA_CLIENTS:
        if (
            db.scalars(select(Client).where(Client.issuer_id == issuer.id, Client.tax_id == data["tax_id"])).first()
            is None
        ):
            c = Client(**data, issuer_id=issuer.id, tax_id_type=TaxIdType.CNPJ, extra_emails_json=[], is_active=True)
            client_service.refresh_client_status(c)
            db.add(c)
            out["clients"].append(data["legal_name"])
    db.flush()

    out["patched"] = []
    for tax_id, patch in CLIENT_PATCHES.items():
        client = db.scalars(select(Client).where(Client.issuer_id == issuer.id, Client.tax_id == tax_id)).first()
        # Só corrige cadastro com endereço incompleto; cadastro já saneado (inclusive na tela) fica intacto.
        if client is None or client_service.client_has_full_address(client):
            continue
        for field, value in patch.items():
            setattr(client, field, value)
        client_service.refresh_client_status(client)
        out["patched"].append(client.legal_name)

    for tax_id, amount, desc in RECURRENCES:
        client = db.scalars(select(Client).where(Client.issuer_id == issuer.id, Client.tax_id == tax_id)).first()
        if client is None:
            logger.warning("Seed de recorrência ignorado: cliente {doc} não importado.", doc=tax_id[:4] + "***")
            continue
        exists = db.scalars(
            select(Recurrence).where(Recurrence.client_id == client.id, Recurrence.service_model_id == sm.id)
        ).first()
        if exists:
            continue
        db.add(
            Recurrence(
                issuer_id=issuer.id,
                client_id=client.id,
                service_model_id=sm.id,
                default_amount=amount,
                description_override=desc,
                start_date=date(2026, 10, 1),
                is_active=True,
            )
        )
        out["recurrences"] += 1
    audit.record(db, action="seed.reference", result="success", actor="system", issuer_id=issuer.id, metadata=out)
    db.commit()
    return out
