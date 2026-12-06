"""retenção do ISS pelo tomador

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-09 11:00:00

- clients.issqn_withheld: o cliente (tomador) retém o ISS -> tpRetISSQN=2.
- issuer_company.issqn_sn_rate_percent: alíquota do ISS no Simples Nacional, enviada em pAliq
  quando há retenção (Anexo I v1.01, E0621/E0595).
"""

from alembic import op
import sqlalchemy as sa


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("clients", schema=None) as batch_op:
        batch_op.add_column(sa.Column("issqn_withheld", sa.Boolean(), server_default="0", nullable=False))

    with op.batch_alter_table("issuer_company", schema=None) as batch_op:
        batch_op.add_column(sa.Column("issqn_sn_rate_percent", sa.Numeric(precision=3, scale=2), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("issuer_company", schema=None) as batch_op:
        batch_op.drop_column("issqn_sn_rate_percent")

    with op.batch_alter_table("clients", schema=None) as batch_op:
        batch_op.drop_column("issqn_withheld")
