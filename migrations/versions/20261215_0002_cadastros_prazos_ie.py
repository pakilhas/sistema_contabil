"""cadastros base, inscricao estadual, prazos e obrigacoes desativadas

Revision ID: 20261215_0002
Revises: 20261211_0001
Create Date: 2026-12-15 07:35:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261215_0002"
down_revision: Union[str, None] = "20261211_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    op.create_table(
        "contabilidades",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(length=150), nullable=False),
        sa.Column("cnpj", sa.String(length=18), nullable=True),
        sa.Column("responsavel", sa.String(length=150), nullable=True),
        sa.Column("observacoes", sa.Text(), nullable=True),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nome"),
    )
    op.create_index(op.f("ix_contabilidades_nome"), "contabilidades", ["nome"], unique=True)

    op.create_table(
        "responsaveis_operacionais",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(length=150), nullable=False),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nome"),
    )
    op.create_index(
        op.f("ix_responsaveis_operacionais_nome"),
        "responsaveis_operacionais",
        ["nome"],
        unique=True,
    )

    op.add_column("usuarios", sa.Column("responsavel_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_usuarios_responsavel",
        "usuarios",
        "responsaveis_operacionais",
        ["responsavel_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("empresas", sa.Column("inscricao_estadual", sa.String(length=50), nullable=True))
    op.add_column("empresas", sa.Column("contabilidade_id", sa.Uuid(), nullable=True))
    op.add_column("empresas", sa.Column("responsavel_id", sa.Uuid(), nullable=True))
    op.add_column(
        "empresas",
        sa.Column("obrigacoes_desativadas", json_type, nullable=False, server_default="[]"),
    )
    op.create_index(op.f("ix_empresas_contabilidade_id"), "empresas", ["contabilidade_id"], unique=False)
    op.create_index(op.f("ix_empresas_responsavel_id"), "empresas", ["responsavel_id"], unique=False)
    op.create_foreign_key(
        "fk_empresas_contabilidade",
        "empresas",
        "contabilidades",
        ["contabilidade_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_empresas_responsavel",
        "empresas",
        "responsaveis_operacionais",
        ["responsavel_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("regimes_campos", sa.Column("dia_vencimento_legal", sa.SmallInteger(), nullable=True))
    op.add_column("regimes_campos", sa.Column("prazo_legal_texto", sa.String(length=100), nullable=True))
    op.add_column(
        "regimes_campos",
        sa.Column("antecedencia_dias", sa.SmallInteger(), nullable=False, server_default="5"),
    )


def downgrade() -> None:
    op.drop_column("regimes_campos", "antecedencia_dias")
    op.drop_column("regimes_campos", "prazo_legal_texto")
    op.drop_column("regimes_campos", "dia_vencimento_legal")

    op.drop_constraint("fk_empresas_responsavel", "empresas", type_="foreignkey")
    op.drop_constraint("fk_empresas_contabilidade", "empresas", type_="foreignkey")
    op.drop_index(op.f("ix_empresas_responsavel_id"), table_name="empresas")
    op.drop_index(op.f("ix_empresas_contabilidade_id"), table_name="empresas")
    op.drop_column("empresas", "obrigacoes_desativadas")
    op.drop_column("empresas", "responsavel_id")
    op.drop_column("empresas", "contabilidade_id")
    op.drop_column("empresas", "inscricao_estadual")

    op.drop_constraint("fk_usuarios_responsavel", "usuarios", type_="foreignkey")
    op.drop_column("usuarios", "responsavel_id")

    op.drop_index(op.f("ix_responsaveis_operacionais_nome"), table_name="responsaveis_operacionais")
    op.drop_table("responsaveis_operacionais")
    op.drop_index(op.f("ix_contabilidades_nome"), table_name="contabilidades")
    op.drop_table("contabilidades")
