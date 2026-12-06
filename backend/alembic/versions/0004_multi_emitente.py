"""multi-emitente (v0.4.0)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-18 12:00:00

Migração ADITIVA e reversível que prepara o banco para mais de um emitente SEM alterar nenhum dado existente:

- issuer_company: is_default, is_active, display_name, email_from_name, email_reply_to, email_auto_enabled.
  O emitente existente (ENTHUS) vira o padrão, ativo e com envio automático LIGADO (comportamento de hoje).
- issuer_id (FK) em clients, service_models, recurrences, pre_issues, nfse_issues e dps_sequences, preenchido com
  o emitente existente; em audit_events a coluna é opcional (eventos antigos ficam sem emitente).
- Unicidades por emitente: clients(issuer_id, tax_id), service_models(issuer_id, name),
  nfse_issues(issuer_id, dps_series, dps_number); PK de dps_sequences = (issuer_id, series).
  O next_number da sequência existente é preservado.

Segurança: aborta (sem alterar nada, pois o PostgreSQL executa o DDL em transação) se houver mais de um emitente,
ou nenhum emitente com dados de negócio, em vez de adivinhar a quem pertencem os dados. Confere, ao final do
backfill, que não restou linha sem emitente.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCOPED = ("clients", "service_models", "recurrences", "pre_issues", "nfse_issues")
ALL_WITH_DATA = (*SCOPED, "dps_sequences")
# nome do UNIQUE antigo -> (colunas antigas, nome novo, colunas novas)
UNIQUES = {
    "clients": (["tax_id"], "uq_clients_issuer_tax_id", ["issuer_id", "tax_id"]),
    "service_models": (["name"], "uq_service_models_issuer_name", ["issuer_id", "name"]),
    "nfse_issues": (
        ["dps_series", "dps_number"],
        "uq_issue_issuer_series_number",
        ["issuer_id", "dps_series", "dps_number"],
    ),
}
NAMING = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _issuer_ids(bind) -> list[int]:
    return [r[0] for r in bind.execute(sa.text("SELECT id FROM issuer_company ORDER BY id")).fetchall()]


def _count(bind, table: str) -> int:
    return bind.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar() or 0  # noqa: S608 - constantes do módulo


def _find_unique(insp, table: str, cols: list[str]):
    for u in insp.get_unique_constraints(table):
        if list(u["column_names"]) == cols:
            return u
    return None


def upgrade() -> None:
    bind = op.get_bind()
    issuers = _issuer_ids(bind)
    rows = sum(_count(bind, t) for t in ALL_WITH_DATA)
    if len(issuers) > 1:
        raise RuntimeError(
            "Migração 0004 abortada: há mais de um emitente cadastrado e não é possível saber a quem pertencem "
            "os dados existentes. Nada foi alterado."
        )
    if not issuers and rows:
        raise RuntimeError("Migração 0004 abortada: há dados de negócio, mas nenhum emitente cadastrado.")
    issuer_id = issuers[0] if issuers else None
    insp = sa.inspect(bind)
    if bind.dialect.name == "postgresql":
        # Falha rápido e limpo (rollback completo) se uma sessão externa segurar lock, em vez de esperar sem limite.
        op.execute("SET LOCAL lock_timeout = '30s'")

    # 1) emitente
    with op.batch_alter_table("issuer_company", schema=None) as batch_op:
        batch_op.add_column(sa.Column("is_default", sa.Boolean(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("is_active", sa.Boolean(), server_default="1", nullable=False))
        batch_op.add_column(sa.Column("display_name", sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column("email_from_name", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("email_reply_to", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("email_auto_enabled", sa.Boolean(), server_default="0", nullable=False))
    if issuer_id is not None:
        bind.execute(
            sa.text("UPDATE issuer_company SET is_default = :t, is_active = :t, email_auto_enabled = :t").bindparams(
                t=True
            )
        )
    op.create_index(
        "uq_issuer_single_default",
        "issuer_company",
        ["is_default"],
        unique=True,
        sqlite_where=sa.text("is_default = 1"),
        postgresql_where=sa.text("is_default"),
    )

    # 2) coluna issuer_id (anulável) + backfill com o emitente existente
    for t in SCOPED:
        with op.batch_alter_table(t, schema=None) as batch_op:
            batch_op.add_column(sa.Column("issuer_id", sa.Integer(), nullable=True))
        if issuer_id is not None:
            bind.execute(sa.text(f"UPDATE {t} SET issuer_id = :i").bindparams(i=issuer_id))  # noqa: S608
    for t in SCOPED:
        nulls = bind.execute(sa.text(f"SELECT COUNT(*) FROM {t} WHERE issuer_id IS NULL")).scalar()  # noqa: S608
        if nulls:
            raise RuntimeError(f"Migração 0004 abortada: {nulls} linha(s) de {t} sem emitente após o backfill.")

    # 3) NOT NULL + FK + índice + unicidade por emitente
    for t in SCOPED:
        old = _find_unique(insp, t, UNIQUES[t][0]) if t in UNIQUES else None
        if t in UNIQUES and old is None:
            raise RuntimeError(
                f"Migração 0004 abortada: unicidade original de {t}({', '.join(UNIQUES[t][0])}) não encontrada; "
                "o esquema do banco difere do esperado. Nada foi alterado."
            )
        with op.batch_alter_table(t, schema=None, naming_convention=NAMING) as batch_op:
            if t in UNIQUES:
                old_cols, new_name, new_cols = UNIQUES[t]
                old_name = (old or {}).get("name") or f"uq_{t}_{old_cols[0]}"
                if old is not None:
                    batch_op.drop_constraint(old_name, type_="unique")
                batch_op.create_unique_constraint(new_name, new_cols)
            batch_op.alter_column("issuer_id", existing_type=sa.Integer(), nullable=False)
            batch_op.create_foreign_key(f"fk_{t}_issuer_id", "issuer_company", ["issuer_id"], ["id"])
            batch_op.create_index(f"ix_{t}_issuer_id", ["issuer_id"], unique=False)

    # 4) numeração: PK (issuer_id, series), preservando next_number
    if _is_sqlite():
        op.rename_table("dps_sequences", "_dps_sequences_old")
        op.create_table(
            "dps_sequences",
            sa.Column("issuer_id", sa.Integer(), sa.ForeignKey("issuer_company.id"), nullable=False),
            sa.Column("series", sa.String(length=5), nullable=False),
            sa.Column("next_number", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("issuer_id", "series"),
        )
        if issuer_id is not None:
            bind.execute(
                sa.text(
                    "INSERT INTO dps_sequences (issuer_id, series, next_number) "
                    "SELECT :i, series, next_number FROM _dps_sequences_old"
                ).bindparams(i=issuer_id)
            )
        op.drop_table("_dps_sequences_old")
    else:
        pk_name = insp.get_pk_constraint("dps_sequences")["name"] or "dps_sequences_pkey"
        op.add_column("dps_sequences", sa.Column("issuer_id", sa.Integer(), nullable=True))
        if issuer_id is not None:
            bind.execute(sa.text("UPDATE dps_sequences SET issuer_id = :i").bindparams(i=issuer_id))
        op.alter_column("dps_sequences", "issuer_id", existing_type=sa.Integer(), nullable=False)
        op.create_foreign_key("fk_dps_sequences_issuer_id", "dps_sequences", "issuer_company", ["issuer_id"], ["id"])
        op.drop_constraint(pk_name, "dps_sequences", type_="primary")
        op.create_primary_key("dps_sequences_pkey", "dps_sequences", ["issuer_id", "series"])

    # 5) auditoria: emitente opcional
    with op.batch_alter_table("audit_events", schema=None) as batch_op:
        batch_op.add_column(sa.Column("issuer_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_audit_events_issuer_id", "issuer_company", ["issuer_id"], ["id"])
        batch_op.create_index("ix_audit_events_issuer_id", ["issuer_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    if len(_issuer_ids(bind)) > 1:
        raise RuntimeError(
            "Downgrade 0004 abortado: há mais de um emitente; voltar ao esquema anterior misturaria os dados. "
            "Restaure o backup anterior à migração."
        )

    with op.batch_alter_table("audit_events", schema=None) as batch_op:
        batch_op.drop_index("ix_audit_events_issuer_id")
        batch_op.drop_constraint("fk_audit_events_issuer_id", type_="foreignkey")
        batch_op.drop_column("issuer_id")

    if _is_sqlite():
        op.rename_table("dps_sequences", "_dps_sequences_new")
        op.create_table(
            "dps_sequences",
            sa.Column("series", sa.String(length=5), nullable=False),
            sa.Column("next_number", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("series"),
        )
        bind.execute(
            sa.text(
                "INSERT INTO dps_sequences (series, next_number) SELECT series, next_number FROM _dps_sequences_new"
            )
        )
        op.drop_table("_dps_sequences_new")
    else:
        op.drop_constraint("dps_sequences_pkey", "dps_sequences", type_="primary")
        op.drop_constraint("fk_dps_sequences_issuer_id", "dps_sequences", type_="foreignkey")
        op.drop_column("dps_sequences", "issuer_id")
        op.create_primary_key("dps_sequences_pkey", "dps_sequences", ["series"])

    for t in reversed(SCOPED):
        with op.batch_alter_table(t, schema=None) as batch_op:
            batch_op.drop_index(f"ix_{t}_issuer_id")
            batch_op.drop_constraint(f"fk_{t}_issuer_id", type_="foreignkey")
            if t in UNIQUES:
                old_cols, new_name, _ = UNIQUES[t]
                batch_op.drop_constraint(new_name, type_="unique")
                batch_op.create_unique_constraint(
                    "uq_issue_dps_series_number" if t == "nfse_issues" else f"uq_{t}_{old_cols[0]}", old_cols
                )
            batch_op.drop_column("issuer_id")

    op.drop_index("uq_issuer_single_default", table_name="issuer_company")
    with op.batch_alter_table("issuer_company", schema=None) as batch_op:
        batch_op.drop_column("email_auto_enabled")
        batch_op.drop_column("email_reply_to")
        batch_op.drop_column("email_from_name")
        batch_op.drop_column("display_name")
        batch_op.drop_column("is_active")
        batch_op.drop_column("is_default")
