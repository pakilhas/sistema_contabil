from datetime import date
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, require_admin
from backend.core.database import get_db
from backend.models import (
    Anexo,
    Contabilidade,
    Municipio,
    PerfilUsuarioEnum,
    ResponsavelOperacional,
    Usuario,
)
from backend.schemas.cadastros import (
    ContabilidadeCreate,
    ContabilidadeOut,
    ContabilidadeUpdate,
    MunicipioCreate,
    MunicipioOut,
    MunicipioUpdate,
    ResponsavelCreate,
    ResponsavelOut,
    ResponsavelUpdate,
)
from backend.services.pdf_recognition_service import processar_upload_guia
from backend.services.prazo_service import gerar_relatorio_gerencial
from backend.services.report_service import (
    exportar_relatorio_gerencial_pdf,
    exportar_relatorio_gerencial_xlsx,
)

router = APIRouter(tags=["Cadastros Base e Relatórios"])


# --- CONTABILIDADES ---
@router.get("/contabilidades", response_model=list[ContabilidadeOut])
def listar_contabilidades(
    apenas_ativas: bool = Query(default=True),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
) -> list[Contabilidade]:
    stmt = select(Contabilidade)
    if apenas_ativas:
        stmt = stmt.where(Contabilidade.ativo.is_(True))
    return list(db.scalars(stmt.order_by(Contabilidade.nome)).all())


@router.post("/contabilidades", response_model=ContabilidadeOut, status_code=status.HTTP_201_CREATED)
def criar_contabilidade(
    payload: ContabilidadeCreate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> Contabilidade:
    if db.scalar(select(Contabilidade).where(Contabilidade.nome == payload.nome.strip())):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Contabilidade já cadastrada.")
    obj = Contabilidade(
        nome=payload.nome.strip(),
        cnpj=payload.cnpj.strip() if payload.cnpj else None,
        responsavel=payload.responsavel.strip() if payload.responsavel else None,
        observacoes=payload.observacoes,
        email_contato=payload.email_contato.strip() if payload.email_contato else None,
        envio_automatico=payload.envio_automatico,
        dias_antecedencia_envio=payload.dias_antecedencia_envio,
        mensagem_padrao=payload.mensagem_padrao,
        ativo=True,
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.patch("/contabilidades/{contabilidade_id}", response_model=ContabilidadeOut)
def atualizar_contabilidade(
    contabilidade_id: uuid.UUID,
    payload: ContabilidadeUpdate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> Contabilidade:
    obj = db.get(Contabilidade, contabilidade_id)
    if not obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contabilidade não encontrada.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/contabilidades/{contabilidade_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_contabilidade(
    contabilidade_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> None:
    obj = db.get(Contabilidade, contabilidade_id)
    if not obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contabilidade não encontrada.")
    db.delete(obj)
    db.commit()


# --- RESPONSÁVEIS OPERACIONAIS ---
@router.get("/responsaveis", response_model=list[ResponsavelOut])
def listar_responsaveis(
    apenas_ativos: bool = Query(default=True),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
) -> list[ResponsavelOperacional]:
    stmt = select(ResponsavelOperacional)
    if apenas_ativos:
        stmt = stmt.where(ResponsavelOperacional.ativo.is_(True))
    return list(db.scalars(stmt.order_by(ResponsavelOperacional.nome)).all())


@router.post("/responsaveis", response_model=ResponsavelOut, status_code=status.HTTP_201_CREATED)
def criar_responsavel(
    payload: ResponsavelCreate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> ResponsavelOperacional:
    if db.scalar(select(ResponsavelOperacional).where(ResponsavelOperacional.nome == payload.nome.strip())):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Responsável já cadastrado.")
    obj = ResponsavelOperacional(nome=payload.nome.strip(), ativo=True)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.patch("/responsaveis/{responsavel_id}", response_model=ResponsavelOut)
def atualizar_responsavel(
    responsavel_id: uuid.UUID,
    payload: ResponsavelUpdate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> ResponsavelOperacional:
    obj = db.get(ResponsavelOperacional, responsavel_id)
    if not obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Responsável não encontrado.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/contabilidades/{contabilidade_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_contabilidade(
    contabilidade_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> None:
    obj = db.get(Contabilidade, contabilidade_id)
    if not obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contabilidade não encontrada.")
    db.delete(obj)
    db.commit()


# --- RELATÓRIO GERENCIAL / OPERACIONAL ---
@router.get("/relatorios/gerencial")
def relatorio_gerencial(
    mes: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    ano: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    contabilidade_id: uuid.UUID | None = Query(default=None),
    responsavel_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    # Operador vê apenas a própria carteira
    resp_filter = responsavel_id
    if current_user.perfil != PerfilUsuarioEnum.ADMIN:
        resp_filter = current_user.responsavel_id

    itens, resumo = gerar_relatorio_gerencial(
        db=db,
        mes=mes,
        ano=ano,
        contabilidade_id=contabilidade_id,
        responsavel_id=resp_filter,
    )
    return {
        "mes": mes,
        "ano": ano,
        "resumo": resumo,
        "itens": [
            {
                "empresa_id": str(i.empresa_id),
                "razao_social": i.razao_social,
                "cnpj": i.cnpj,
                "regime": i.regime_label,
                "contabilidade": i.contabilidade_nome,
                "responsavel": i.responsavel_nome,
                "grupo": i.grupo,
                "chave": i.chave,
                "label": i.label,
                "concluido": i.concluido,
                "prazo_status": i.prazo_status,
                "data_vencimento_legal": i.data_vencimento_legal.isoformat()
                if i.data_vencimento_legal
                else None,
                "data_prazo_interno": i.data_prazo_interno.isoformat()
                if i.data_prazo_interno
                else None,
            }
            for i in itens
        ],
    }


@router.get("/relatorios/gerencial/exportar")
def exportar_relatorio_gerencial(
    formato: str = Query(default="pdf", pattern="^(pdf|xlsx)$"),
    mes: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    ano: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    contabilidade_id: uuid.UUID | None = Query(default=None),
    responsavel_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    resp_filter = responsavel_id
    if current_user.perfil != PerfilUsuarioEnum.ADMIN:
        resp_filter = current_user.responsavel_id

    itens, resumo = gerar_relatorio_gerencial(
        db=db,
        mes=mes,
        ano=ano,
        contabilidade_id=contabilidade_id,
        responsavel_id=resp_filter,
    )
    if formato == "pdf":
        content = exportar_relatorio_gerencial_pdf(itens, resumo, mes, ano)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="Terceirize_Relatorio_{mes:02d}-{ano}.pdf"'},
        )
    content = exportar_relatorio_gerencial_xlsx(itens, resumo, mes, ano)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="Terceirize_Relatorio_{mes:02d}-{ano}.xlsx"'},
    )


# --- MUNICÍPIOS ---
@router.get("/municipios", response_model=list[MunicipioOut])
def listar_municipios(
    apenas_ativos: bool = Query(default=True),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
) -> list[Municipio]:
    stmt = select(Municipio)
    if apenas_ativos:
        stmt = stmt.where(Municipio.ativo.is_(True))
    return list(db.scalars(stmt.order_by(Municipio.nome)).all())


@router.post("/municipios", response_model=MunicipioOut, status_code=status.HTTP_201_CREATED)
def criar_municipio(
    payload: MunicipioCreate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> Municipio:
    if db.scalar(select(Municipio).where(Municipio.nome == payload.nome.strip())):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Município já cadastrado.")
    obj = Municipio(
        nome=payload.nome.strip(),
        uf=payload.uf.upper().strip() if payload.uf else None,
        dia_vencimento_iss=payload.dia_vencimento_iss,
        regra_feriado_iss=payload.regra_feriado_iss,
        ativo=True,
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.patch("/municipios/{municipio_id}", response_model=MunicipioOut)
def atualizar_municipio(
    municipio_id: uuid.UUID,
    payload: MunicipioUpdate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> Municipio:
    obj = db.get(Municipio, municipio_id)
    if not obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Município não encontrado.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/contabilidades/{contabilidade_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_contabilidade(
    contabilidade_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> None:
    obj = db.get(Contabilidade, contabilidade_id)
    if not obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contabilidade não encontrada.")
    db.delete(obj)
    db.commit()


# --- UPLOAD E BAIXA AUTOMÁTICA DE GUIAS PDF ---
@router.post("/anexos/upload-guia")
async def upload_guia_pdf(
    arquivo: UploadFile = File(...),
    mes: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    ano: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    empresa_id: uuid.UUID | None = Query(default=None),
    chave_obrigacao: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    content = await arquivo.read()
    res = processar_upload_guia(
        db=db,
        nome_arquivo=arquivo.filename or "guia.pdf",
        file_bytes=content,
        mes=mes,
        ano=ano,
        usuario=current_user,
        empresa_id_forcado=empresa_id,
        chave_obrigacao_forcada=chave_obrigacao,
    )
    return {
        "anexo_id": str(res.anexo_id),
        "reconhecido_auto": res.reconhecido_auto,
        "conferencia_manual": res.conferencia_manual,
        "empresa_id": str(res.empresa_id) if res.empresa_id else None,
        "empresa_nome": res.empresa_nome,
        "chave_obrigacao": res.chave_obrigacao,
        "obrigacao_label": res.obrigacao_label,
        "baixa_realizada": res.baixa_realizada,
        "email_disparado": res.email_disparado,
        "mensagem": res.mensagem,
    }


@router.get("/anexos/pendentes")
def listar_anexos_pendentes(
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    lista = list(
        db.scalars(select(Anexo).where(Anexo.conferencia_manual.is_(True)).order_by(Anexo.criado_em)).all()
    )
    return [
        {
            "id": str(a.id),
            "nome_arquivo": a.nome_arquivo,
            "empresa_id": str(a.empresa_id) if a.empresa_id else None,
            "chave_obrigacao": a.chave_obrigacao,
            "criado_em": a.criado_em.isoformat(),
        }
        for a in lista
    ]
