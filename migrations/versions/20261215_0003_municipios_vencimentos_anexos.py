"""municipios, regras de vencimentos e anexos automaticos

Revision ID: 20261215_0003
Revises: 20261215_0002
Create Date: 2026-12-15 10:55:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261215_0003"
down_revision: Union[str, None] = "20261215_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    op.create_table(
        "municipios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(length=150), nullable=False),
        sa.Column("uf", sa.String(length=2), nullable=True),
        sa.Column("dia_vencimento_iss", sa.SmallInteger(), nullable=False, server_default="15"),
        sa.Column("regra_feriado_iss", sa.String(length=20), nullable=False, server_default="posterga"),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nome"),
    )
    op.create_index(op.f("ix_municipios_nome"), "municipios", ["nome"], unique=True)

    op.add_column("empresas", sa.Column("municipio_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_empresas_municipio_id"), "empresas", ["municipio_id"], unique=False)
    op.create_foreign_key(
        "fk_empresas_municipio",
        "empresas",
        "municipios",
        ["municipio_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column(
        "regimes_campos",
        sa.Column("mes_offset", sa.SmallInteger(), nullable=False, server_default="1"),
    )
    op.add_column(
        "regimes_campos",
        sa.Column("tipo_vencimento", sa.String(length=30), nullable=False, server_default="dia_fixo"),
    )
    op.add_column("regimes_campos", sa.Column("dia_util_n", sa.SmallInteger(), nullable=True))
    op.add_column("regimes_campos", sa.Column("mes_anual", sa.SmallInteger(), nullable=True))
    op.add_column(
        "regimes_campos",
        sa.Column("regra_feriado", sa.String(length=20), nullable=False, server_default="posterga"),
    )
    op.add_column(
        "regimes_campos",
        sa.Column("exige_anexo_baixa", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "regimes_campos",
        sa.Column("dispara_email_cliente", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("regimes_campos", sa.Column("palavras_chave_pdf", json_type, nullable=True))

    op.alter_column("anexos", "empresa_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column("anexos", sa.Column("chave_obrigacao", sa.String(length=100), nullable=True))
    op.add_column(
        "anexos",
        sa.Column("reconhecido_auto", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "anexos",
        sa.Column("conferencia_manual", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "anexos",
        sa.Column("email_disparado", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    op.drop_column("anexos", "email_disparado")
    op.drop_column("anexos", "conferencia_manual")
    op.drop_column("anexos", "reconhecido_auto")
    op.drop_column("anexos", "chave_obrigacao")
    op.alter_column("anexos", "empresa_id", existing_type=sa.Uuid(), nullable=False)

    op.drop_column("regimes_campos", "palavras_chave_pdf")
    op.drop_column("regimes_campos", "dispara_email_cliente")
    op.drop_column("regimes_campos", "exige_anexo_baixa")
    op.drop_column("regimes_campos", "regra_feriado")
    op.drop_column("regimes_campos", "mes_anual")
    op.drop_column("regimes_campos", "dia_util_n")
    op.drop_column("regimes_campos", "tipo_vencimento")
    op.drop_column("regimes_campos", "mes_offset")

    op.drop_constraint("fk_empresas_municipio", "empresas", type_="foreignkey")
    op.drop_index(op.f("ix_empresas_municipio_id"), table_name="empresas")
    op.drop_column("empresas", "municipio_id")

    op.drop_index(op.f("ix_municipios_nome"), table_name="municipios")
    op.drop_table("municipios")
