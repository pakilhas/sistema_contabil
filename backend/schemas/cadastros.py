import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ContabilidadeCreate(BaseModel):
    nome: str = Field(min_length=1, max_length=150)
    cnpj: str | None = Field(default=None, max_length=18)
    responsavel: str | None = Field(default=None, max_length=150)
    observacoes: str | None = None
    email_contato: str | None = Field(default=None, max_length=255)
    envio_automatico: bool = False
    dias_antecedencia_envio: int = Field(default=2, ge=0, le=30)
    mensagem_padrao: str | None = None


class ContabilidadeUpdate(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=150)
    cnpj: str | None = Field(default=None, max_length=18)
    responsavel: str | None = Field(default=None, max_length=150)
    observacoes: str | None = None
    email_contato: str | None = Field(default=None, max_length=255)
    envio_automatico: bool | None = None
    dias_antecedencia_envio: int | None = Field(default=None, ge=0, le=30)
    mensagem_padrao: str | None = None
    ativo: bool | None = None


class ContabilidadeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome: str
    cnpj: str | None
    responsavel: str | None
    observacoes: str | None
    email_contato: str | None = None
    envio_automatico: bool = False
    dias_antecedencia_envio: int = 2
    mensagem_padrao: str | None = None
    ativo: bool
    criado_em: datetime


class ResponsavelCreate(BaseModel):
    nome: str = Field(min_length=1, max_length=150)


class ResponsavelUpdate(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=150)
    ativo: bool | None = None


class ResponsavelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome: str
    ativo: bool
    criado_em: datetime


class MunicipioCreate(BaseModel):
    nome: str = Field(min_length=1, max_length=150)
    uf: str | None = Field(default=None, max_length=2)
    dia_vencimento_iss: int = Field(default=15, ge=1, le=31)
    regra_feriado_iss: str = Field(default="posterga", pattern="^(antecipa|posterga|nenhuma)$")


class MunicipioUpdate(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=150)
    uf: str | None = Field(default=None, max_length=2)
    dia_vencimento_iss: int | None = Field(default=None, ge=1, le=31)
    regra_feriado_iss: str | None = Field(default=None, pattern="^(antecipa|posterga|nenhuma)$")
    ativo: bool | None = None


class MunicipioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome: str
    uf: str | None
    dia_vencimento_iss: int
    regra_feriado_iss: str
    ativo: bool
    criado_em: datetime
