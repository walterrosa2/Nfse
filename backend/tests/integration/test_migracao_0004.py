"""Migração 0004 (multi-emitente) sobre um banco 0003 POPULADO com dados da ENTHUS (CA02, CA06, EC11).

Roda em SQLite por padrão. Para rodar também no PostgreSQL (recomendado antes de cada release):
  MIGRATION_TEST_DATABASE_URL=postgresql+psycopg://usuario:senha@host:porta/banco_descartavel pytest tests/integration/test_migracao_0004.py
O banco indicado é ZERADO (DROP SCHEMA public CASCADE) a cada teste: use somente um banco descartável.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

BACKEND = Path(__file__).resolve().parents[2]
SCRIPT = BACKEND.parent / "scripts" / "conferir_migracao.py"
TS = "'2026-11-01 10:00:00'"
CNPJ_ENTHUS = "10000001000190"


@pytest.fixture(scope="module")
def conferir():
    spec = importlib.util.spec_from_file_location("conferir_migracao", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def url(tmp_path) -> str:
    pg = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    if pg:
        eng = create_engine(pg)
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE"))
            c.execute(text("CREATE SCHEMA public"))
        eng.dispose()
        return pg
    return f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"


def alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": url}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, check=False
    )


def run_sql(url: str, *statements: str) -> None:
    eng = create_engine(url)
    with eng.begin() as conn:
        for s in statements:
            conn.execute(text(s))
    eng.dispose()


def seed_enthus_0003(url: str) -> None:
    """Dados no formato do esquema 0003 (versão em produção)."""
    run_sql(
        url,
        f"""INSERT INTO issuer_company (id, legal_name, cnpj, city, uf, ibge_code, simples_option, tax_regime,
            special_tax_regime, dps_series, environment, issqn_sn_rate_percent, created_at, updated_at)
            VALUES (1, 'ENTHUS CONSULTORIA LTDA', '{CNPJ_ENTHUS}', 'Uberlândia', 'MG', '3170206', '3', '1', '0', '1',
            'producao', 3.06, {TS}, {TS})""",
        f"""INSERT INTO clients (id, legal_name, tax_id, tax_id_type, extra_emails_json, registration_status,
            missing_fields_json, is_active, created_at, updated_at) VALUES
            (1, 'CLIENTE A', '11000111000114', 'CNPJ', '[]', 'COMPLETO', '[]', TRUE, {TS}, {TS}),
            (2, 'CLIENTE B', '12000222000193', 'CNPJ', '[]', 'COMPLETO', '[]', TRUE, {TS}, {TS})""",
        f"""INSERT INTO service_models (id, name, national_tax_code, default_description, issqn_tax_type,
            issqn_withholding_type, is_active, created_at, updated_at)
            VALUES (1, 'Treinamento', '080201', 'Treinamento', '1', '1', TRUE, {TS}, {TS})""",
        f"""INSERT INTO recurrences (id, client_id, service_model_id, frequency, default_amount, start_date,
            is_active, created_at, updated_at) VALUES (1, 1, 1, 'MENSAL', 17000.00, '2026-10-01', TRUE, {TS}, {TS})""",
        f"""INSERT INTO pre_issues (id, recurrence_id, client_id, service_model_id, competence_month, competence_date,
            amount, description, source, status, idempotency_key, validation_errors_json, created_at, updated_at)
            VALUES (1, 1, 1, 1, '2026-10', '2026-10-01', 17000.00, 'x', 'RECORRENCIA', 'EMITIDO', 'k1', '[]', {TS}, {TS}),
                   (2, NULL, 2, 1, '2026-11', '2026-11-01', 850.50, 'y', 'MANUAL', 'EMITINDO', 'k2', '[]', {TS}, {TS})""",
        f"""INSERT INTO nfse_issues (id, pre_issue_id, dps_series, dps_number, dps_id, environment, access_key, status,
            rejection_details_json, attempts, created_at, updated_at) VALUES
            (1, 1, '1', 137, 'DPS31702062100000010001900000100000000000137', 'producao', 'CHAVE137', 'EMITIDO', '[]', 1,
             {TS}, {TS}),
            (2, 2, '1', 138, 'DPS31702062100000010001900000100000000000138', 'producao', NULL, 'PENDENTE_CONCILIACAO',
             '[]', 1, {TS}, {TS})""",
        "INSERT INTO dps_sequences (series, next_number) VALUES ('1', 139)",
        f"""INSERT INTO audit_events (id, actor, correlation_id, event_type, result, metadata_json, created_at)
            VALUES (1, 'sistema', 'c1', 'issue.send', 'success', '{{}}', {TS})""",
    )


def test_upgrade_preserva_todos_os_dados_da_enthus(url, conferir, tmp_path):
    assert alembic(url, "upgrade", "0003").returncode == 0
    seed_enthus_0003(url)
    antes = conferir.snapshot(url)
    assert antes["alembic_version"] == "0003" and antes["sequences"] == {f"{CNPJ_ENTHUS}:1": 139}

    r = alembic(url, "upgrade", "head")
    assert r.returncode == 0, r.stderr
    depois = conferir.snapshot(url)
    assert conferir.compare(antes, depois) == [], conferir.compare(antes, depois)
    assert depois["alembic_version"] == "0004"
    # tudo pertence à ENTHUS, e a numeração continua em 139
    for tabela in ("clients", "service_models", "recurrences", "pre_issues", "nfse_issues", "dps_sequences"):
        assert depois["issuer_scope"][tabela] == {CNPJ_ENTHUS: antes["counts"][tabela]}, tabela
    assert depois["sequences"] == {f"{CNPJ_ENTHUS}:1": 139}

    eng = create_engine(url)
    with eng.connect() as c:
        row = c.execute(
            text("SELECT is_default, is_active, email_auto_enabled, display_name FROM issuer_company")
        ).one()
    eng.dispose()
    assert tuple(row)[:3] == (True, True, True) or tuple(row)[:3] == (1, 1, 1)
    assert row[3] is None

    # reexecutar não muda nada (EC11)
    assert alembic(url, "upgrade", "head").returncode == 0
    assert conferir.compare(antes, conferir.snapshot(url)) == []


def test_downgrade_devolve_o_esquema_0003_sem_perder_dados(url, conferir):
    assert alembic(url, "upgrade", "0003").returncode == 0
    seed_enthus_0003(url)
    antes = conferir.snapshot(url)
    assert alembic(url, "upgrade", "head").returncode == 0
    r = alembic(url, "downgrade", "0003")
    assert r.returncode == 0, r.stderr
    volta = conferir.snapshot(url)
    assert conferir.compare(antes, volta) == [], conferir.compare(antes, volta)
    assert volta["alembic_version"] == "0003"
    eng = create_engine(url)
    cols = {c["name"] for c in inspect(eng).get_columns("clients")}
    seq_cols = {c["name"] for c in inspect(eng).get_columns("dps_sequences")}
    eng.dispose()
    assert "issuer_id" not in cols and seq_cols == {"series", "next_number"}
    # e sobe de novo, ainda idêntico
    assert alembic(url, "upgrade", "head").returncode == 0
    assert conferir.compare(antes, conferir.snapshot(url)) == []


def test_aborta_sem_alterar_nada_com_dois_emitentes(url, conferir):
    assert alembic(url, "upgrade", "0003").returncode == 0
    seed_enthus_0003(url)
    run_sql(
        url,
        f"""INSERT INTO issuer_company (id, legal_name, cnpj, city, uf, ibge_code, simples_option, special_tax_regime,
            dps_series, environment, created_at, updated_at)
            VALUES (2, 'OUTRA', '11222333000181', 'Uberlândia', 'MG', '3170206', '2', '0', '1', 'producao', {TS}, {TS})""",
    )
    antes = conferir.snapshot(url)
    r = alembic(url, "upgrade", "head")
    assert r.returncode != 0 and "mais de um emitente" in r.stderr
    depois = conferir.snapshot(url)
    assert depois["alembic_version"] == "0003"
    assert conferir.compare(antes, depois) == []
    eng = create_engine(url)
    assert "issuer_id" not in {c["name"] for c in inspect(eng).get_columns("clients")}
    assert "is_default" not in {c["name"] for c in inspect(eng).get_columns("issuer_company")}
    eng.dispose()


def test_aborta_com_dados_e_sem_emitente(url):
    assert alembic(url, "upgrade", "0003").returncode == 0
    run_sql(
        url,
        f"""INSERT INTO clients (id, legal_name, tax_id, tax_id_type, extra_emails_json, registration_status,
            missing_fields_json, is_active, created_at, updated_at)
            VALUES (1, 'ORFAO', '11000111000114', 'CNPJ', '[]', 'COMPLETO', '[]', TRUE, {TS}, {TS})""",
    )
    r = alembic(url, "upgrade", "head")
    assert r.returncode != 0 and "nenhum emitente" in r.stderr


def test_downgrade_recusa_com_dois_emitentes(url):
    assert alembic(url, "upgrade", "0003").returncode == 0
    seed_enthus_0003(url)
    assert alembic(url, "upgrade", "head").returncode == 0
    run_sql(
        url,
        f"""INSERT INTO issuer_company (id, legal_name, cnpj, city, uf, ibge_code, simples_option, special_tax_regime,
            dps_series, environment, is_default, is_active, email_auto_enabled, created_at, updated_at)
            VALUES (2, 'OUTRA', '11222333000181', 'Uberlândia', 'MG', '3170206', '2', '0', '1', 'producao',
            FALSE, TRUE, FALSE, {TS}, {TS})""",
    )
    r = alembic(url, "downgrade", "0003")
    assert r.returncode != 0 and "mais de um emitente" in r.stderr


def test_unicidades_por_emitente_depois_da_migracao(url):
    assert alembic(url, "upgrade", "0003").returncode == 0
    seed_enthus_0003(url)
    assert alembic(url, "upgrade", "head").returncode == 0
    run_sql(
        url,
        f"""INSERT INTO issuer_company (id, legal_name, cnpj, city, uf, ibge_code, simples_option, special_tax_regime,
            dps_series, environment, is_default, is_active, email_auto_enabled, created_at, updated_at)
            VALUES (2, 'OUTRA', '11222333000181', 'Uberlândia', 'MG', '3170206', '2', '0', '1', 'producao',
            FALSE, TRUE, FALSE, {TS}, {TS})""",
    )
    cliente = (
        "INSERT INTO clients (id, issuer_id, legal_name, tax_id, tax_id_type, extra_emails_json, "
        "registration_status, missing_fields_json, is_active, created_at, updated_at) VALUES "
        f"({{n}}, {{i}}, 'MESMO TOMADOR', '11000111000114', 'CNPJ', '[]', 'COMPLETO', '[]', TRUE, {TS}, {TS})"
    )
    run_sql(url, cliente.format(n=10, i=2))  # mesmo CNPJ de tomador em outro emitente: permitido
    with pytest.raises(IntegrityError):
        run_sql(url, cliente.format(n=11, i=1))  # repetido no mesmo emitente: recusado
    # mesma série em dois emitentes: permitido; repetida no mesmo emitente: recusada
    run_sql(url, "INSERT INTO dps_sequences (issuer_id, series, next_number) VALUES (2, '1', 1)")
    with pytest.raises(IntegrityError):
        run_sql(url, "INSERT INTO dps_sequences (issuer_id, series, next_number) VALUES (2, '1', 5)")
    # no máximo um emitente padrão
    with pytest.raises(IntegrityError):
        run_sql(url, "UPDATE issuer_company SET is_default = TRUE WHERE id = 2")
