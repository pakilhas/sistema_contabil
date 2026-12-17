import uuid
from datetime import date, datetime
from enum import Enum
from typing import Any

from sqlalchemy.orm import Session

from backend.models import Auditoria


def serialize_for_audit(obj: Any) -> dict[str, Any] | None:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {k: _serialize_val(v) for k, v in obj.items()}
    data: dict[str, Any] = {}
    for col in obj.__table__.columns:
        data[col.name] = _serialize_val(getattr(obj, col.name))
    return data


def _serialize_val(val: Any) -> Any:
    if isinstance(val, uuid.UUID):
        return str(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if isinstance(val, Enum):
        return val.value
    if isinstance(val, dict):
        return {k: _serialize_val(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_serialize_val(v) for v in val]
    return val


def registrar_auditoria(
    db: Session,
    usuario_id: uuid.UUID | None,
    entidade: str,
    entidade_id: uuid.UUID,
    acao: str,
    dados_antes: dict[str, Any] | None = None,
    dados_depois: dict[str, Any] | None = None,
) -> Auditoria:
    registro = Auditoria(
        usuario_id=usuario_id,
        entidade=entidade,
        entidade_id=entidade_id,
        acao=acao,
        dados_antes=serialize_for_audit(dados_antes),
        dados_depois=serialize_for_audit(dados_depois),
    )
    db.add(registro)
    return registro
