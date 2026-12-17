from io import BytesIO

import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.services.prazo_service import ItemObrigacaoStatus

STATUS_LABELS_PT = {
    "concluido": "Concluído (OK)",
    "no_prazo": "No Prazo",
    "atencao": "Prazo Interno",
    "atrasado": "Em Atraso",
    "sem_prazo": "Em Aberto",
}


def exportar_relatorio_gerencial_xlsx(
    itens: list[ItemObrigacaoStatus],
    resumo: dict[str, int],
    mes: int,
    ano: int,
) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Relatorio_{mes:02d}-{ano}"

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws["A1"] = f"TERCEIRIZE — RELATÓRIO GERENCIAL ({mes:02d}/{ano})"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = (
        f"Total: {resumo['total']} | Concluídas: {resumo['concluido']} | "
        f"No Prazo: {resumo['no_prazo']} | Prazo Interno: {resumo['atencao']} | "
        f"Em Atraso: {resumo['atrasado']}"
    )

    headers = [
        "Empresa",
        "CNPJ",
        "Regime",
        "Contabilidade",
        "Operacional",
        "Grupo",
        "Obrigação / Imposto",
        "Prazo Interno",
        "Venc. Legal",
        "Status",
        "Valor / Baixa",
    ]
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font

    for r_idx, item in enumerate(itens, start=5):
        vals = [
            item.razao_social,
            item.cnpj,
            item.regime_label,
            item.contabilidade_nome,
            item.responsavel_nome,
            item.grupo,
            item.label,
            item.data_prazo_interno.strftime("%d/%m/%Y") if item.data_prazo_interno else "-",
            item.data_vencimento_legal.strftime("%d/%m/%Y") if item.data_vencimento_legal else "-",
            STATUS_LABELS_PT.get(item.prazo_status, item.prazo_status),
            "" if item.valor is None else str(item.valor),
        ]
        for c_idx, v in enumerate(vals, start=1):
            ws.cell(row=r_idx, column=c_idx, value=v)

    for col_idx in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 20

    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def exportar_relatorio_gerencial_pdf(
    itens: list[ItemObrigacaoStatus],
    resumo: dict[str, int],
    mes: int,
    ano: int,
) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=24,
        rightMargin=24,
        topMargin=24,
        bottomMargin=24,
    )
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>Terceirize — Relatório Gerencial de Rotinas ({mes:02d}/{ano})</b>", styles["Title"]),
        Spacer(1, 6),
        Paragraph(
            f"Total: <b>{resumo['total']}</b> &nbsp;|&nbsp; "
            f"Concluídas: <b>{resumo['concluido']}</b> &nbsp;|&nbsp; "
            f"No Prazo: <b>{resumo['no_prazo']}</b> &nbsp;|&nbsp; "
            f"Prazo Interno: <b>{resumo['atencao']}</b> &nbsp;|&nbsp; "
            f"Em Atraso: <b>{resumo['atrasado']}</b>",
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]

    data = [
        ["Empresa", "Contabilidade", "Operacional", "Obrigação", "Prazo Int.", "Venc. Legal", "Status"]
    ]
    for item in itens[:500]:
        data.append(
            [
                item.razao_social[:28],
                item.contabilidade_nome[:16],
                item.responsavel_nome[:16],
                item.label[:24],
                item.data_prazo_interno.strftime("%d/%m/%Y") if item.data_prazo_interno else "-",
                item.data_vencimento_legal.strftime("%d/%m/%Y") if item.data_vencimento_legal else "-",
                STATUS_LABELS_PT.get(item.prazo_status, item.prazo_status),
            ]
        )

    tbl = Table(data, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)
    return buf.getvalue()
