"""initial schema

Revision ID: 20261211_0001
Revises:
Create Date: 2026-12-11 11:05:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261211_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "usuarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("senha_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "perfil",
            sa.Enum("admin", "operador", name="perfil_usuario_enum"),
            nullable=False,
        ),
        sa.Column("ativo", sa.Boolean(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index(op.f("ix_usuarios_email"), "usuarios", ["email"], unique=True)

    op.create_table(
        "empresas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("codigo", sa.String(length=50), nullable=True),
        sa.Column("razao_social", sa.String(length=255), nullable=False),
        sa.Column("nome_fantasia", sa.String(length=255), nullable=True),
        sa.Column("cnpj", sa.String(length=18), nullable=False),
        sa.Column(
            "regime",
            sa.Enum(
                "simples_nacional",
                "lucro_presumido",
                "mei",
                "terceiro_setor",
                "condominios",
                name="regime_enum",
            ),
            nullable=False,
        ),
        sa.Column("municipio", sa.String(length=150), nullable=True),
        sa.Column("vencimento_iss", sa.String(length=50), nullable=True),
        sa.Column("possui_ie", sa.String(length=30), nullable=True),
        sa.Column("tipo_notas", sa.String(length=100), nullable=True),
        sa.Column(
            "status",
            sa.Enum("ativa", "inativa", "suspensa", name="status_empresa_enum"),
            nullable=False,
        ),
        sa.Column("responsavel", sa.String(length=150), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("telefone", sa.String(length=30), nullable=True),
        sa.Column("observacoes", sa.Text(), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("cnpj"),
    )
    op.create_index(op.f("ix_empresas_cnpj"), "empresas", ["cnpj"], unique=True)
    op.create_index(op.f("ix_empresas_codigo"), "empresas", ["codigo"], unique=False)
    op.create_index(op.f("ix_empresas_razao_social"), "empresas", ["razao_social"], unique=False)
    op.create_index(op.f("ix_empresas_regime"), "empresas", ["regime"], unique=False)
    op.create_index(op.f("ix_empresas_status"), "empresas", ["status"], unique=False)

    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    op.create_table(
        "regimes_campos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "regime",
            sa.Enum(
                "simples_nacional",
                "lucro_presumido",
                "mei",
                "terceiro_setor",
                "condominios",
                name="regime_enum",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("grupo", sa.String(length=100), nullable=False),
        sa.Column("chave", sa.String(length=100), nullable=False),
        sa.Column("label", sa.String(length=150), nullable=False),
        sa.Column(
            "tipo",
            sa.Enum("texto", "numero", "moeda", "data", "booleano", "selecao", name="tipo_campo_enum"),
            nullable=False,
        ),
        sa.Column("obrigatorio", sa.Boolean(), nullable=False),
        sa.Column("ordem", sa.Integer(), nullable=False),
        sa.Column("opcoes", json_type, nullable=True),
        sa.Column("ativo", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("regime", "chave", name="uq_regime_chave"),
    )
    op.create_index(op.f("ix_regimes_campos_regime"), "regimes_campos", ["regime"], unique=False)

    op.create_table(
        "competencias",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("empresa_id", sa.Uuid(), nullable=False),
        sa.Column("mes", sa.SmallInteger(), nullable=False),
        sa.Column("ano", sa.SmallInteger(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("aberta", "fechada", name="status_competencia_enum"),
            nullable=False,
        ),
        sa.Column("dados_especificos", json_type, nullable=False),
        sa.Column("fechada_por", sa.Uuid(), nullable=True),
        sa.Column("fechada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("mes >= 1 AND mes <= 12", name="ck_competencia_mes"),
        sa.CheckConstraint("ano >= 2000 AND ano <= 2100", name="ck_competencia_ano"),
        sa.ForeignKeyConstraint(["empresa_id"], ["empresas.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["fechada_por"], ["usuarios.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("empresa_id", "mes", "ano", name="uq_empresa_mes_ano"),
    )
    op.create_index("idx_competencias_ano_mes", "competencias", ["ano", "mes"], unique=False)
    op.create_index(op.f("ix_competencias_empresa_id"), "competencias", ["empresa_id"], unique=False)

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.create_index(
            "idx_competencias_dados_gin",
            "competencias",
            ["dados_especificos"],
            unique=False,
            postgresql_using="gin",
        )

    op.create_table(
        "auditoria",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=True),
        sa.Column("entidade", sa.String(length=50), nullable=False),
        sa.Column("entidade_id", sa.Uuid(), nullable=False),
        sa.Column("acao", sa.String(length=20), nullable=False),
        sa.Column("dados_antes", json_type, nullable=True),
        sa.Column("dados_depois", json_type, nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_auditoria_entidade", "auditoria", ["entidade", "entidade_id"], unique=False)

    op.create_table(
        "anexos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("empresa_id", sa.Uuid(), nullable=False),
        sa.Column("competencia_id", sa.Uuid(), nullable=True),
        sa.Column("nome_arquivo", sa.String(length=255), nullable=False),
        sa.Column("caminho", sa.String(length=500), nullable=False),
        sa.Column("tipo_mime", sa.String(length=100), nullable=True),
        sa.Column("enviado_por", sa.Uuid(), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["competencia_id"], ["competencias.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["empresa_id"], ["empresas.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["enviado_por"], ["usuarios.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_anexos_empresa_id"), "anexos", ["empresa_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_anexos_empresa_id"), table_name="anexos")
    op.drop_table("anexos")
    op.drop_index("idx_auditoria_entidade", table_name="auditoria")
    op.drop_table("auditoria")
    op.drop_index(op.f("ix_competencias_empresa_id"), table_name="competencias")
    op.drop_index("idx_competencias_ano_mes", table_name="competencias")
    op.drop_table("competencias")
    op.drop_index(op.f("ix_regimes_campos_regime"), table_name="regimes_campos")
    op.drop_table("regimes_campos")
    op.drop_index(op.f("ix_empresas_status"), table_name="empresas")
    op.drop_index(op.f("ix_empresas_regime"), table_name="empresas")
    op.drop_index(op.f("ix_empresas_razao_social"), table_name="empresas")
    op.drop_index(op.f("ix_empresas_codigo"), table_name="empresas")
    op.drop_index(op.f("ix_empresas_cnpj"), table_name="empresas")
    op.drop_table("empresas")
    op.drop_index(op.f("ix_usuarios_email"), table_name="usuarios")
    op.drop_table("usuarios")
