import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, require_admin
from backend.core.database import get_db
from backend.models import Competencia, Empresa, PerfilUsuarioEnum, RegimeEnum, StatusEmpresaEnum, Usuario
from backend.schemas.empresa import EmpresaCreate, EmpresaListResponse, EmpresaOut, EmpresaUpdate
from backend.services.audit import registrar_auditoria, serialize_for_audit

router = APIRouter(prefix="/empresas", tags=["Empresas"])

ALLOWED_SORT_FIELDS = {
    "razao_social": Empresa.razao_social,
    "cnpj": Empresa.cnpj,
    "regime": Empresa.regime,
    "codigo": Empresa.codigo,
    "municipio": Empresa.municipio,
    "criado_em": Empresa.criado_em,
}


def build_empresas_query(
    q: str | None = None,
    regime: RegimeEnum | None = None,
    status_emp: StatusEmpresaEnum | None = None,
    contabilidade_id: uuid.UUID | None = None,
    responsavel_id: uuid.UUID | None = None,
    mes: int | None = None,
    ano: int | None = None,
):
    stmt = select(Empresa)
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Empresa.razao_social.ilike(term),
                Empresa.nome_fantasia.ilike(term),
                Empresa.cnpj.ilike(term),
                Empresa.codigo.ilike(term),
                Empresa.municipio.ilike(term),
            )
        )
    if regime is not None:
        stmt = stmt.where(Empresa.regime == regime)
    if status_emp is not None:
        stmt = stmt.where(Empresa.status == status_emp)
    if contabilidade_id is not None:
        stmt = stmt.where(Empresa.contabilidade_id == contabilidade_id)
    if responsavel_id is not None:
        stmt = stmt.where(Empresa.responsavel_id == responsavel_id)
    if mes is not None and ano is not None:
        sub = select(Competencia.empresa_id).where(
            Competencia.mes == mes,
            Competencia.ano == ano,
        )
        stmt = stmt.where(Empresa.id.in_(sub))
    return stmt


@router.get("", response_model=EmpresaListResponse)
def listar_empresas(
    q: str | None = Query(default=None, description="Busca por nome, CNPJ, código ou município"),
    regime: RegimeEnum | None = Query(default=None),
    status_emp: StatusEmpresaEnum | None = Query(default=None, alias="status"),
    contabilidade_id: uuid.UUID | None = Query(default=None),
    responsavel_id: uuid.UUID | None = Query(default=None),
    mes: int | None = Query(default=None, ge=1, le=12),
    ano: int | None = Query(default=None, ge=2000, le=2100),
    sort_by: str = Query(default="razao_social"),
    sort_dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> EmpresaListResponse:
    # Operador vê apenas empresas sob sua responsabilidade (se vinculado a um ResponsavelOperacional)
    eff_responsavel_id = responsavel_id
    if current_user.perfil != PerfilUsuarioEnum.ADMIN and current_user.responsavel_id is not None:
        eff_responsavel_id = current_user.responsavel_id

    base_stmt = build_empresas_query(
        q=q,
        regime=regime,
        status_emp=status_emp,
        contabilidade_id=contabilidade_id,
        responsavel_id=eff_responsavel_id,
        mes=mes,
        ano=ano,
    )

    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0

    sort_col = ALLOWED_SORT_FIELDS.get(sort_by, Empresa.razao_social)
    order_expr = asc(sort_col) if sort_dir == "asc" else desc(sort_col)

    items = list(
        db.scalars(
            base_stmt.order_by(order_expr).offset((page - 1) * page_size).limit(page_size)
        ).all()
    )

    counts_rows = db.execute(select(Empresa.regime, func.count(Empresa.id)).group_by(Empresa.regime)).all()
    counts_by_regime = {r.value: 0 for r in RegimeEnum}
    for reg, cnt in counts_rows:
        counts_by_regime[reg.value] = int(cnt)

    return EmpresaListResponse(
        items=[EmpresaOut.model_validate(e) for e in items],
        total=total,
        page=page,
        page_size=page_size,
        counts_by_regime=counts_by_regime,
    )


@router.post("", response_model=EmpresaOut, status_code=status.HTTP_201_CREATED)
def criar_empresa(
    payload: EmpresaCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_admin),
) -> Empresa:
    if db.scalar(select(Empresa).where(Empresa.cnpj == payload.cnpj)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="CNPJ já cadastrado.")

    empresa = Empresa(**payload.model_dump())
    db.add(empresa)
    db.flush()
    registrar_auditoria(
        db, current_user.id, "empresa", empresa.id, "CRIAR", None, serialize_for_audit(empresa)
    )
    db.commit()
    db.refresh(empresa)
    return empresa


@router.get("/{empresa_id}", response_model=EmpresaOut)
def obter_empresa(
    empresa_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Empresa:
    empresa = db.get(Empresa, empresa_id)
    if not empresa:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada.")
    if (
        current_user.perfil != PerfilUsuarioEnum.ADMIN
        and current_user.responsavel_id is not None
        and empresa.responsavel_id != current_user.responsavel_id
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Empresa fora da sua carteira.")
    return empresa


@router.patch("/{empresa_id}", response_model=EmpresaOut)
def atualizar_empresa(
    empresa_id: uuid.UUID,
    payload: EmpresaUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_admin),
) -> Empresa:
    empresa = db.get(Empresa, empresa_id)
    if not empresa:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada.")

    updates = payload.model_dump(exclude_unset=True)
    if "cnpj" in updates and updates["cnpj"] != empresa.cnpj:
        if db.scalar(select(Empresa).where(Empresa.cnpj == updates["cnpj"])):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="CNPJ já cadastrado.")

    antes = serialize_for_audit(empresa)
    for field, value in updates.items():
        setattr(empresa, field, value)
    db.flush()
    registrar_auditoria(
        db, current_user.id, "empresa", empresa.id, "ATUALIZAR", antes, serialize_for_audit(empresa)
    )
    db.commit()
    db.refresh(empresa)
    return empresa


@router.delete("/{empresa_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_empresa(
    empresa_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_admin),
) -> None:
    empresa = db.get(Empresa, empresa_id)
    if not empresa:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada.")
    antes = serialize_for_audit(empresa)
    registrar_auditoria(db, current_user.id, "empresa", empresa.id, "EXCLUIR", antes, None)
    db.delete(empresa)
    db.commit()
