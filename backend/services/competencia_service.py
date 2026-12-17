from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import (
    Anexo,
    Competencia,
    Empresa,
    PerfilUsuarioEnum,
    RegimeCampo,
    StatusCompetenciaEnum,
    Usuario,
)
from backend.services.audit import registrar_auditoria, serialize_for_audit
from backend.services.prazo_service import is_obrigacao_concluida


def validar_campos_obrigatorios(
    db: Session, empresa: Empresa, dados_especificos: dict[str, Any]
) -> None:
    campos = db.scalars(
        select(RegimeCampo).where(
            RegimeCampo.regime == empresa.regime,
            RegimeCampo.ativo.is_(True),
            RegimeCampo.obrigatorio.is_(True),
        )
    ).all()
    faltantes = [
        c.label
        for c in campos
        if dados_especificos.get(c.chave) is None or str(dados_especificos.get(c.chave)).strip() == ""
    ]
    if faltantes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Campos obrigatórios do regime não preenchidos: {', '.join(faltantes)}",
        )


def validar_anexos_obrigatorios(
    db: Session,
    empresa: Empresa,
    mes: int,
    ano: int,
    dados_especificos: dict[str, Any],
) -> None:
    campos_anexo = db.scalars(
        select(RegimeCampo).where(
            RegimeCampo.regime == empresa.regime,
            RegimeCampo.ativo.is_(True),
            RegimeCampo.exige_anexo_baixa.is_(True),
        )
    ).all()
    if not campos_anexo:
        return

    comp = db.scalar(
        select(Competencia).where(
            Competencia.empresa_id == empresa.id,
            Competencia.mes == mes,
            Competencia.ano == ano,
        )
    )
    anexos_chaves: set[str] = set()
    if comp:
        anexos_chaves = {
            a.chave_obrigacao
            for a in db.scalars(
                select(Anexo).where(Anexo.competencia_id == comp.id, Anexo.chave_obrigacao.is_not(None))
            ).all()
            if a.chave_obrigacao
        }

    faltando_anexo = [
        c.label
        for c in campos_anexo
        if is_obrigacao_concluida(dados_especificos.get(c.chave)) and c.chave not in anexos_chaves
    ]
    if faltando_anexo:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Para dar baixa em {', '.join(faltando_anexo)}, é obrigatório anexar o documento.",
        )


def upsert_competencia(
    db: Session,
    empresa: Empresa,
    mes: int,
    ano: int,
    dados_especificos: dict[str, Any],
    usuario: Usuario | None,
    validar_obrigatorios: bool = True,
    validar_anexos: bool = True,
) -> Competencia:
    if validar_obrigatorios:
        validar_campos_obrigatorios(db, empresa, dados_especificos)
    if validar_anexos:
        validar_anexos_obrigatorios(db, empresa, mes, ano, dados_especificos)

    comp = db.scalar(
        select(Competencia).where(
            Competencia.empresa_id == empresa.id,
            Competencia.mes == mes,
            Competencia.ano == ano,
        )
    )
    usuario_id = usuario.id if usuario else None

    if comp is not None:
        if comp.status == StatusCompetenciaEnum.FECHADA:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Competência {mes:02d}/{ano} está fechada e não pode ser editada.",
            )
        antes = serialize_for_audit(comp)
        merged = dict(comp.dados_especificos or {})
        merged.update(dados_especificos)
        comp.dados_especificos = merged
        db.flush()
        registrar_auditoria(
            db, usuario_id, "competencia", comp.id, "ATUALIZAR", antes, serialize_for_audit(comp)
        )
        return comp

    comp = Competencia(
        empresa_id=empresa.id,
        mes=mes,
        ano=ano,
        status=StatusCompetenciaEnum.ABERTA,
        dados_especificos=dict(dados_especificos),
    )
    db.add(comp)
    db.flush()
    registrar_auditoria(db, usuario_id, "competencia", comp.id, "CRIAR", None, serialize_for_audit(comp))
    return comp


def fechar_competencia(db: Session, comp: Competencia, usuario: Usuario) -> Competencia:
    if comp.status == StatusCompetenciaEnum.FECHADA:
        return comp
    antes = serialize_for_audit(comp)
    comp.status = StatusCompetenciaEnum.FECHADA
    comp.fechada_por = usuario.id
    comp.fechada_em = datetime.now(timezone.utc)
    db.flush()
    registrar_auditoria(
        db, usuario.id, "competencia", comp.id, "FECHAR", antes, serialize_for_audit(comp)
    )
    return comp


def reabrir_competencia(db: Session, comp: Competencia, usuario: Usuario) -> Competencia:
    if usuario.perfil != PerfilUsuarioEnum.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Somente administradores podem reabrir uma competência fechada.",
        )
    if comp.status == StatusCompetenciaEnum.ABERTA:
        return comp
    antes = serialize_for_audit(comp)
    comp.status = StatusCompetenciaEnum.ABERTA
    comp.fechada_por = None
    comp.fechada_em = None
    db.flush()
    registrar_auditoria(
        db, usuario.id, "competencia", comp.id, "REABRIR", antes, serialize_for_audit(comp)
    )
    return comp
