import uuid
from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from backend.models.enums import RegimeEnum, StatusCompetenciaEnum, TipoCampoEnum


class RegimeCampoCreate(BaseModel):
    regime: RegimeEnum
    grupo: str = Field(default="Geral", min_length=1, max_length=100)
    chave: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9_]+$")
    label: str = Field(min_length=1, max_length=150)
    tipo: TipoCampoEnum = TipoCampoEnum.TEXTO
    obrigatorio: bool = False
    ordem: int = 0
    opcoes: list[str] | None = None
    dia_vencimento_legal: int | None = Field(default=None, ge=1, le=31)
    mes_offset: int = Field(default=1, ge=0, le=12)
    tipo_vencimento: str = Field(default="dia_fixo")
    dia_util_n: int | None = Field(default=None, ge=1, le=23)
    mes_anual: int | None = Field(default=None, ge=1, le=12)
    regra_feriado: str = Field(default="posterga")
    prazo_legal_texto: str | None = Field(default=None, max_length=100)
    antecedencia_dias: int = Field(default=5)
    exige_anexo_baixa: bool = False
    dispara_email_cliente: bool = False
    palavras_chave_pdf: list[str] | None = None
    ativo: bool = True


class RegimeCampoUpdate(BaseModel):
    grupo: str | None = Field(default=None, min_length=1, max_length=100)
    label: str | None = Field(default=None, min_length=1, max_length=150)
    tipo: TipoCampoEnum | None = None
    obrigatorio: bool | None = None
    ordem: int | None = None
    opcoes: list[str] | None = None
    dia_vencimento_legal: int | None = Field(default=None, ge=1, le=31)
    mes_offset: int | None = Field(default=None, ge=0, le=12)
    tipo_vencimento: str | None = None
    dia_util_n: int | None = Field(default=None, ge=1, le=23)
    mes_anual: int | None = Field(default=None, ge=1, le=12)
    regra_feriado: str | None = None
    prazo_legal_texto: str | None = Field(default=None, max_length=100)
    antecedencia_dias: int | None = None
    exige_anexo_baixa: bool | None = None
    dispara_email_cliente: bool | None = None
    palavras_chave_pdf: list[str] | None = None
    ativo: bool | None = None


class RegimeCampoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    regime: RegimeEnum
    grupo: str
    chave: str
    label: str
    tipo: TipoCampoEnum
    obrigatorio: bool
    ordem: int
    opcoes: list[str] | None
    dia_vencimento_legal: int | None = None
    mes_offset: int = 1
    tipo_vencimento: str = "dia_fixo"
    dia_util_n: int | None = None
    mes_anual: int | None = None
    regra_feriado: str = "posterga"
    prazo_legal_texto: str | None = None
    antecedencia_dias: int = 5
    exige_anexo_baixa: bool = False
    dispara_email_cliente: bool = False
    palavras_chave_pdf: list[str] | None = None
    ativo: bool


class CompetenciaUpsert(BaseModel):
    mes: int = Field(ge=1, le=12)
    ano: int = Field(ge=2000, le=2100)
    dados_especificos: dict[str, Any] = Field(default_factory=dict)


class CompetenciaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    empresa_id: uuid.UUID
    mes: int
    ano: int
    status: StatusCompetenciaEnum
    dados_especificos: dict[str, Any]
    fechada_por: uuid.UUID | None
    fechada_em: datetime | None
    criado_em: datetime
    atualizado_em: datetime
