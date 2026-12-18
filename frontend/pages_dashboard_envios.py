from collections import defaultdict
from datetime import date
import uuid

from nicegui import app, ui
from sqlalchemy import desc, func, select

from backend.core.config import get_settings
from backend.core.database import SessionLocal
from backend.models import (
    Anexo,
    Competencia,
    Contabilidade,
    Empresa,
    RegimeCampo,
    RegimeEnum,
    ResponsavelOperacional,
    StatusEmpresaEnum,
)
from backend.services.prazo_service import gerar_relatorio_gerencial
from backend.services.report_service import (
    exportar_relatorio_gerencial_pdf,
    exportar_relatorio_gerencial_xlsx,
)
from frontend.theme import MESES_PT, app_shell


def register_dashboard_envios_pages() -> None:
    @ui.page("/")
    def admin_dashboard_page() -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return

        if user_info.get("perfil") != "admin":
            ui.navigate.to("/meu-painel")
            return

        state = {"mes": date.today().month, "ano": date.today().year}

        with app_shell("/", "Dashboard Gerencial"):
            # Barra superior de competência e ações rápidas
            with ui.card().classes("w-full p-4 shadow-sm border border-slate-200 rounded-xl"):
                with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
                    with ui.row().classes("items-center gap-3"):
                        ui.icon("calendar_month", size="sm").classes("text-blue-600")
                        ui.label("Competência de Referência:").classes("text-sm font-semibold text-slate-700")
                        mes_sel = ui.select(MESES_PT, value=state["mes"]).props("outlined dense").classes("w-40")
                        ano_num = (
                            ui.number(value=state["ano"], min=2000, max=2100, step=1)
                            .props("outlined dense")
                            .classes("w-24")
                        )
                    with ui.row().classes("items-center gap-2"):
                        ui.button(
                            "Relatório Geral (PDF)",
                            icon="picture_as_pdf",
                            on_click=lambda: _export_geral("pdf"),
                        ).props("outline no-caps color=primary dense")
                        ui.button(
                            "Relatório Geral (Excel)",
                            icon="table_view",
                            on_click=lambda: _export_geral("xlsx"),
                        ).props("outline no-caps color=primary dense")
                        ui.button(
                            "Baixa por PDF",
                            icon="upload_file",
                            on_click=lambda: ui.navigate.to("/baixa-guias"),
                        ).props("no-caps color=primary dense")

            kpi_container = ui.row().classes("w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4")
            alerts_container = ui.column().classes("w-full gap-2")
            cont_header = ui.row().classes("w-full items-center justify-between mt-2")
            with cont_header:
                ui.label("Visão por Contabilidade").classes("text-lg font-bold text-slate-800")
                ui.label("Clique em uma contabilidade para gerenciar suas empresas").classes(
                    "text-xs text-slate-500"
                )
            cont_grid = ui.row().classes("w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4")

            with ui.row().classes("w-full items-center justify-between mt-4"):
                ui.label("Empresas Monitoradas").classes("text-lg font-bold text-slate-800")
                ui.button(
                    "Abrir menu Empresas →",
                    on_click=lambda: ui.navigate.to("/empresas"),
                ).props("flat dense no-caps color=primary")
            empresas_box = ui.column().classes("w-full gap-2")

            def _export_geral(formato: str) -> None:
                mes, ano = int(state["mes"]), int(state["ano"])
                with SessionLocal() as db:
                    itens, resumo = gerar_relatorio_gerencial(db=db, mes=mes, ano=ano)
                if formato == "pdf":
                    content = exportar_relatorio_gerencial_pdf(itens, resumo, mes, ano)
                    ui.download(content, f"Terceirize_Dashboard_{mes:02d}-{ano}.pdf")
                else:
                    content = exportar_relatorio_gerencial_xlsx(itens, resumo, mes, ano)
                    ui.download(content, f"Terceirize_Dashboard_{mes:02d}-{ano}.xlsx")
                ui.notify(f"Relatório {formato.upper()} exportado!", type="positive")

            def refresh_dashboard() -> None:
                kpi_container.clear()
                alerts_container.clear()
                cont_grid.clear()
                empresas_box.clear()

                mes, ano = int(state["mes"]), int(state["ano"])
                with SessionLocal() as db:
                    total_empresas = (
                        db.scalar(
                            select(func.count(Empresa.id)).where(Empresa.status == StatusEmpresaEnum.ATIVA)
                        )
                        or 0
                    )
                    pendentes_pdf = (
                        db.scalar(
                            select(func.count(Anexo.id)).where(Anexo.conferencia_manual.is_(True))
                        )
                        or 0
                    )
                    contabilidades = list(
                        db.scalars(
                            select(Contabilidade)
                            .where(Contabilidade.ativo.is_(True))
                            .order_by(Contabilidade.nome)
                        ).all()
                    )
                    empresas_ativas = list(
                        db.scalars(select(Empresa).where(Empresa.status == StatusEmpresaEnum.ATIVA)).all()
                    )
                    resp_map = {
                        r.id: r.nome for r in db.scalars(select(ResponsavelOperacional)).all()
                    }
                    comp_map = {
                        c.empresa_id: c
                        for c in db.scalars(
                            select(Competencia).where(
                                Competencia.mes == mes,
                                Competencia.ano == ano,
                            )
                        ).all()
                    }
                    itens, resumo = gerar_relatorio_gerencial(db=db, mes=mes, ano=ano)

                pct_geral = round((resumo["concluido"] / resumo["total"]) * 100, 1) if resumo["total"] else 0.0
                settings = get_settings()

                with kpi_container:
                    cards_data = [
                        ("Empresas Ativas", str(total_empresas), f"{len(contabilidades)} contabilidade(s)", "#1E293B", "business"),
                        ("Entregas Concluídas", f"{pct_geral}%", f"{resumo['concluido']} de {resumo['total']} obrigações", "#059669", "check_circle"),
                        ("Na Meta Interna", str(resumo["atencao"]), "Próximas do vencimento", "#D97706", "schedule"),
                        ("Em Atraso Legal", str(resumo["atrasado"]), "Exigem ação imediata", "#DC2626", "warning"),
                    ]
                    for title_c, value_c, sub_c, color_c, icon_c in cards_data:
                        with ui.card().classes("p-4 shadow-sm border border-slate-200 rounded-xl bg-white"):
                            with ui.row().classes("w-full items-center justify-between"):
                                ui.label(title_c).classes("text-xs font-semibold text-slate-500 uppercase")
                                ui.icon(icon_c, size="sm").style(f"color: {color_c};")
                            ui.label(value_c).classes("text-2xl font-bold text-slate-800 mt-1")
                            ui.label(sub_c).classes("text-xs text-slate-500 mt-1")

                with alerts_container:
                    if resumo["atrasado"] > 0:
                        with ui.card().classes(
                            "w-full p-3 bg-red-50 border border-red-200 rounded-xl cursor-pointer"
                        ).on("click", lambda: ui.navigate.to("/empresas")):
                            with ui.row().classes("items-center justify-between w-full"):
                                with ui.row().classes("items-center gap-2"):
                                    ui.icon("error", color="negative")
                                    ui.label(
                                        f"Atenção: {resumo['atrasado']} obrigação(ões) com vencimento legal ultrapassado em {mes:02d}/{ano}."
                                    ).classes("text-sm font-semibold text-red-900")
                                ui.label("Ver em Empresas →").classes("text-xs font-bold text-red-700")

                    if pendentes_pdf > 0:
                        with ui.card().classes(
                            "w-full p-3 bg-amber-50 border border-amber-200 rounded-xl cursor-pointer"
                        ).on("click", lambda: ui.navigate.to("/baixa-guias")):
                            with ui.row().classes("items-center justify-between w-full"):
                                with ui.row().classes("items-center gap-2"):
                                    ui.icon("picture_as_pdf", color="warning")
                                    ui.label(
                                        f"{pendentes_pdf} guia(s) PDF aguardando Conferência Manual."
                                    ).classes("text-sm font-semibold text-amber-900")
                                ui.label("Conferir agora →").classes("text-xs font-bold text-amber-800")

                    if not settings.NOTIFICATIONS_ENABLED:
                        with ui.card().classes(
                            "w-full p-3 bg-slate-100 border border-slate-200 rounded-xl cursor-pointer"
                        ).on("click", lambda: ui.navigate.to("/envios")):
                            with ui.row().classes("items-center justify-between w-full"):
                                with ui.row().classes("items-center gap-2"):
                                    ui.icon("mail_outline", color="primary")
                                    ui.label(
                                        "Envio automático de guias por e-mail pronto (aguardando ativação do Google Workspace)."
                                    ).classes("text-xs text-slate-700")
                                ui.label("Configurar Envios →").classes("text-xs font-semibold text-blue-700")

                # Agrupa métricas por contabilidade
                emp_count_by_cont: dict[str, int] = {}
                for e in empresas_ativas:
                    key = str(e.contabilidade_id) if e.contabilidade_id else "sem_cont"
                    emp_count_by_cont[key] = emp_count_by_cont.get(key, 0) + 1

                stats_by_cont: dict[str, dict[str, int]] = {}
                emp_to_cont = {str(e.id): (str(e.contabilidade_id) if e.contabilidade_id else "sem_cont") for e in empresas_ativas}
                for item in itens:
                    c_key = emp_to_cont.get(str(item.empresa_id), "sem_cont")
                    st = stats_by_cont.setdefault(
                        c_key, {"total": 0, "concluido": 0, "atrasado": 0, "atencao": 0}
                    )
                    st["total"] += 1
                    if item.concluido:
                        st["concluido"] += 1
                    elif item.prazo_status == "atrasado":
                        st["atrasado"] += 1
                    elif item.prazo_status == "atencao":
                        st["atencao"] += 1

                with cont_grid:
                    if not contabilidades and not emp_count_by_cont.get("sem_cont"):
                        with ui.card().classes("col-span-full p-8 items-center text-center bg-white"):
                            ui.icon("apartment", size="xl").classes("text-slate-300")
                            ui.label("Nenhuma contabilidade cadastrada ainda.").classes("text-slate-500")
                            ui.button(
                                "Cadastrar Contabilidade",
                                on_click=lambda: ui.navigate.to("/cadastros"),
                            ).props("no-caps color=primary")
                    else:
                        for cont in contabilidades:
                            ckey = str(cont.id)
                            n_emp = emp_count_by_cont.get(ckey, 0)
                            st = stats_by_cont.get(ckey, {"total": 0, "concluido": 0, "atrasado": 0, "atencao": 0})
                            pct = (st["concluido"] / st["total"]) if st["total"] else 0.0
                            pct_txt = round(pct * 100, 1)

                            with (
                                ui.card()
                                .classes(
                                    "p-5 shadow-sm hover:shadow-md transition-shadow cursor-pointer "
                                    "border border-slate-200 rounded-xl bg-white"
                                )
                                .on("click", lambda cid=ckey: ui.navigate.to(f"/empresas?cont={cid}"))
                            ):
                                with ui.row().classes("w-full items-start justify-between"):
                                    with ui.column().classes("gap-0"):
                                        ui.label(cont.nome).classes("text-base font-bold text-slate-800")
                                        ui.label(f"Resp.: {cont.responsavel or '-'}").classes(
                                            "text-xs text-slate-500"
                                        )
                                    ui.badge(f"{n_emp} empresa(s)", color="primary").props("outline")

                                with ui.column().classes("w-full gap-1 mt-4"):
                                    with ui.row().classes("w-full justify-between text-xs"):
                                        ui.label("Progresso do Mês").classes("text-slate-500")
                                        ui.label(f"{pct_txt}% ({st['concluido']}/{st['total']})").classes(
                                            "font-semibold text-slate-700"
                                        )
                                    ui.linear_progress(value=pct, show_value=False).props(
                                        "rounded size=8px color=positive"
                                    )

                                with ui.row().classes("w-full items-center justify-between mt-3 pt-3 border-t border-slate-100"):
                                    with ui.row().classes("gap-2"):
                                        if st["atrasado"] > 0:
                                            ui.badge(f"{st['atrasado']} atraso(s)", color="negative")
                                        if st["atencao"] > 0:
                                            ui.badge(f"{st['atencao']} atenção", color="warning")
                                        if st["atrasado"] == 0 and st["atencao"] == 0:
                                            ui.badge("Em dia", color="positive")
                                    env_txt = (
                                        f"Envio Auto ({cont.dias_antecedencia_envio}d)"
                                        if cont.envio_automatico
                                        else "Envio Manual"
                                    )
                                    ui.label(env_txt).classes("text-[11px] text-slate-400")

                        if emp_count_by_cont.get("sem_cont", 0) > 0:
                            n_sem = emp_count_by_cont["sem_cont"]
                            st = stats_by_cont.get("sem_cont", {"total": 0, "concluido": 0, "atrasado": 0, "atencao": 0})
                            with (
                                ui.card()
                                .classes(
                                    "p-5 shadow-sm hover:shadow-md transition-shadow cursor-pointer "
                                    "border border-dashed border-slate-300 rounded-xl bg-white"
                                )
                                .on("click", lambda: ui.navigate.to("/empresas?cont=sem_cont"))
                            ):
                                with ui.row().classes("w-full items-center justify-between"):
                                    ui.label("Empresas Sem Contabilidade").classes(
                                        "text-base font-bold text-slate-700"
                                    )
                                    ui.badge(f"{n_sem} empresa(s)", color="grey")
                                ui.label(
                                    f"Concluídas: {st['concluido']}/{st['total']} • Clique para vincular"
                                ).classes("text-xs text-slate-500 mt-3")

                # Seção de Empresas no Dashboard (resumo limpo + pendências + busca rápida)
                cont_name_map = {str(c.id): c.nome for c in contabilidades}
                itens_by_emp: dict[str, list] = defaultdict(list)
                for item in itens:
                    itens_by_emp[str(item.empresa_id)].append(item)

                emp_rows = []
                for e in sorted(empresas_ativas, key=lambda x: x.razao_social):
                    ek = str(e.id)
                    emp_itens = itens_by_emp.get(ek, [])
                    comp = comp_map.get(e.id)
                    pendentes = [i for i in emp_itens if not i.concluido]
                    atrasados = [i for i in pendentes if i.prazo_status == "atrasado"]
                    atencao = [i for i in pendentes if i.prazo_status == "atencao"]
                    concluidos = len(emp_itens) - len(pendentes)
                    sem_registro = comp is None or concluidos == 0

                    if atrasados:
                        s_lbl, s_col = f"{len(atrasados)} atraso(s)", "negative"
                    elif atencao:
                        s_lbl, s_col = f"{len(atencao)} atenção", "warning"
                    elif sem_registro and emp_itens:
                        s_lbl, s_col = "Sem confirmação", "grey"
                    elif not pendentes and emp_itens:
                        s_lbl, s_col = "Tudo OK", "positive"
                    else:
                        s_lbl, s_col = "No prazo", "info"

                    if not pendentes:
                        faltam_txt = "Nenhuma pendência"
                    else:
                        nomes_faltam = [i.label for i in pendentes[:2]]
                        extra = len(pendentes) - 2
                        faltam_txt = ", ".join(nomes_faltam) + (f" +{extra}" if extra > 0 else "")

                    op_nome = (
                        resp_map.get(e.responsavel_id, e.responsavel or "-")
                        if e.responsavel_id
                        else (e.responsavel or "-")
                    )

                    emp_rows.append(
                        {
                            "id": ek,
                            "razao_social": e.razao_social,
                            "cnpj": e.cnpj,
                            "contabilidade": cont_name_map.get(str(e.contabilidade_id), "-")
                            if e.contabilidade_id
                            else "-",
                            "regime": e.regime.label,
                            "regime_color": e.regime.badge_color,
                            "operacional": op_nome,
                            "progresso": f"{concluidos}/{len(emp_itens)}",
                            "faltam": faltam_txt,
                            "qtd_faltam": len(pendentes),
                            "status_label": s_lbl,
                            "status_color": s_col,
                            "pendentes_detalhe": [
                                {
                                    "grupo": p.grupo,
                                    "label": p.label,
                                    "venc_legal": p.data_vencimento_legal.strftime("%d/%m/%Y")
                                    if p.data_vencimento_legal
                                    else "-",
                                    "prazo_int": p.data_prazo_interno.strftime("%d/%m/%Y")
                                    if p.data_prazo_interno
                                    else "-",
                                }
                                for p in pendentes
                            ],
                        }
                    )

                def _open_dash_faltam(row_emp: dict) -> None:
                    with ui.dialog() as dlg_f, ui.card().classes("w-full max-w-2xl p-6"):
                        with ui.row().classes("w-full items-center justify-between mb-3"):
                            with ui.column().classes("gap-0"):
                                ui.label(row_emp["razao_social"]).classes("text-lg font-bold text-slate-800")
                                ui.label(
                                    f"Pendências {mes:02d}/{ano} • Contabilidade: {row_emp['contabilidade']} • CNPJ: {row_emp['cnpj']}"
                                ).classes("text-xs text-slate-500")
                            ui.badge(row_emp["status_label"], color=row_emp["status_color"])

                        p_cols = [
                            {"name": "grupo", "label": "Grupo", "field": "grupo", "align": "left"},
                            {"name": "label", "label": "Obrigação / Imposto", "field": "label", "align": "left"},
                            {"name": "prazo_int", "label": "Meta Interna", "field": "prazo_int", "align": "center"},
                            {"name": "venc_legal", "label": "Venc. Legal", "field": "venc_legal", "align": "center"},
                        ]
                        ui.table(
                            columns=p_cols,
                            rows=row_emp["pendentes_detalhe"],
                            row_key="label",
                            pagination=10,
                        ).classes("w-full")

                        with ui.row().classes("w-full justify-end gap-2 mt-4"):
                            ui.button("Fechar", on_click=dlg_f.close).props("flat no-caps")
                            ui.button(
                                "Abrir Empresa",
                                icon="open_in_new",
                                on_click=lambda: (dlg_f.close(), ui.navigate.to(f"/empresas/{row_emp['id']}")),
                            ).props("no-caps color=primary")
                    dlg_f.open()

                with empresas_box:
                    if not emp_rows:
                        ui.label("Nenhuma empresa ativa cadastrada.").classes("text-sm text-slate-500")
                    else:
                        emp_search = (
                            ui.input(placeholder="Filtrar empresa no dashboard por nome, CNPJ ou contabilidade...")
                            .props("outlined dense clearable")
                            .classes("w-full max-w-md bg-white")
                        )
                        emp_cols = [
                            {"name": "razao_social", "label": "Empresa", "field": "razao_social", "align": "left", "sortable": True},
                            {"name": "contabilidade", "label": "Contabilidade", "field": "contabilidade", "align": "left", "sortable": True},
                            {"name": "regime", "label": "Regime", "field": "regime", "align": "left"},
                            {"name": "operacional", "label": "Operacional", "field": "operacional", "align": "left"},
                            {"name": "progresso", "label": "Feitas", "field": "progresso", "align": "center"},
                            {"name": "faltam", "label": "Faltam", "field": "faltam", "align": "left"},
                            {"name": "status_label", "label": "Prazo", "field": "status_label", "align": "center"},
                            {"name": "acoes", "label": "Ações", "field": "id", "align": "right"},
                        ]
                        tbl_emp = ui.table(
                            columns=emp_cols,
                            rows=emp_rows,
                            row_key="id",
                            pagination=10,
                        ).classes("w-full bg-white rounded-xl shadow-sm")
                        emp_search.bind_value_to(tbl_emp, "filter")
                        tbl_emp.add_slot(
                            "body-cell-regime",
                            """
                            <q-td :props="props">
                                <q-badge :style="{backgroundColor: props.row.regime_color}" class="text-white q-pa-xs">
                                    {{ props.value }}
                                </q-badge>
                            </q-td>
                            """,
                        )
                        tbl_emp.add_slot(
                            "body-cell-status_label",
                            """
                            <q-td :props="props">
                                <q-badge :color="props.row.status_color">{{ props.value }}</q-badge>
                            </q-td>
                            """,
                        )
                        tbl_emp.add_slot(
                            "body-cell-acoes",
                            """
                            <q-td :props="props">
                                <q-btn v-if="props.row.qtd_faltam > 0" flat dense color="warning" icon="list_alt"
                                    :label="'Faltam (' + props.row.qtd_faltam + ')'"
                                    @click="$parent.$emit('ver_faltam_dash', props.row)" />
                                <q-btn flat dense color="primary" icon="open_in_new"
                                    @click="$parent.$emit('open_emp_dash', props.row.id)" />
                            </q-td>
                            """,
                        )
                        tbl_emp.on("ver_faltam_dash", lambda e: _open_dash_faltam(e.args))
                        tbl_emp.on("open_emp_dash", lambda e: ui.navigate.to(f"/empresas/{e.args}"))

            def on_period_change() -> None:
                state["mes"] = int(mes_sel.value)
                state["ano"] = int(ano_num.value or date.today().year)
                refresh_dashboard()

            mes_sel.on("update:model-value", lambda _: on_period_change())
            ano_num.on("update:model-value", lambda _: on_period_change())
            refresh_dashboard()

    @ui.page("/envios")
    def envios_page() -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return

        with app_shell("/envios", "Envios e Mensagens para Clientes"):
            if user_info.get("perfil") != "admin":
                ui.label("Acesso restrito a administradores.").classes("text-slate-500")
                return

            settings = get_settings()
            with ui.card().classes("w-full p-4 bg-white border border-slate-200 rounded-xl"):
                with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
                    with ui.row().classes("items-center gap-3"):
                        ui.icon("mark_email_read", size="md").classes("text-blue-600")
                        with ui.column().classes("gap-0"):
                            ui.label("Motor de Disparo (Google Workspace / SMTP Genérico)").classes(
                                "font-bold text-slate-800"
                            )
                            ui.label(
                                f"Remetente: {settings.SMTP_FROM}  •  Servidor: {settings.SMTP_HOST}:{settings.SMTP_PORT}"
                            ).classes("text-xs text-slate-500")
                    ui.badge(
                        "ATIVO" if settings.NOTIFICATIONS_ENABLED else "AGUARDANDO GOOGLE WORKSPACE (.env)",
                        color="positive" if settings.NOTIFICATIONS_ENABLED else "warning",
                    )

            with ui.tabs().classes("w-full") as tabs:
                t_conts = ui.tab("Regras por Contabilidade", icon="apartment")
                t_impostos = ui.tab("Impostos / Guias Enviadas", icon="receipt_long")
                t_hist = ui.tab("Histórico de Envios", icon="history")

            with ui.tab_panels(tabs, value=t_conts).classes("w-full bg-transparent"):
                # ABA 1: CONFIGURAÇÃO POR CONTABILIDADE
                with ui.tab_panel(t_conts).classes("p-0 pt-4"):
                    cont_list_box = ui.column().classes("w-full gap-3")

                    def refresh_cont_envios() -> None:
                        cont_list_box.clear()
                        with SessionLocal() as db:
                            conts = list(
                                db.scalars(
                                    select(Contabilidade)
                                    .where(Contabilidade.ativo.is_(True))
                                    .order_by(Contabilidade.nome)
                                ).all()
                            )
                        with cont_list_box:
                            if not conts:
                                ui.label("Cadastre contabilidades em 'Cadastros Base' para configurar os envios.").classes(
                                    "text-slate-500"
                                )
                                return
                            for c in conts:
                                with ui.card().classes("w-full p-4 bg-white border border-slate-200 rounded-xl"):
                                    with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
                                        with ui.column().classes("gap-0"):
                                            ui.label(c.nome).classes("text-base font-bold text-slate-800")
                                            ui.label(
                                                f"Responsável: {c.responsavel or '-'}  •  E-mail: {c.email_contato or 'Não informado'}"
                                            ).classes("text-xs text-slate-500")
                                        with ui.row().classes("items-center gap-4"):
                                            sw_auto = ui.switch(
                                                "Envio Automático",
                                                value=bool(c.envio_automatico),
                                            )
                                            dias_in = (
                                                ui.number(
                                                    "Dias antes do venc.",
                                                    value=c.dias_antecedencia_envio or 2,
                                                    min=0,
                                                    max=30,
                                                    step=1,
                                                )
                                                .props("outlined dense")
                                                .classes("w-36")
                                            )
                                            ui.button(
                                                "Editar Mensagem",
                                                icon="edit",
                                                on_click=lambda cid=c.id: open_msg_dialog(cid),
                                            ).props("outline dense no-caps")

                                            def _save_inline(
                                                cid=c.id, s=sw_auto, d=dias_in
                                            ) -> None:
                                                with SessionLocal() as db:
                                                    obj = db.get(Contabilidade, cid)
                                                    if obj:
                                                        obj.envio_automatico = bool(s.value)
                                                        obj.dias_antecedencia_envio = int(d.value or 2)
                                                        db.commit()
                                                ui.notify("Regra de envio atualizada!", type="positive")

                                            sw_auto.on("update:model-value", lambda _, fn=_save_inline: fn())
                                            dias_in.on("change", lambda _, fn=_save_inline: fn())

                    def open_msg_dialog(cid: uuid.UUID) -> None:
                        with SessionLocal() as db:
                            c = db.get(Contabilidade, cid)
                        if not c:
                            return
                        with ui.dialog() as dlg, ui.card().classes("w-full max-w-lg p-6"):
                            ui.label(f"Mensagem e E-mail — {c.nome}").classes("text-lg font-bold mb-3")
                            em_in = ui.input("E-mail da Contabilidade", value=c.email_contato or "").classes("w-full")
                            msg_in = ui.textarea(
                                "Modelo de Mensagem (deixe vazio para usar o padrão com assinatura da contabilidade)",
                                value=c.mensagem_padrao or "",
                            ).classes("w-full")

                            def save_msg() -> None:
                                with SessionLocal() as db:
                                    obj = db.get(Contabilidade, cid)
                                    if obj:
                                        obj.email_contato = em_in.value.strip() if em_in.value else None
                                        obj.mensagem_padrao = msg_in.value or None
                                        db.commit()
                                dlg.close()
                                ui.notify("Mensagem salva!", type="positive")
                                refresh_cont_envios()

                            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                                ui.button("Cancelar", on_click=dlg.close).props("flat no-caps")
                                ui.button("Salvar", on_click=save_msg).props("no-caps color=primary")
                        dlg.open()

                    refresh_cont_envios()

                # ABA 2: MARCAR QUAIS IMPOSTOS / OBRIGAÇÕES SÃO ENVIADOS
                with ui.tab_panel(t_impostos).classes("p-0 pt-4"):
                    reg_state = {"regime": RegimeEnum.SIMPLES_NACIONAL.value}
                    imp_box = ui.column().classes("w-full gap-2")

                    with ui.row().classes("items-center justify-between mb-2"):
                        reg_sel = ui.select(
                            {r.value: r.label for r in RegimeEnum},
                            value=reg_state["regime"],
                            label="Regime Tributário",
                        ).props("outlined dense").classes("w-64")
                        ui.label(
                            "Marque quais impostos/guias são disparados por e-mail ao cliente/contabilidade."
                        ).classes("text-xs text-slate-500")

                    def refresh_impostos_envio() -> None:
                        imp_box.clear()
                        with SessionLocal() as db:
                            campos = list(
                                db.scalars(
                                    select(RegimeCampo)
                                    .where(
                                        RegimeCampo.regime == RegimeEnum(reg_state["regime"]),
                                        RegimeCampo.ativo.is_(True),
                                    )
                                    .order_by(RegimeCampo.grupo, RegimeCampo.ordem, RegimeCampo.label)
                                ).all()
                            )
                        with imp_box:
                            for campo in campos:
                                with ui.card().classes("w-full px-4 py-2 bg-white border border-slate-200"):
                                    with ui.row().classes("w-full items-center justify-between"):
                                        with ui.row().classes("items-center gap-2"):
                                            ui.badge(campo.grupo, color="primary" if campo.grupo == "IMPOSTOS" else "grey").props("outline")
                                            ui.label(campo.label).classes("font-medium text-slate-800")
                                        with ui.row().classes("items-center gap-4"):
                                            sw_anexo = ui.switch(
                                                "Exige PDF na baixa",
                                                value=bool(campo.exige_anexo_baixa),
                                            )
                                            sw_email = ui.switch(
                                                "Enviar por e-mail",
                                                value=bool(campo.dispara_email_cliente),
                                            )

                                            def _upd(
                                                fid=campo.id, sa=sw_anexo, se=sw_email
                                            ) -> None:
                                                with SessionLocal() as db:
                                                    f_db = db.get(RegimeCampo, fid)
                                                    if f_db:
                                                        f_db.exige_anexo_baixa = bool(sa.value)
                                                        f_db.dispara_email_cliente = bool(se.value)
                                                        db.commit()
                                                ui.notify("Configuração salva!", type="positive")

                                            sw_anexo.on("update:model-value", lambda _, fn=_upd: fn())
                                            sw_email.on("update:model-value", lambda _, fn=_upd: fn())

                    reg_sel.on(
                        "update:model-value",
                        lambda _: (reg_state.__setitem__("regime", reg_sel.value), refresh_impostos_envio()),
                    )
                    refresh_impostos_envio()

                # ABA 3: HISTÓRICO DE ENVIOS
                with ui.tab_panel(t_hist).classes("p-0 pt-4"):
                    with SessionLocal() as db:
                        anexos = list(
                            db.scalars(select(Anexo).order_by(desc(Anexo.criado_em)).limit(100)).all()
                        )
                        emp_map = {e.id: e.razao_social for e in db.scalars(select(Empresa)).all()}
                    rows = [
                        {
                            "data": a.criado_em.strftime("%d/%m/%Y %H:%M"),
                            "empresa": emp_map.get(a.empresa_id, "Não identificada") if a.empresa_id else "Pendente",
                            "obrigacao": a.chave_obrigacao or "-",
                            "arquivo": a.nome_arquivo,
                            "status": "Enviado" if a.email_disparado else "Salvo (Sem disparo)",
                        }
                        for a in anexos
                    ]
                    cols = [
                        {"name": "data", "label": "Data/Hora", "field": "data", "align": "left"},
                        {"name": "empresa", "label": "Empresa", "field": "empresa", "align": "left"},
                        {"name": "obrigacao", "label": "Guia / Obrigação", "field": "obrigacao", "align": "left"},
                        {"name": "arquivo", "label": "Arquivo", "field": "arquivo", "align": "left"},
                        {"name": "status", "label": "Status E-mail", "field": "status", "align": "center"},
                    ]
                    ui.table(columns=cols, rows=rows, row_key="arquivo", pagination=20).classes("w-full")
