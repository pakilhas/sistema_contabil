from datetime import date
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user
from backend.api.routes.empresas import build_empresas_query
from backend.core.database import get_db
from backend.models import Empresa, RegimeEnum, StatusEmpresaEnum, Usuario
from backend.services.excel_service import (
    exportar_empresa_competencia_xlsx,
    exportar_empresas_filtradas_xlsx,
    importar_planilha_excel,
)

router = APIRouter(tags=["Importação e Exportação"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.post("/importar-planilha")
async def importar_planilha(
    arquivo: UploadFile = File(...),
    mes: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    ano: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if not arquivo.filename or not arquivo.filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Envie um arquivo Excel válido (.xlsx).",
        )
    content = await arquivo.read()
    relatorio = importar_planilha_excel(db=db, file_bytes=content, mes=mes, ano=ano, usuario=current_user)
    return {
        "empresas_criadas": relatorio.empresas_criadas,
        "empresas_atualizadas": relatorio.empresas_atualizadas,
        "competencias_salvas": relatorio.competencias_salvas,
        "campos_registrados": relatorio.campos_registrados,
        "linhas_ignoradas": relatorio.linhas_ignoradas,
        "inconsistencias": relatorio.inconsistencias,
    }


@router.get("/empresas/{empresa_id}/exportar/{ano}/{mes}")
def exportar_empresa_mes(
    empresa_id: uuid.UUID,
    ano: int,
    mes: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    empresa = db.get(Empresa, empresa_id)
    if not empresa:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada.")
    content, filename = exportar_empresa_competencia_xlsx(db, empresa, mes=mes, ano=ano)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/exportar/empresas")
def exportar_lista_empresas(
    q: str | None = Query(default=None),
    regime: RegimeEnum | None = Query(default=None),
    status_emp: StatusEmpresaEnum | None = Query(default=None, alias="status"),
    mes: int | None = Query(default=None, ge=1, le=12),
    ano: int | None = Query(default=None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    stmt = build_empresas_query(q=q, regime=regime, status_emp=status_emp, mes=mes, ano=ano)
    empresas = list(db.scalars(stmt.order_by(Empresa.razao_social)).all())
    content = exportar_empresas_filtradas_xlsx(db, empresas)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="Terceirize_Empresas_Consolidado.xlsx"'},
    )
