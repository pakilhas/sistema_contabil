import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.models.enums import RegimeEnum, StatusEmpresaEnum
from backend.services.validators import format_cnpj, only_digits


class EmpresaBase(BaseModel):
    codigo: str | None = Field(default=None, max_length=50)
    razao_social: str = Field(min_length=2, max_length=255)
    nome_fantasia: str | None = Field(default=None, max_length=255)
    cnpj: str = Field(min_length=11, max_length=18)
    regime: RegimeEnum
    municipio_id: uuid.UUID | None = None
    municipio: str | None = Field(default=None, max_length=150)
    vencimento_iss: str | None = Field(default=None, max_length=50)
    possui_ie: str | None = Field(default=None, max_length=30)
    inscricao_estadual: str | None = Field(default=None, max_length=50)
    tipo_notas: str | None = Field(default=None, max_length=100)
    status: StatusEmpresaEnum = StatusEmpresaEnum.ATIVA
    contabilidade_id: uuid.UUID | None = None
    responsavel_id: uuid.UUID | None = None
    responsavel: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=255)
    telefone: str | None = Field(default=None, max_length=30)
    observacoes: str | None = None
    obrigacoes_desativadas: list[str] = Field(default_factory=list)

    @field_validator("cnpj")
    @classmethod
    def validate_and_format_cnpj(cls, v: str) -> str:
        digits = only_digits(v)
        if len(digits) != 14:
            raise ValueError("CNPJ deve conter exatamente 14 dígitos numéricos.")
        return format_cnpj(digits)


class EmpresaCreate(EmpresaBase):
    pass


class EmpresaUpdate(BaseModel):
    codigo: str | None = Field(default=None, max_length=50)
    razao_social: str | None = Field(default=None, min_length=2, max_length=255)
    nome_fantasia: str | None = Field(default=None, max_length=255)
    cnpj: str | None = Field(default=None, min_length=11, max_length=18)
    regime: RegimeEnum | None = None
    municipio_id: uuid.UUID | None = None
    municipio: str | None = Field(default=None, max_length=150)
    vencimento_iss: str | None = Field(default=None, max_length=50)
    possui_ie: str | None = Field(default=None, max_length=30)
    inscricao_estadual: str | None = Field(default=None, max_length=50)
    tipo_notas: str | None = Field(default=None, max_length=100)
    status: StatusEmpresaEnum | None = None
    contabilidade_id: uuid.UUID | None = None
    responsavel_id: uuid.UUID | None = None
    responsavel: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=255)
    telefone: str | None = Field(default=None, max_length=30)
    observacoes: str | None = None
    obrigacoes_desativadas: list[str] | None = None

    @field_validator("cnpj")
    @classmethod
    def validate_and_format_cnpj(cls, v: str | None) -> str | None:
        if v is None:
            return None
        digits = only_digits(v)
        if len(digits) != 14:
            raise ValueError("CNPJ deve conter exatamente 14 dígitos numéricos.")
        return format_cnpj(digits)


class EmpresaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    codigo: str | None
    razao_social: str
    nome_fantasia: str | None
    cnpj: str
    regime: RegimeEnum
    municipio_id: uuid.UUID | None = None
    municipio: str | None
    vencimento_iss: str | None
    possui_ie: str | None
    inscricao_estadual: str | None = None
    tipo_notas: str | None
    status: StatusEmpresaEnum
    contabilidade_id: uuid.UUID | None = None
    responsavel_id: uuid.UUID | None = None
    responsavel: str | None
    email: str | None
    telefone: str | None
    observacoes: str | None
    obrigacoes_desativadas: list[str] = Field(default_factory=list)
    criado_em: datetime
    atualizado_em: datetime


class EmpresaListResponse(BaseModel):
    items: list[EmpresaOut]
    total: int
    page: int
    page_size: int
    counts_by_regime: dict[str, int]
