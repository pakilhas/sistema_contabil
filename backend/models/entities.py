import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base
from backend.models.enums import (
    PerfilUsuarioEnum,
    RegimeEnum,
    StatusCompetenciaEnum,
    StatusEmpresaEnum,
    TipoCampoEnum,
)

JSONType = JSON().with_variant(JSONB, "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Contabilidade(Base):
    __tablename__ = "contabilidades"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(150), nullable=False, unique=True, index=True)
    cnpj: Mapped[str | None] = mapped_column(String(18), nullable=True)
    responsavel: Mapped[str | None] = mapped_column(String(150), nullable=True)
    observacoes: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_contato: Mapped[str | None] = mapped_column(String(255), nullable=True)
    envio_automatico: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dias_antecedencia_envio: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    mensagem_padrao: Mapped[str | None] = mapped_column(Text, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    empresas: Mapped[list["Empresa"]] = relationship(back_populates="contabilidade")


class Municipio(Base):
    __tablename__ = "municipios"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(150), nullable=False, unique=True, index=True)
    uf: Mapped[str | None] = mapped_column(String(2), nullable=True)
    dia_vencimento_iss: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=15)
    regra_feriado_iss: Mapped[str] = mapped_column(String(20), nullable=False, default="posterga")
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    empresas: Mapped[list["Empresa"]] = relationship(back_populates="municipio_rel")


class ResponsavelOperacional(Base):
    __tablename__ = "responsaveis_operacionais"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(150), nullable=False, unique=True, index=True)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    empresas: Mapped[list["Empresa"]] = relationship(back_populates="responsavel_operacional")
    usuarios: Mapped[list["Usuario"]] = relationship(back_populates="responsavel_operacional")


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    senha_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    perfil: Mapped[PerfilUsuarioEnum] = mapped_column(
        Enum(PerfilUsuarioEnum, name="perfil_usuario_enum", values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=PerfilUsuarioEnum.OPERADOR,
    )
    responsavel_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("responsaveis_operacionais.id", ondelete="SET NULL"), nullable=True
    )
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    responsavel_operacional: Mapped["ResponsavelOperacional | None"] = relationship(
        back_populates="usuarios"
    )


class Empresa(Base):
    __tablename__ = "empresas"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    codigo: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    razao_social: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    nome_fantasia: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cnpj: Mapped[str] = mapped_column(String(18), nullable=False, unique=True, index=True)
    regime: Mapped[RegimeEnum] = mapped_column(
        Enum(RegimeEnum, name="regime_enum", values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        index=True,
    )
    municipio_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("municipios.id", ondelete="SET NULL"), nullable=True, index=True
    )
    municipio: Mapped[str | None] = mapped_column(String(150), nullable=True)
    vencimento_iss: Mapped[str | None] = mapped_column(String(50), nullable=True)
    possui_ie: Mapped[str | None] = mapped_column(String(30), nullable=True)
    inscricao_estadual: Mapped[str | None] = mapped_column(String(50), nullable=True)
    tipo_notas: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[StatusEmpresaEnum] = mapped_column(
        Enum(StatusEmpresaEnum, name="status_empresa_enum", values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=StatusEmpresaEnum.ATIVA,
        index=True,
    )
    contabilidade_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("contabilidades.id", ondelete="SET NULL"), nullable=True, index=True
    )
    responsavel_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("responsaveis_operacionais.id", ondelete="SET NULL"), nullable=True, index=True
    )
    responsavel: Mapped[str | None] = mapped_column(String(150), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    telefone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    observacoes: Mapped[str | None] = mapped_column(Text, nullable=True)
    obrigacoes_desativadas: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    contabilidade: Mapped["Contabilidade | None"] = relationship(back_populates="empresas")
    municipio_rel: Mapped["Municipio | None"] = relationship(back_populates="empresas")
    responsavel_operacional: Mapped["ResponsavelOperacional | None"] = relationship(
        back_populates="empresas"
    )
    competencias: Mapped[list["Competencia"]] = relationship(
        back_populates="empresa", cascade="all, delete-orphan"
    )
    anexos: Mapped[list["Anexo"]] = relationship(
        back_populates="empresa", cascade="all, delete-orphan"
    )


class RegimeCampo(Base):
    __tablename__ = "regimes_campos"
    __table_args__ = (UniqueConstraint("regime", "chave", name="uq_regime_chave"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    regime: Mapped[RegimeEnum] = mapped_column(
        Enum(RegimeEnum, name="regime_enum", values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        index=True,
    )
    grupo: Mapped[str] = mapped_column(String(100), nullable=False, default="Geral")
    chave: Mapped[str] = mapped_column(String(100), nullable=False)
    label: Mapped[str] = mapped_column(String(150), nullable=False)
    tipo: Mapped[TipoCampoEnum] = mapped_column(
        Enum(TipoCampoEnum, name="tipo_campo_enum", values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=TipoCampoEnum.TEXTO,
    )
    obrigatorio: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    opcoes: Mapped[list[str] | None] = mapped_column(JSONType, nullable=True)
    dia_vencimento_legal: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    mes_offset: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    tipo_vencimento: Mapped[str] = mapped_column(String(30), nullable=False, default="dia_fixo")
    dia_util_n: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    mes_anual: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    regra_feriado: Mapped[str] = mapped_column(String(20), nullable=False, default="posterga")
    prazo_legal_texto: Mapped[str | None] = mapped_column(String(100), nullable=True)
    antecedencia_dias: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=5)
    exige_anexo_baixa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dispara_email_cliente: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    palavras_chave_pdf: Mapped[list[str] | None] = mapped_column(JSONType, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Competencia(Base):
    __tablename__ = "competencias"
    __table_args__ = (
        UniqueConstraint("empresa_id", "mes", "ano", name="uq_empresa_mes_ano"),
        CheckConstraint("mes >= 1 AND mes <= 12", name="ck_competencia_mes"),
        CheckConstraint("ano >= 2000 AND ano <= 2100", name="ck_competencia_ano"),
        Index("idx_competencias_ano_mes", "ano", "mes"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("empresas.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    ano: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[StatusCompetenciaEnum] = mapped_column(
        Enum(
            StatusCompetenciaEnum,
            name="status_competencia_enum",
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=StatusCompetenciaEnum.ABERTA,
    )
    dados_especificos: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    fechada_por: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    fechada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    empresa: Mapped["Empresa"] = relationship(back_populates="competencias")
    anexos: Mapped[list["Anexo"]] = relationship(back_populates="competencia")


class Auditoria(Base):
    __tablename__ = "auditoria"
    __table_args__ = (Index("idx_auditoria_entidade", "entidade", "entidade_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    entidade: Mapped[str] = mapped_column(String(50), nullable=False)
    entidade_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    acao: Mapped[str] = mapped_column(String(20), nullable=False)
    dados_antes: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    dados_depois: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Anexo(Base):
    __tablename__ = "anexos"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("empresas.id", ondelete="CASCADE"), nullable=True, index=True
    )
    competencia_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("competencias.id", ondelete="SET NULL"), nullable=True
    )
    chave_obrigacao: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nome_arquivo: Mapped[str] = mapped_column(String(255), nullable=False)
    caminho: Mapped[str] = mapped_column(String(500), nullable=False)
    tipo_mime: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reconhecido_auto: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    conferencia_manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    email_disparado: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enviado_por: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    empresa: Mapped["Empresa | None"] = relationship(back_populates="anexos")
    competencia: Mapped["Competencia | None"] = relationship(back_populates="anexos")
