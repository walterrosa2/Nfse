"""Teste de caracterização da DPS da ENTHUS (v0.4.0, CA01).

Os XMLs em tests/fixtures/golden/ foram gravados na v0.3.0 (versão em produção). A DPS gerada para a ENTHUS
precisa continuar IDÊNTICA byte a byte, aconteça o que acontecer com o multi-emitente. Se este teste falhar,
a mudança alterou a nota da ENTHUS: pare e investigue, não regrave o arquivo.

Para gravar a referência (somente na linha de base): GOLDEN_WRITE=1 pytest tests/unit/test_dps_golden.py
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.domain.enums import PreIssueSource, PreIssueStatus, TaxIdType
from app.models import Client, IssuerCompany, PreIssue, ServiceModel
from app.services import client_service, dps_factory
from app.services.dps_xml_service import build_dps_xml
from app.services.xsd_validation_service import validate_xml

GOLDEN_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "golden"
BRT = timezone(timedelta(hours=-3))
DH_EMI = datetime(2026, 11, 9, 10, 30, 0, tzinfo=BRT)
LONG_DESC = ("Consultoria & treinamento <IA> – ação “especial” 100% à vista. " * 30)[:1900]


def _pre_issue(db, client: Client, amount: str, description: str) -> PreIssue:
    sm = db.scalars(select(ServiceModel).order_by(ServiceModel.id)).first()
    return PreIssue(
        issuer_id=client.issuer_id,
        client=client,
        service_model=sm,
        competence_month="2026-11",
        competence_date=date(2026, 11, 1),
        amount=Decimal(amount),
        description=description,
        source=PreIssueSource.MANUAL,
        status=PreIssueStatus.VALIDADO,
        idempotency_key="golden",
        validation_errors_json=[],
    )


def _client(db, tax_id: str, tipo: TaxIdType, name: str, *, withheld: bool = False) -> Client:
    c = Client(
        issuer_id=db.scalars(select(IssuerCompany)).first().id,
        legal_name=name,
        tax_id=tax_id,
        tax_id_type=tipo,
        primary_email="tomador@teste.test",
        ibge_code="3170206",
        city="Uberlândia",
        uf="MG",
        zip_code="38400058",
        street="RUA TESTE",
        number="100",
        district="CENTRO",
        extra_emails_json=[],
        is_active=True,
        issqn_withheld=withheld,
    )
    client_service.refresh_client_status(c)
    db.add(c)
    db.flush()
    return c


def _scenarios(db):
    alfa = db.scalars(select(Client).where(Client.tax_id == "11000111000114")).one()
    return {
        "cnpj_sem_retencao": (_pre_issue(db, alfa, "17000.00", "Treinamento e implantação de IA - novembro"), 137),
        "cnpj_iss_retido": (
            _pre_issue(
                db,
                _client(db, "18000888000128", TaxIdType.CNPJ, "EMPRESA TETA ALIMENTOS LTDA", withheld=True),
                "2500.00",
                "Consultoria de gestão",
            ),
            138,
        ),
        "tomador_cpf": (
            _pre_issue(db, _client(db, "52998224725", TaxIdType.CPF, "FULANO DE TAL"), "850.50", "Mentoria individual"),
            139,
        ),
        "descricao_longa": (_pre_issue(db, alfa, "3000.00", LONG_DESC), 140),
    }


@pytest.mark.parametrize("name", ["cnpj_sem_retencao", "cnpj_iss_retido", "tomador_cpf", "descricao_longa"])
def test_dps_da_enthus_identica_a_v030(seeded, settings, name):
    db = seeded
    issuer = db.scalars(select(IssuerCompany)).first()
    issuer.issqn_sn_rate_percent = Decimal("3.06")
    issuer.municipal_registration = None
    db.flush()
    pi, number = _scenarios(db)[name]
    assert dps_factory.business_errors(pi, issuer, today=date(2026, 11, 9)) == []
    data = dps_factory.build_dps_data(pi, issuer, settings, series=issuer.dps_series, number=number, dh_emi=DH_EMI)
    xml = build_dps_xml(data)
    assert validate_xml(xml) == []

    path = GOLDEN_DIR / f"{name}.xml"
    if os.environ.get("GOLDEN_WRITE") == "1":
        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        path.write_bytes(xml)
    assert path.is_file(), f"Referência ausente: {path.name} (grave na linha de base com GOLDEN_WRITE=1)"
    assert xml == path.read_bytes(), f"A DPS '{name}' da ENTHUS mudou em relação à v0.3.0."
