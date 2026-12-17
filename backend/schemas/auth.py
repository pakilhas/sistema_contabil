import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from backend.models.enums import PerfilUsuarioEnum


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=3)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UsuarioCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=6)
    perfil: PerfilUsuarioEnum = PerfilUsuarioEnum.OPERADOR
    responsavel_id: uuid.UUID | None = None


class UsuarioUpdate(BaseModel):
    nome: str | None = Field(default=None, min_length=2, max_length=150)
    perfil: PerfilUsuarioEnum | None = None
    responsavel_id: uuid.UUID | None = None
    ativo: bool | None = None
    password: str | None = Field(default=None, min_length=6)


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome: str
    email: EmailStr
    perfil: PerfilUsuarioEnum
    responsavel_id: uuid.UUID | None = None
    ativo: bool
    criado_em: datetime
