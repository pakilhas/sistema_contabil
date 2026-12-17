from datetime import datetime
import uuid
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.api.deps import require_admin
from backend.core.database import get_db
from backend.models import Auditoria, Usuario

router = APIRouter(prefix="/auditoria", tags=["Auditoria"])


class AuditoriaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    usuario_id: uuid.UUID | None
    entidade: str
    entidade_id: uuid.UUID
    acao: str
    dados_antes: dict | None
    dados_depois: dict | None
    timestamp: datetime


@router.get("", response_model=list[AuditoriaOut])
def listar_auditoria(
    entidade: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> list[Auditoria]:
    stmt = select(Auditoria)
    if entidade:
        stmt = stmt.where(Auditoria.entidade == entidade)
    return list(db.scalars(stmt.order_by(desc(Auditoria.timestamp)).limit(limit)).all())
