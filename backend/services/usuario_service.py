import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import PerfilUsuarioEnum, ResponsavelOperacional


def sync_usuario_responsavel(
    db: Session,
    nome: str,
    perfil: PerfilUsuarioEnum,
    responsavel_id: uuid.UUID | None,
    ativo: bool = True,
) -> uuid.UUID | None:
    """Garante que todo usuário cadastrado tenha um ResponsavelOperacional sincronizado."""
    nome_clean = nome.strip()
    if responsavel_id is not None:
        resp = db.get(ResponsavelOperacional, responsavel_id)
        if resp:
            resp.nome = nome_clean
            resp.ativo = ativo
            db.flush()
            return resp.id

    resp = db.scalar(
        select(ResponsavelOperacional).where(ResponsavelOperacional.nome == nome_clean)
    )
    if not resp:
        resp = ResponsavelOperacional(nome=nome_clean, ativo=ativo)
        db.add(resp)
        db.flush()
    else:
        resp.ativo = ativo
        db.flush()
    return resp.id
