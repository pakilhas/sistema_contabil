"""configuracoes de envio automatico por contabilidade

Revision ID: 20261217_0004
Revises: 20261215_0003
Create Date: 2026-12-17 18:10:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261217_0004"
down_revision: Union[str, None] = "20261215_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("contabilidades", sa.Column("email_contato", sa.String(length=255), nullable=True))
    op.add_column(
        "contabilidades",
        sa.Column("envio_automatico", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "contabilidades",
        sa.Column("dias_antecedencia_envio", sa.SmallInteger(), nullable=False, server_default="2"),
    )
    op.add_column("contabilidades", sa.Column("mensagem_padrao", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("contabilidades", "mensagem_padrao")
    op.drop_column("contabilidades", "dias_antecedencia_envio")
    op.drop_column("contabilidades", "envio_automatico")
    op.drop_column("contabilidades", "email_contato")
