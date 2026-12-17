from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
import re
from typing import Any
import uuid

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import (
    Competencia,
    Empresa,
    RegimeCampo,
    RegimeEnum,
    StatusEmpresaEnum,
    TipoCampoEnum,
    Usuario,
    normalize_regime,
)
from backend.services.audit import registrar_auditoria, serialize_for_audit
from backend.services.competencia_service import upsert_competencia
from backend.services.validators import format_cnpj, only_digits, slugify_key
from backend.services.vencimentos_padrao import REGRAS_VENCIMENTOS_PADRAO

FIXED_CADASTRAL_MAP: dict[str, str] = {
    "COD": "codigo",
    "EMPRESA": "razao_social",
    "CNPJ": "cnpj",
    "TRIBUTAÇÃO": "regime",
    "MUNICIPIO": "municipio",
    "MUNICÍPIO": "municipio",
    "VENCIMENTO ISS": "vencimento_iss",
    "POSSUI I.E?": "possui_ie",
    "TIPO DE NOTAS": "tipo_notas",
    "OBSERVAÇÕES": "observacoes",
    "RESPONSÁVEL OPERACIONAL": "responsavel",
}

ANNUAL_GROUP = "OBRIGAÇÕES ACESSÓRIAS ANUAIS"


@dataclass
class ColunaMapeada:
    col_index: int
    label: str
    chave: str
    grupo: str
    is_cadastral: bool
    cadastral_attr: str | None = None


@dataclass
class RelatorioImportacao:
    empresas_criadas: int = 0
    empresas_atualizadas: int = 0
    competencias_salvas: int = 0
    campos_registrados: int = 0
    linhas_ignoradas: int = 0
    inconsistencias: list[dict[str, Any]] = field(default_factory=list)


def _resolve_grupo_reorganizado(chave: str, grp_original: str) -> str:
    """Aplica a reorganização de abas/grupos solicitada pelo cliente."""
    if chave in ("alq_icms", "alq_iss"):
        return "ALÍQUOTAS ESTADUAIS/MUNICIPAIS"
    if chave in ("cnd", "regerar_contabil"):
        return "CERTIDÕES / CONTÁBIL"
    if chave in ("ecac", "pgfn", "sat"):
        return "PARCELAMENTOS"
    return grp_original if grp_original != "Cadastral" else "Operacional"


def parse_sheet_columns(ws) -> list[ColunaMapeada]:
    """Lê as linhas 1 e 2 da planilha para resolver cabeçalhos e grupos operacionais."""
    row1 = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
    row2 = [ws.cell(row=2, column=c).value for c in range(1, ws.max_column + 1)]

    # Propaga o último grupo não nulo da linha 2 (células mescladas)
    grupos: list[str] = []
    current_group = "Geral"
    for r1, r2 in zip(row1, row2):
        r2_str = str(r2).strip() if r2 is not None and str(r2).strip() else None
        if r2_str:
            if r2_str.upper().startswith("ALQ."):
                current_group = "ALÍQUOTAS ESTADUAIS/MUNICIPAIS"
            else:
                current_group = r2_str
        elif r1 is not None and str(r1).strip().upper() in FIXED_CADASTRAL_MAP:
            current_group = "Cadastral"
        grupos.append(current_group)

    cols: list[ColunaMapeada] = []
    seen_keys: set[str] = set()
    for idx, (r1, r2, grp) in enumerate(zip(row1, row2, grupos), start=1):
        r1_str = str(r1).strip() if r1 is not None and str(r1).strip() else ""
        r2_str = str(r2).strip() if r2 is not None and str(r2).strip() else ""

        # Se linha 1 estiver vazia ou for 'INF.ALQ' com sub-rótulo na linha 2
        if r1_str.upper() == "INF.ALQ" and r2_str:
            label = r2_str
        elif not r1_str and r2_str:
            label = r2_str
        else:
            label = r1_str

        if not label:
            continue

        upper_label = label.upper()
        if upper_label in FIXED_CADASTRAL_MAP:
            attr = FIXED_CADASTRAL_MAP[upper_label]
            cols.append(
                ColunaMapeada(
                    col_index=idx,
                    label=label,
                    chave=attr,
                    grupo="Cadastral",
                    is_cadastral=True,
                    cadastral_attr=attr,
                )
            )
            continue

        chave = slugify_key(label)
        if chave in seen_keys:
            chave = f"{chave}_{idx}"
        seen_keys.add(chave)

        cols.append(
            ColunaMapeada(
                col_index=idx,
                label=label,
                chave=chave,
                grupo=_resolve_grupo_reorganizado(chave, grp),
                is_cadastral=False,
            )
        )
    return cols


def ensure_regime_campos_from_sheet(
    db: Session, regime: RegimeEnum, cols: list[ColunaMapeada]
) -> int:
    created = 0
    existing = {
        c.chave: c
        for c in db.scalars(select(RegimeCampo).where(RegimeCampo.regime == regime)).all()
    }
    ordem = 1
    has_impostos = False
    for col in cols:
        if col.is_cadastral:
            continue
        if col.grupo == "IMPOSTOS":
            has_impostos = True
        regra = REGRAS_VENCIMENTOS_PADRAO.get(col.chave, {})
        if col.chave not in existing:
            campo = RegimeCampo(
                regime=regime,
                grupo=col.grupo,
                chave=col.chave,
                label=col.label,
                tipo=TipoCampoEnum.TEXTO,
                obrigatorio=False,
                ordem=ordem,
                mes_offset=regra.get("mes_offset", 1),
                tipo_vencimento=regra.get("tipo_vencimento", "dia_fixo"),
                dia_vencimento_legal=regra.get("dia_vencimento_legal"),
                dia_util_n=regra.get("dia_util_n"),
                mes_anual=regra.get("mes_anual"),
                regra_feriado=regra.get("regra_feriado", "posterga"),
                prazo_legal_texto=regra.get("prazo_legal_texto"),
                antecedencia_dias=5,
                exige_anexo_baixa=regra.get("exige_anexo_baixa", False),
                dispara_email_cliente=regra.get("dispara_email_cliente", False),
                palavras_chave_pdf=regra.get("palavras_chave_pdf"),
                ativo=True,
            )
            db.add(campo)
            existing[col.chave] = campo
            created += 1
        else:
            campo_ex = existing[col.chave]
            if campo_ex.grupo != col.grupo:
                campo_ex.grupo = col.grupo
            if regra and campo_ex.dia_vencimento_legal is None and campo_ex.tipo_vencimento == "dia_fixo":
                for k, v in regra.items():
                    setattr(campo_ex, k, v)
        ordem += 1

    if has_impostos and "aliquota_geral" not in existing:
        campo_alq = RegimeCampo(
            regime=regime,
            grupo="IMPOSTOS",
            chave="aliquota_geral",
            label="Alíquota Geral",
            tipo=TipoCampoEnum.TEXTO,
            obrigatorio=False,
            ordem=ordem,
            antecedencia_dias=5,
            ativo=True,
        )
        db.add(campo_alq)
        created += 1

    db.flush()
    return created


def _is_row_empty(values: list[Any]) -> bool:
    return all(v is None or str(v).strip() == "" for v in values)


def importar_planilha_excel(
    db: Session,
    file_bytes: bytes,
    mes: int,
    ano: int,
    usuario: Usuario | None = None,
) -> RelatorioImportacao:
    wb = openpyxl.load_workbook(BytesIO(file_bytes), data_only=True)
    relatorio = RelatorioImportacao()
    cnpjs_vistos_na_importacao: dict[str, str] = {}

    for sheet_name in wb.sheetnames:
        regime_aba = normalize_regime(sheet_name)
        if regime_aba is None:
            relatorio.inconsistencias.append(
                {
                    "aba": sheet_name,
                    "linha": 0,
                    "motivo": f"Aba '{sheet_name}' não corresponde a nenhum regime conhecido.",
                }
            )
            continue

        ws = wb[sheet_name]
        cols = parse_sheet_columns(ws)
        relatorio.campos_registrados += ensure_regime_campos_from_sheet(db, regime_aba, cols)

        # Dados começam na linha 3 (linhas 1 e 2 são cabeçalhos)
        for row_idx in range(3, ws.max_row + 1):
            row_vals = [ws.cell(row=row_idx, column=c.col_index).value for c in cols]
            if _is_row_empty(row_vals):
                continue

            cadastral_data: dict[str, Any] = {}
            dados_especificos: dict[str, Any] = {}

            for col, val in zip(cols, row_vals):
                clean_val = val.strip() if isinstance(val, str) else val
                if clean_val == "":
                    clean_val = None
                if col.is_cadastral and col.cadastral_attr:
                    cadastral_data[col.cadastral_attr] = clean_val
                else:
                    dados_especificos[col.chave] = clean_val

            razao_social = cadastral_data.get("razao_social")
            raw_cnpj = cadastral_data.get("cnpj")

            if not razao_social:
                relatorio.linhas_ignoradas += 1
                relatorio.inconsistencias.append(
                    {"aba": sheet_name, "linha": row_idx, "motivo": "Razão social (EMPRESA) vazia."}
                )
                continue

            digits = only_digits(str(raw_cnpj) if raw_cnpj is not None else "")
            if len(digits) != 14:
                relatorio.linhas_ignoradas += 1
                relatorio.inconsistencias.append(
                    {
                        "aba": sheet_name,
                        "linha": row_idx,
                        "empresa": str(razao_social),
                        "motivo": f"CNPJ inválido ou vazio: '{raw_cnpj}'.",
                    }
                )
                continue

            cnpj_fmt = format_cnpj(digits)
            if cnpj_fmt in cnpjs_vistos_na_importacao:
                relatorio.inconsistencias.append(
                    {
                        "aba": sheet_name,
                        "linha": row_idx,
                        "empresa": str(razao_social),
                        "cnpj": cnpj_fmt,
                        "motivo": f"CNPJ duplicado na planilha (já visto na aba '{cnpjs_vistos_na_importacao[cnpj_fmt]}').",
                    }
                )
                relatorio.linhas_ignoradas += 1
                continue
            cnpjs_vistos_na_importacao[cnpj_fmt] = sheet_name

            regime_linha = normalize_regime(str(cadastral_data.get("regime") or "")) or regime_aba

            empresa = db.scalar(select(Empresa).where(Empresa.cnpj == cnpj_fmt))
            if empresa is None:
                empresa = Empresa(
                    codigo=str(cadastral_data.get("codigo")) if cadastral_data.get("codigo") is not None else None,
                    razao_social=str(razao_social),
                    cnpj=cnpj_fmt,
                    regime=regime_linha,
                    municipio=cadastral_data.get("municipio"),
                    vencimento_iss=str(cadastral_data.get("vencimento_iss"))
                    if cadastral_data.get("vencimento_iss") is not None
                    else None,
                    possui_ie=cadastral_data.get("possui_ie"),
                    tipo_notas=cadastral_data.get("tipo_notas"),
                    responsavel=cadastral_data.get("responsavel"),
                    observacoes=cadastral_data.get("observacoes"),
                    status=StatusEmpresaEnum.ATIVA,
                )
                db.add(empresa)
                db.flush()
                registrar_auditoria(
                    db,
                    usuario.id if usuario else None,
                    "empresa",
                    empresa.id,
                    "CRIAR",
                    None,
                    serialize_for_audit(empresa),
                )
                relatorio.empresas_criadas += 1
            else:
                antes = serialize_for_audit(empresa)
                for attr in (
                    "codigo",
                    "razao_social",
                    "municipio",
                    "vencimento_iss",
                    "possui_ie",
                    "tipo_notas",
                    "responsavel",
                    "observacoes",
                ):
                    if cadastral_data.get(attr) is not None:
                        setattr(empresa, attr, str(cadastral_data[attr]) if attr in ("codigo", "vencimento_iss") else cadastral_data[attr])
                empresa.regime = regime_linha
                db.flush()
                registrar_auditoria(
                    db,
                    usuario.id if usuario else None,
                    "empresa",
                    empresa.id,
                    "ATUALIZAR",
                    antes,
                    serialize_for_audit(empresa),
                )
                relatorio.empresas_atualizadas += 1

            upsert_competencia(
                db=db,
                empresa=empresa,
                mes=mes,
                ano=ano,
                dados_especificos=dados_especificos,
                usuario=usuario,
                validar_obrigatorios=False,
            )
            relatorio.competencias_salvas += 1

    db.commit()
    return relatorio


def sanitize_filename_part(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip())
    return cleaned.strip("_") or "Empresa"


def build_empresa_export_filename(razao_social: str, mes: int, ano: int) -> str:
    safe_name = sanitize_filename_part(razao_social)
    return f"Terceirize_{safe_name}_{mes:02d}-{ano}.xlsx"


def exportar_empresa_competencia_xlsx(
    db: Session,
    empresa: Empresa,
    mes: int,
    ano: int,
) -> tuple[bytes, str]:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"{mes:02d}-{ano}"

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    sub_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=12)
    section_font = Font(color="0F172A", bold=True, size=10)

    ws.merge_cells("A1:C1")
    ws["A1"] = f"TERCEIRIZE GESTÃO CONTÁBIL — COMPETÊNCIA {mes:02d}/{ano}"
    ws["A1"].fill = header_fill
    ws["A1"].font = header_font
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28

    cadastral_rows = [
        ("Código", empresa.codigo or "-"),
        ("Razão Social", empresa.razao_social),
        ("CNPJ", empresa.cnpj),
        ("Regime", empresa.regime.label),
        ("Município", empresa.municipio or "-"),
        ("Vencimento ISS", empresa.vencimento_iss or "-"),
        ("Possui I.E?", empresa.possui_ie or "-"),
        ("Tipo de Notas", empresa.tipo_notas or "-"),
        ("Responsável", empresa.responsavel or "-"),
        ("Status", empresa.status.value.capitalize()),
    ]
    row_cursor = 3
    ws.cell(row=row_cursor, column=1, value="DADOS CADASTRAIS").font = section_font
    ws.cell(row=row_cursor, column=1).fill = sub_fill
    ws.cell(row=row_cursor, column=2).fill = sub_fill
    row_cursor += 1

    for label, val in cadastral_rows:
        ws.cell(row=row_cursor, column=1, value=label).font = Font(bold=True)
        ws.cell(row=row_cursor, column=2, value=val)
        row_cursor += 1

    comp = db.scalar(
        select(Competencia).where(
            Competencia.empresa_id == empresa.id,
            Competencia.mes == mes,
            Competencia.ano == ano,
        )
    )
    campos = list(
        db.scalars(
            select(RegimeCampo)
            .where(RegimeCampo.regime == empresa.regime, RegimeCampo.ativo.is_(True))
            .order_by(RegimeCampo.grupo, RegimeCampo.ordem, RegimeCampo.label)
        ).all()
    )

    row_cursor += 1
    ws.cell(row=row_cursor, column=1, value="DADOS DO REGIME / COMPETÊNCIA").font = section_font
    ws.cell(
        row=row_cursor,
        column=2,
        value=f"Status: {comp.status.value.upper() if comp else 'NÃO INICIADA'}",
    ).font = section_font
    for c in (1, 2, 3):
        ws.cell(row=row_cursor, column=c).fill = sub_fill
    row_cursor += 1

    ws.cell(row=row_cursor, column=1, value="Grupo").font = Font(bold=True)
    ws.cell(row=row_cursor, column=2, value="Campo").font = Font(bold=True)
    ws.cell(row=row_cursor, column=3, value="Valor").font = Font(bold=True)
    row_cursor += 1

    dados = comp.dados_especificos if comp else {}
    preenchidos = 0
    for campo in campos:
        val = dados.get(campo.chave)
        if val is not None and str(val).strip() != "":
            preenchidos += 1
        ws.cell(row=row_cursor, column=1, value=campo.grupo)
        ws.cell(row=row_cursor, column=2, value=campo.label)
        ws.cell(row=row_cursor, column=3, value="" if val is None else val)
        row_cursor += 1

    row_cursor += 1
    ws.cell(row=row_cursor, column=1, value="TOTAIS").font = Font(bold=True)
    ws.cell(row=row_cursor, column=2, value=f"Campos preenchidos: {preenchidos} / {len(campos)}")

    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 38
    ws.column_dimensions["C"].width = 32

    output = BytesIO()
    wb.save(output)
    filename = build_empresa_export_filename(empresa.razao_social, mes, ano)
    return output.getvalue(), filename


def exportar_empresas_filtradas_xlsx(db: Session, empresas: list[Empresa]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Empresas"

    headers = [
        "Código",
        "Razão Social",
        "CNPJ",
        "Regime",
        "Município",
        "Vencimento ISS",
        "Possui I.E?",
        "Tipo de Notas",
        "Responsável",
        "Status",
        "Observações",
    ]
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font

    for row_idx, emp in enumerate(empresas, start=2):
        values = [
            emp.codigo or "",
            emp.razao_social,
            emp.cnpj,
            emp.regime.label,
            emp.municipio or "",
            emp.vencimento_iss or "",
            emp.possui_ie or "",
            emp.tipo_notas or "",
            emp.responsavel or "",
            emp.status.value,
            emp.observacoes or "",
        ]
        for col_idx, val in enumerate(values, start=1):
            ws.cell(row=row_idx, column=col_idx, value=val)

    for col_idx in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 22

    output = BytesIO()
    wb.save(output)
    return output.getvalue()
