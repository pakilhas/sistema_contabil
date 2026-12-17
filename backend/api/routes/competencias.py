import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, require_admin
from backend.core.database import get_db
from backend.models import Competencia, Empresa, Usuario
from backend.schemas.competencia import CompetenciaOut, CompetenciaUpsert
from backend.services.competencia_service import (
    fechar_competencia,
    reabrir_competencia,
    upsert_competencia,
)

router = APIRouter(prefix="/empresas/{empresa_id}/competencias", tags=["Competências Mensais"])


@router.get("", response_model=list[CompetenciaOut])
def listar_competencias(
    empresa_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
) -> list[Competencia]:
    empresa = db.get(Empresa, empresa_id)
    if not empresa:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada.")
    return list(
        db.scalars(
            select(Competencia)
            .where(Competencia.empresa_id == empresa_id)
            .order_by(desc(Competencia.ano), desc(Competencia.mes))
        ).all()
    )


@router.get("/{ano}/{mes}", response_model=CompetenciaOut)
def obter_competencia(
    empresa_id: uuid.UUID,
    ano: int,
    mes: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
) -> Competencia:
    comp = db.scalar(
        select(Competencia).where(
            Competencia.empresa_id == empresa_id,
            Competencia.ano == ano,
            Competencia.mes == mes,
        )
    )
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Competência não encontrada.")
    return comp


@router.put("", response_model=CompetenciaOut)
def salvar_competencia(
    empresa_id: uuid.UUID,
    payload: CompetenciaUpsert,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Competencia:
    empresa = db.get(Empresa, empresa_id)
    if not empresa:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada.")

    comp = upsert_competencia(
        db=db,
        empresa=empresa,
        mes=payload.mes,
        ano=payload.ano,
        dados_especificos=payload.dados_especificos,
        usuario=current_user,
    )
    db.commit()
    db.refresh(comp)
    return comp


@router.post("/{ano}/{mes}/fechar", response_model=CompetenciaOut)
def fechar(
    empresa_id: uuid.UUID,
    ano: int,
    mes: int,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Competencia:
    comp = db.scalar(
        select(Competencia).where(
            Competencia.empresa_id == empresa_id,
            Competencia.ano == ano,
            Competencia.mes == mes,
        )
    )
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Competência não encontrada.")
    fechar_competencia(db, comp, current_user)
    db.commit()
    db.refresh(comp)
    return comp


@router.post("/{ano}/{mes}/reabrir", response_model=CompetenciaOut)
def reabrir(
    empresa_id: uuid.UUID,
    ano: int,
    mes: int,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_admin),
) -> Competencia:
    comp = db.scalar(
        select(Competencia).where(
            Competencia.empresa_id == empresa_id,
            Competencia.ano == ano,
            Competencia.mes == mes,
        )
    )
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Competência não encontrada.")
    reabrir_competencia(db, comp, current_user)
    db.commit()
    db.refresh(comp)
    return comp
