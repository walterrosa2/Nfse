"""scripts/conferir_migracao.py: a fotografia detecta qualquer diferença nos dados de negócio (CA02).

Inclui testes de mutação: cada alteração indevida precisa ser detectada, e o que é esperado (novos eventos de
auditoria, colunas novas da migração) não pode gerar falso alarme.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.audit import service as audit
from app.core.db import engine
from app.domain.enums import IssueStatus, PreIssueSource, PreIssueStatus
from app.domain.idempotency import build_dps_id
from app.models import Client, DpsSequence, IssuerCompany, NfseIssue, PreIssue, Recurrence, ServiceModel

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "conferir_migracao.py"


def _url() -> str:
    return engine.url.render_as_string(hide_password=False)


def _emitir(db, numero: int = 137, status=IssueStatus.EMITIDO) -> NfseIssue:
    c = db.query(Client).first()
    sm = db.query(ServiceModel).first()
    pi = PreIssue(
        issuer_id=c.issuer_id,
        client=c,
        service_model=sm,
        competence_month="2026-11",
        competence_date=date(2026, 11, 1),
        amount=Decimal("100.00") + numero,
        description="x",
        source=PreIssueSource.MANUAL,
        status=PreIssueStatus.EMITIDO,
        idempotency_key=f"k{numero}",
        validation_errors_json=[],
    )
    db.add(pi)
    db.flush()
    issue = NfseIssue(
        issuer_id=c.issuer_id,
        pre_issue_id=pi.id,
        dps_series="1",
        dps_number=numero,
        dps_id=build_dps_id("3170206", "10000001000190", "1", numero),
        environment="homologacao",
        status=status,
        access_key=(str(numero) * 50)[:50] if status == IssueStatus.EMITIDO else None,
        nfse_number=str(numero),
        rejection_details_json=[],
        attempts=1,
    )
    db.add(issue)
    db.commit()
    return issue


@pytest.fixture
def base(seeded):
    """Banco com a ENTHUS, duas notas e a sequência; devolve (db, módulo do script, fotografia 'antes')."""
    c = seeded.query(Client).first()
    _emitir(seeded, 137)
    _emitir(seeded, 138, IssueStatus.REJEITADO)
    seeded.add(DpsSequence(issuer_id=c.issuer_id, series="1", next_number=139))
    seeded.commit()
    mod = _load()
    return seeded, mod, mod.snapshot(_url())


def _load():
    spec = importlib.util.spec_from_file_location("conferir_migracao", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- sem alteração
def test_fotografia_identica_quando_nada_muda(base):
    db, mod, a = base
    assert mod.compare(a, mod.snapshot(_url(), against=a)) == []
    assert a["max_dps_number"] == 138 and a["issues_by_status"] == {"EMITIDO": 1, "REJEITADO": 1}
    assert any(k.endswith(":1") and v == 139 for k, v in a["sequences"].items())
    assert a["issuers"] == ["10000001000190"] and len(a["table_hashes"]) >= 10


def test_fotografia_nao_carrega_dados_pessoais(base):
    _, _, a = base
    texto = json.dumps(a)
    assert "ALFA" not in texto and "@" not in texto and "11000111000114" not in texto


def test_novos_eventos_de_auditoria_sao_esperados(base):
    db, mod, a = base
    audit.record(db, action="seed.reference", result="success", actor="system")
    db.commit()
    b = mod.snapshot(_url(), against=a)
    assert b["counts"]["audit_events"] == a["counts"]["audit_events"] + 1
    assert mod.compare(a, b) == []


def test_evento_de_auditoria_antigo_alterado_e_detectado(base):
    db, mod, a = base
    from app.models import AuditEvent

    ev = db.query(AuditEvent).first()
    ev.result = "adulterado"
    db.commit()
    assert any("auditoria" in d or "audit_events" in d for d in mod.compare(a, mod.snapshot(_url(), against=a)))


def test_depois_sem_against_e_recusado(base):
    db, mod, a = base
    audit.record(db, action="x", result="success", actor="system")
    db.commit()
    diffs = mod.compare(a, mod.snapshot(_url()))  # sem --against: o hash de auditoria não é comparável
    assert any("--against" in d for d in diffs)


# ---------------------------------------------------------------- mutações: TODAS precisam ser detectadas
def _m_status_entre_notas(db):
    emitida, rejeitada = db.query(NfseIssue).order_by(NfseIssue.id).all()
    emitida.status, rejeitada.status = IssueStatus.REJEITADO, IssueStatus.EMITIDO  # contagens por status iguais


def _m_valor_trocado(db):
    p1, p2 = db.query(PreIssue).order_by(PreIssue.id).all()
    p1.amount, p2.amount = p2.amount, p1.amount  # soma igual


MUTACOES = {
    "status trocado entre duas notas": _m_status_entre_notas,
    "valores trocados entre pré-emissões": _m_valor_trocado,
    "número da NFS-e": lambda db: setattr(db.query(NfseIssue).first(), "nfse_number", "999"),
    "ambiente da nota": lambda db: setattr(db.query(NfseIssue).first(), "environment", "producao"),
    "série da nota": lambda db: setattr(db.query(NfseIssue).first(), "dps_series", "2"),
    "e-mail do cliente": lambda db: setattr(db.query(Client).first(), "primary_email", "outro@x.test"),
    "nome do cliente": lambda db: setattr(db.query(Client).first(), "legal_name", "OUTRO NOME"),
    "cliente desativado": lambda db: setattr(db.query(Client).first(), "is_active", False),
    "valor da recorrência": lambda db: setattr(db.query(Recurrence).first(), "default_amount", Decimal("1.00")),
    "descrição do modelo": lambda db: setattr(db.query(ServiceModel).first(), "default_description", "outra"),
    "e-mail do emitente": lambda db: setattr(db.query(IssuerCompany).first(), "email", "novo@x.test"),
    "próximo número da DPS": lambda db: setattr(db.query(DpsSequence).first(), "next_number", 1),
    "descrição da pré-emissão": lambda db: setattr(db.query(PreIssue).first(), "description", "alterada"),
    "chave de acesso": lambda db: setattr(db.query(NfseIssue).first(), "access_key", "0" * 50),
}


@pytest.mark.parametrize("mutacao", list(MUTACOES))
def test_toda_alteracao_indevida_e_detectada(base, mutacao):
    db, mod, a = base
    MUTACOES[mutacao](db)
    db.commit()
    assert mod.compare(a, mod.snapshot(_url(), against=a)), f"não detectou: {mutacao}"


def test_registro_removido_ou_acrescentado_e_detectado(base):
    db, mod, a = base
    db.delete(db.query(NfseIssue).filter_by(status=IssueStatus.REJEITADO).one().pre_issue.issue)
    db.commit()
    assert mod.compare(a, mod.snapshot(_url(), against=a))


# ---------------------------------------------------------------- distribuição por emitente
def test_escopo_por_emitente_quando_o_antes_nao_tinha_emitente_nas_tabelas(base):
    """Fotografia 'antes' no esquema 0003 (sem issuer_scope): tudo deve estar sob o único emitente."""
    db, mod, a = base
    antes_0003 = {k: v for k, v in a.items() if k != "issuer_scope"}
    assert mod.compare(antes_0003, mod.snapshot(_url(), against=a)) == []
    # mover um cliente para outro emitente é detectado pela distribuição e pelo conteúdo/contagem de issuers
    outro = IssuerCompany(
        legal_name="OUTRA",
        cnpj="11222333000181",
        city="X",
        uf="MG",
        ibge_code="3170206",
        simples_option="2",
        dps_series="1",
        environment="homologacao",
        is_default=False,
        is_active=True,
    )
    db.add(outro)
    db.flush()
    db.query(Client).first().issuer_id = outro.id
    db.commit()
    diffs = mod.compare(antes_0003, mod.snapshot(_url(), against=a))
    assert any("emitente" in d for d in diffs)


def test_cli_snapshot_against_e_compare_com_codigo_de_saida(base, tmp_path):
    db, mod, _ = base
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    assert mod.main(["snapshot", "--database-url", _url(), "--out", str(a)]) == 0
    audit.record(db, action="seed.reference", result="success", actor="system")
    db.commit()
    assert mod.main(["snapshot", "--database-url", _url(), "--out", str(b), "--against", str(a)]) == 0
    assert mod.main(["compare", str(a), str(b)]) == 0
    db.query(DpsSequence).first().next_number = 999
    db.commit()
    mod.main(["snapshot", "--database-url", _url(), "--out", str(b), "--against", str(a)])
    assert mod.main(["compare", str(a), str(b)]) == 1
