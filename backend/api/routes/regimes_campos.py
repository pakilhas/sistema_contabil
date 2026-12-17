import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, require_admin
from backend.core.database import get_db
from backend.models import RegimeCampo, RegimeEnum, Usuario
from backend.schemas.competencia import RegimeCampoCreate, RegimeCampoOut, RegimeCampoUpdate
from backend.services.audit import registrar_auditoria, serialize_for_audit

router = APIRouter(prefix="/regimes-campos", tags=["Campos Customizados por Regime"])


@router.get("", response_model=list[RegimeCampoOut])
def listar_campos(
    regime: RegimeEnum | None = Query(default=None),
    apenas_ativos: bool = Query(default=True),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
) -> list[RegimeCampo]:
    stmt = select(RegimeCampo)
    if regime is not None:
        stmt = stmt.where(RegimeCampo.regime == regime)
    if apenas_ativos:
        stmt = stmt.where(RegimeCampo.ativo.is_(True))
    stmt = stmt.order_by(RegimeCampo.regime, RegimeCampo.ordem, RegimeCampo.label)
    return list(db.scalars(stmt).all())


@router.post("", response_model=RegimeCampoOut, status_code=status.HTTP_201_CREATED)
def criar_campo(
    payload: RegimeCampoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_admin),
) -> RegimeCampo:
    existente = db.scalar(
        select(RegimeCampo).where(
            RegimeCampo.regime == payload.regime,
            RegimeCampo.chave == payload.chave,
        )
    )
    if existente:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Já existe um campo '{payload.chave}' para o regime {payload.regime.value}.",
        )
    campo = RegimeCampo(**payload.model_dump())
    db.add(campo)
    db.flush()
    registrar_auditoria(
        db, current_user.id, "regimes_campos", campo.id, "CRIAR", None, serialize_for_audit(campo)
    )
    db.commit()
    db.refresh(campo)
    return campo


@router.patch("/{campo_id}", response_model=RegimeCampoOut)
def atualizar_campo(
    campo_id: uuid.UUID,
    payload: RegimeCampoUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_admin),
) -> RegimeCampo:
    campo = db.get(RegimeCampo, campo_id)
    if not campo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campo não encontrado.")
    antes = serialize_for_audit(campo)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(campo, k, v)
    db.flush()
    registrar_auditoria(
        db,
        current_user.id,
        "regimes_campos",
        campo.id,
        "ATUALIZAR",
        antes,
        serialize_for_audit(campo),
    )
    db.commit()
    db.refresh(campo)
    return campo
