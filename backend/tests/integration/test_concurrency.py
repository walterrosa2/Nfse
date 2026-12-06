"""T07.01 — lock/transação: emissões concorrentes da mesma pré-emissão geram UM único envio.

Executado apenas com PostgreSQL (SELECT ... FOR UPDATE); SQLite serializa escritas por arquivo.
"""

import threading
from datetime import date

import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.integrations.sefin.mock import get_mock_provider
from app.models import PreIssue
from app.services import issuer_service, preissue_service
from app.services.issue_service import IssueService

pytestmark = pytest.mark.skipif(
    not get_settings().database_url.startswith("postgresql"), reason="requer PostgreSQL (TEST_DATABASE_URL)"
)


def test_emissao_concorrente_envia_uma_vez(seeded):
    comp = date.today().strftime("%Y-%m")
    preissue_service.generate(seeded, issuer_service.default(seeded), comp)
    pi = seeded.query(PreIssue).first()
    preissue_service.validate(seeded, pi, None)
    results, barrier = [], threading.Barrier(4)

    def worker():
        db = SessionLocal()
        try:
            barrier.wait()
            results.extend(r.ok for r in IssueService(db).issue_many([pi.id], None))
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert results.count(True) == 1
    assert len(get_mock_provider().calls) == 1
    seeded.expire_all()
    assert seeded.get(PreIssue, pi.id).status.value == "EMITIDO"


def test_emissoes_concorrentes_de_dois_emitentes_numeram_separadamente(seeded):
    """CA12: emitir pela empresa B em paralelo não altera nem trava a numeração da ENTHUS."""
    from decimal import Decimal

    from app.domain.enums import TaxIdType
    from app.models import Client, DpsSequence, NfseIssue, Recurrence, ServiceModel
    from app.services import client_service

    comp = date.today().strftime("%Y-%m")
    a = issuer_service.default(seeded)
    b = issuer_service.create(
        seeded,
        {
            "legal_name": "EMPRESA B LTDA",
            "cnpj": "11222333000181",
            "city": "Uberlândia",
            "uf": "MG",
            "ibge_code": "3170206",
            "simples_option": "3",
            "tax_regime": "1",
            "special_tax_regime": "0",
            "total_tax_sn_percent": Decimal("6.00"),
            "dps_series": "1",
        },
        None,
    )
    cli = Client(
        issuer_id=b.id,
        legal_name="TOMADOR B",
        tax_id="11000111000114",
        tax_id_type=TaxIdType.CNPJ,
        primary_email="t@b.test",
        ibge_code="3170206",
        city="Uberlândia",
        uf="MG",
        zip_code="38400000",
        street="RUA",
        number="1",
        district="CENTRO",
        extra_emails_json=[],
        is_active=True,
    )
    client_service.refresh_client_status(cli)
    sm = ServiceModel(
        issuer_id=b.id, name="Serv B", national_tax_code="170101", default_description="x", issqn_tax_type="1"
    )
    seeded.add_all([cli, sm])
    seeded.flush()
    seeded.add(
        Recurrence(
            issuer_id=b.id,
            client_id=cli.id,
            service_model_id=sm.id,
            default_amount=Decimal("100.00"),
            start_date=date(2026, 1, 1),
        )
    )
    seeded.commit()
    preissue_service.generate(seeded, a, comp)
    preissue_service.generate(seeded, b, comp)
    ids_a = [p.id for p in seeded.query(PreIssue).filter_by(issuer_id=a.id)]
    ids_b = [p.id for p in seeded.query(PreIssue).filter_by(issuer_id=b.id)]
    for pid in ids_a + ids_b:
        preissue_service.validate(seeded, seeded.get(PreIssue, pid), None)

    results, barrier = [], threading.Barrier(len(ids_a) + len(ids_b))

    def worker(pid, issuer_id):
        db = SessionLocal()
        try:
            barrier.wait()
            issuer = db.get(type(a), issuer_id)
            results.extend(IssueService(db).issue_many([pid], None, issuer=issuer))
        finally:
            db.close()

    threads = [threading.Thread(target=worker, args=(p, a.id)) for p in ids_a]
    threads += [threading.Thread(target=worker, args=(p, b.id)) for p in ids_b]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=90)

    assert [r.message for r in results if not r.ok] == []
    assert len(results) == len(ids_a) + len(ids_b)
    seeded.expire_all()
    nums_a = sorted(i.dps_number for i in seeded.query(NfseIssue).filter_by(issuer_id=a.id))
    nums_b = sorted(i.dps_number for i in seeded.query(NfseIssue).filter_by(issuer_id=b.id))
    assert nums_a == list(range(1, len(ids_a) + 1))  # sem repetir nem pular
    assert nums_b == [1]
    assert seeded.get(DpsSequence, (a.id, "1")).next_number == len(ids_a) + 1
    assert seeded.get(DpsSequence, (b.id, "1")).next_number == 2
