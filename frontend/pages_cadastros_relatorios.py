from datetime import date
from pathlib import Path
import uuid

from nicegui import app, ui
from sqlalchemy import select

from backend.core.database import SessionLocal
from backend.models import (
    Anexo,
    Contabilidade,
    Empresa,
    Municipio,
    RegimeCampo,
    ResponsavelOperacional,
    Usuario,
)
from backend.services.competencia_service import upsert_competencia
from backend.services.pdf_recognition_service import processar_upload_guia
from backend.services.prazo_service import gerar_relatorio_gerencial
from backend.services.report_service import (
    exportar_relatorio_gerencial_pdf,
    exportar_relatorio_gerencial_xlsx,
)
from frontend.theme import MESES_PT, app_shell

STATUS_BADGE_MAP = {
    "concluido": ("Concluído", "positive"),
    "no_prazo": ("No Prazo", "info"),
    "atencao": ("Prazo Interno", "warning"),
    "atrasado": ("Em Atraso", "negative"),
    "sem_prazo": ("Em Aberto", "grey"),
}


def register_cadastros_relatorios_pages() -> None:
    @ui.page("/cadastros")
    def cadastros_page() -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return

        with app_shell("/cadastros", "Cadastros Base"):
            if user_info.get("perfil") != "admin":
                ui.label("Acesso restrito a administradores.").classes("text-slate-500")
                return

            with ui.tabs().classes("w-full") as tabs:
                t_cont = ui.tab("Contabilidades", icon="apartment")
                t_mun = ui.tab("Municípios (ISS)", icon="location_city")

            with ui.tab_panels(tabs, value=t_cont).classes("w-full bg-transparent"):
                # --- TAB 1: CONTABILIDADES ---
                with ui.tab_panel(t_cont).classes("p-0 pt-4"):
                    cont_box = ui.column().classes("w-full gap-3")

                    def refresh_cont() -> None:
                        cont_box.clear()
                        with SessionLocal() as db:
                            lista = list(db.scalars(select(Contabilidade).order_by(Contabilidade.nome)).all())
                        rows = [
                            {
                                "id": str(c.id),
                                "nome": c.nome,
                                "cnpj": c.cnpj or "-",
                                "responsavel": c.responsavel or "-",
                                "observacoes": c.observacoes or "",
                                "ativo": "Ativa" if c.ativo else "Inativa",
                                "ativo_bool": c.ativo,
                            }
                            for c in lista
                        ]
                        cols = [
                            {"name": "nome", "label": "Nome da Contabilidade", "field": "nome", "align": "left"},
                            {"name": "cnpj", "label": "CNPJ", "field": "cnpj", "align": "left"},
                            {"name": "responsavel", "label": "Responsável", "field": "responsavel", "align": "left"},
                            {"name": "observacoes", "label": "Observações", "field": "observacoes", "align": "left"},
                            {"name": "ativo", "label": "Status", "field": "ativo", "align": "center"},
                            {"name": "acoes", "label": "Ações", "field": "id", "align": "right"},
                        ]
                        with cont_box:
                            ui.button("Nova Contabilidade", icon="add", on_click=lambda: open_cont_dialog(None)).props(
                                "no-caps color=primary"
                            )
                            tbl = ui.table(columns=cols, rows=rows, row_key="id").classes("w-full")
                            tbl.add_slot(
                                "body-cell-acoes",
                                """
                                <q-td :props="props">
                                    <q-btn flat dense color="primary" icon="edit" label="Editar"
                                        @click="$parent.$emit('edit_cont', props.row)" />
                                    <q-btn flat dense color="negative" icon="delete" label="Excluir"
                                        @click="$parent.$emit('del_cont', props.row)" />
                                </q-td>
                                """,
                            )
                            tbl.on("edit_cont", lambda e: open_cont_dialog(e.args))
                            tbl.on("del_cont", lambda e: confirm_delete_cont(e.args))

                    def confirm_delete_cont(row: dict) -> None:
                        with ui.dialog() as dlg_del, ui.card().classes("p-6 max-w-sm"):
                            ui.label("Excluir Contabilidade?").classes("text-lg font-bold text-slate-800")
                            ui.label(
                                f"Tem certeza que deseja excluir '{row['nome']}'? "
                                "As empresas vinculadas ficarão sem contabilidade."
                            ).classes("text-sm text-slate-600 mt-1")

                            def do_del() -> None:
                                with SessionLocal() as db:
                                    obj = db.get(Contabilidade, uuid.UUID(row["id"]))
                                    if obj:
                                        db.delete(obj)
                                        db.commit()
                                dlg_del.close()
                                ui.notify("Contabilidade excluída!", type="info")
                                refresh_cont()

                            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                                ui.button("Cancelar", on_click=dlg_del.close).props("flat no-caps")
                                ui.button("Excluir", on_click=do_del).props("no-caps color=negative")
                        dlg_del.open()

                    def open_cont_dialog(row: dict | None) -> None:
                        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-6"):
                            ui.label(
                                "Editar Contabilidade" if row else "Nova Contabilidade"
                            ).classes("text-lg font-bold mb-3")
                            n_in = ui.input("Nome da Contabilidade *", value=row["nome"] if row else "").classes("w-full")
                            c_in = ui.input(
                                "CNPJ", value=(row["cnpj"] if row and row["cnpj"] != "-" else "")
                            ).classes("w-full")
                            r_in = ui.input(
                                "Nome do Responsável",
                                value=(row["responsavel"] if row and row["responsavel"] != "-" else ""),
                            ).classes("w-full")
                            o_in = ui.textarea(
                                "Observações", value=row["observacoes"] if row else ""
                            ).classes("w-full")
                            a_sw = ui.switch("Ativa", value=row["ativo_bool"] if row else True)

                            def save_cont() -> None:
                                if not n_in.value or not n_in.value.strip():
                                    ui.notify("Informe o nome da contabilidade.", type="warning")
                                    return
                                with SessionLocal() as db:
                                    if row:
                                        obj = db.get(Contabilidade, uuid.UUID(row["id"]))
                                        if obj:
                                            obj.nome = n_in.value.strip()
                                            obj.cnpj = c_in.value.strip() if c_in.value else None
                                            obj.responsavel = r_in.value.strip() if r_in.value else None
                                            obj.observacoes = o_in.value or None
                                            obj.ativo = bool(a_sw.value)
                                    else:
                                        if db.scalar(
                                            select(Contabilidade).where(Contabilidade.nome == n_in.value.strip())
                                        ):
                                            ui.notify("Contabilidade já cadastrada.", type="negative")
                                            return
                                        db.add(
                                            Contabilidade(
                                                nome=n_in.value.strip(),
                                                cnpj=c_in.value.strip() if c_in.value else None,
                                                responsavel=r_in.value.strip() if r_in.value else None,
                                                observacoes=o_in.value or None,
                                                ativo=bool(a_sw.value),
                                            )
                                        )
                                    db.commit()
                                dlg.close()
                                ui.notify("Contabilidade salva!", type="positive")
                                refresh_cont()

                            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                                ui.button("Cancelar", on_click=dlg.close).props("flat no-caps")
                                ui.button("Salvar", on_click=save_cont).props("no-caps color=primary")
                        dlg.open()

                    refresh_cont()

                # --- TAB 2: MUNICÍPIOS (ISS) ---
                with ui.tab_panel(t_mun).classes("p-0 pt-4"):
                    mun_box = ui.column().classes("w-full gap-3")

                    def refresh_mun() -> None:
                        mun_box.clear()
                        with SessionLocal() as db:
                            lista = list(db.scalars(select(Municipio).order_by(Municipio.nome)).all())
                        rows = [
                            {
                                "id": str(m.id),
                                "nome": m.nome,
                                "uf": m.uf or "-",
                                "dia_iss": m.dia_vencimento_iss,
                                "regra_feriado": m.regra_feriado_iss,
                                "ativo": "Ativo" if m.ativo else "Inativo",
                                "ativo_bool": m.ativo,
                            }
                            for m in lista
                        ]
                        cols = [
                            {"name": "nome", "label": "Município", "field": "nome", "align": "left"},
                            {"name": "uf", "label": "UF", "field": "uf", "align": "center"},
                            {"name": "dia_iss", "label": "Dia Venc. ISS", "field": "dia_iss", "align": "center"},
                            {"name": "regra_feriado", "label": "Regra Feriado", "field": "regra_feriado", "align": "center"},
                            {"name": "ativo", "label": "Status", "field": "ativo", "align": "center"},
                            {"name": "acoes", "label": "Ações", "field": "id", "align": "right"},
                        ]
                        with mun_box:
                            ui.button("Novo Município", icon="add_location", on_click=lambda: open_mun_dialog(None)).props(
                                "no-caps color=primary"
                            )
                            tbl = ui.table(columns=cols, rows=rows, row_key="id").classes("w-full")
                            tbl.add_slot(
                                "body-cell-acoes",
                                """
                                <q-td :props="props">
                                    <q-btn flat dense color="primary" icon="edit" label="Editar"
                                        @click="$parent.$emit('edit_mun', props.row)" />
                                    <q-btn flat dense color="negative" icon="delete"
                                        @click="$parent.$emit('del_mun', props.row)" />
                                </q-td>
                                """,
                            )
                            tbl.on("edit_mun", lambda e: open_mun_dialog(e.args))
                            tbl.on("del_mun", lambda e: confirm_delete_mun(e.args))

                    def confirm_delete_mun(row: dict) -> None:
                        with ui.dialog() as dlg_del, ui.card().classes("p-6 max-w-sm"):
                            ui.label("Excluir Município?").classes("text-lg font-bold text-slate-800")
                            ui.label(f"Deseja excluir '{row['nome']}'?").classes("text-sm text-slate-600 mt-1")

                            def do_del_mun() -> None:
                                with SessionLocal() as db:
                                    obj = db.get(Municipio, uuid.UUID(row["id"]))
                                    if obj:
                                        db.delete(obj)
                                        db.commit()
                                dlg_del.close()
                                ui.notify("Município excluído!", type="info")
                                refresh_mun()

                            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                                ui.button("Cancelar", on_click=dlg_del.close).props("flat no-caps")
                                ui.button("Excluir", on_click=do_del_mun).props("no-caps color=negative")
                        dlg_del.open()

                    def open_mun_dialog(row: dict | None) -> None:
                        with ui.dialog() as dlg, ui.card().classes("w-full max-w-sm p-6"):
                            ui.label("Editar Município" if row else "Novo Município").classes("text-lg font-bold mb-3")
                            n_in = ui.input("Nome do Município *", value=row["nome"] if row else "").classes("w-full")
                            uf_in = ui.input("UF (ex: SC)", value=(row["uf"] if row and row["uf"] != "-" else "")).classes("w-full")
                            dia_in = ui.number("Dia Vencimento ISS (1-31) *", value=row["dia_iss"] if row else 15, min=1, max=31, step=1).classes("w-full")
                            regra_in = ui.select(
                                {"posterga": "Posterga (próximo dia útil)", "antecipa": "Antecipa (dia útil anterior)"},
                                value=row["regra_feriado"] if row else "posterga",
                                label="Se cair em fim de semana/feriado",
                            ).classes("w-full")
                            a_sw = ui.switch("Ativo", value=row["ativo_bool"] if row else True)

                            def save_mun() -> None:
                                if not n_in.value or not n_in.value.strip():
                                    ui.notify("Informe o nome do município.", type="warning")
                                    return
                                with SessionLocal() as db:
                                    if row:
                                        obj = db.get(Municipio, uuid.UUID(row["id"]))
                                        if obj:
                                            obj.nome = n_in.value.strip()
                                            obj.uf = uf_in.value.strip().upper()[:2] if uf_in.value else None
                                            obj.dia_vencimento_iss = int(dia_in.value or 15)
                                            obj.regra_feriado_iss = regra_in.value
                                            obj.ativo = bool(a_sw.value)
                                    else:
                                        if db.scalar(select(Municipio).where(Municipio.nome == n_in.value.strip())):
                                            ui.notify("Município já cadastrado.", type="negative")
                                            return
                                        db.add(
                                            Municipio(
                                                nome=n_in.value.strip(),
                                                uf=uf_in.value.strip().upper()[:2] if uf_in.value else None,
                                                dia_vencimento_iss=int(dia_in.value or 15),
                                                regra_feriado_iss=regra_in.value,
                                                ativo=bool(a_sw.value),
                                            )
                                        )
                                    db.commit()
                                dlg.close()
                                ui.notify("Município salvo!", type="positive")
                                refresh_mun()

                            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                                ui.button("Cancelar", on_click=dlg.close).props("flat no-caps")
                                ui.button("Salvar", on_click=save_mun).props("no-caps color=primary")
                        dlg.open()

                    refresh_mun()

    @ui.page("/relatorios")
    def relatorios_page() -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return

        with app_shell("/relatorios", "Relatório Gerencial de Rotinas"):
            if user_info.get("perfil") != "admin":
                ui.label("Acesso restrito a administradores. Use 'Meu Painel'.").classes("text-slate-500")
                return

            with SessionLocal() as db:
                conts = {
                    "todas": "Todas Contabilidades",
                    **{str(c.id): c.nome for c in db.scalars(select(Contabilidade).order_by(Contabilidade.nome)).all()},
                }
                resps = {
                    "todos": "Todos Responsáveis",
                    **{
                        str(r.id): r.nome
                        for r in db.scalars(select(ResponsavelOperacional).order_by(ResponsavelOperacional.nome)).all()
                    },
                }

            state = {
                "mes": date.today().month,
                "ano": date.today().year,
                "cont": "todas",
                "resp": "todos",
                "status": "todos",
            }

            with ui.card().classes("w-full p-4"):
                with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                    mes_sel = ui.select(MESES_PT, value=state["mes"], label="Mês").props("outlined dense").classes("w-36")
                    ano_num = ui.number("Ano", value=state["ano"], min=2000, max=2100, step=1).props("outlined dense").classes("w-24")
                    cont_sel = ui.select(conts, value="todas", label="Contabilidade").props("outlined dense").classes("w-52")
                    resp_sel = ui.select(resps, value="todos", label="Responsável Operacional").props("outlined dense").classes("w-52")
                    status_sel = ui.select(
                        {
                            "todos": "Todos Status",
                            "pendentes": "Em Aberto (Todos Pendentes)",
                            "concluido": "Concluído (OK)",
                            "no_prazo": "Dentro do Prazo",
                            "atencao": "Prazo Interno Vencido",
                            "atrasado": "Em Atraso Legal",
                        },
                        value="todos",
                        label="Status / Prazo",
                    ).props("outlined dense").classes("w-52")
                with ui.row().classes("w-full justify-end gap-2 mt-3"):
                    ui.button(
                        "Exportar Excel (.xlsx)",
                        icon="table_view",
                        on_click=lambda: _export_relatorio("xlsx"),
                    ).props("outline no-caps color=primary")
                    ui.button(
                        "Exportar PDF",
                        icon="picture_as_pdf",
                        on_click=lambda: _export_relatorio("pdf"),
                    ).props("no-caps color=primary")

            kpi_row = ui.row().classes("w-full grid grid-cols-2 md:grid-cols-5 gap-3")
            table_box = ui.column().classes("w-full")

            def _get_filtered_report():
                with SessionLocal() as db:
                    itens, resumo = gerar_relatorio_gerencial(
                        db=db,
                        mes=int(state["mes"]),
                        ano=int(state["ano"]),
                        contabilidade_id=uuid.UUID(state["cont"]) if state["cont"] != "todas" else None,
                        responsavel_id=uuid.UUID(state["resp"]) if state["resp"] != "todos" else None,
                    )
                if state["status"] == "pendentes":
                    filtrados = [i for i in itens if not i.concluido]
                elif state["status"] != "todos":
                    filtrados = [i for i in itens if i.prazo_status == state["status"]]
                else:
                    filtrados = itens
                return itens, filtrados, resumo

            def _export_relatorio(formato: str) -> None:
                _, filtrados, resumo = _get_filtered_report()
                mes, ano = int(state["mes"]), int(state["ano"])
                if formato == "pdf":
                    content = exportar_relatorio_gerencial_pdf(filtrados, resumo, mes, ano)
                    ui.download(content, f"Terceirize_Relatorio_{mes:02d}-{ano}.pdf")
                else:
                    content = exportar_relatorio_gerencial_xlsx(filtrados, resumo, mes, ano)
                    ui.download(content, f"Terceirize_Relatorio_{mes:02d}-{ano}.xlsx")
                ui.notify(f"Relatório {formato.upper()} gerado!", type="positive")

            def refresh_report() -> None:
                kpi_row.clear()
                table_box.clear()
                _, filtrados, resumo = _get_filtered_report()

                pct = round((resumo["concluido"] / resumo["total"]) * 100, 1) if resumo["total"] else 0.0
                with kpi_row:
                    for lbl, val, cor in [
                        ("Total Obrigações", resumo["total"], "#1E293B"),
                        ("Concluídas (OK)", f"{resumo['concluido']} ({pct}%)", "#059669"),
                        ("No Prazo", resumo["no_prazo"], "#2563EB"),
                        ("Prazo Interno", resumo["atencao"], "#D97706"),
                        ("Em Atraso", resumo["atrasado"], "#DC2626"),
                    ]:
                        with ui.card().classes("p-3").style(f"border-left: 4px solid {cor};"):
                            ui.label(lbl).classes("text-xs font-semibold text-slate-500")
                            ui.label(str(val)).classes("text-xl font-bold text-slate-800")

                rows = [
                    {
                        "id": f"{i.empresa_id}_{i.chave}",
                        "empresa_id": str(i.empresa_id),
                        "razao_social": i.razao_social,
                        "contabilidade": i.contabilidade_nome,
                        "responsavel": i.responsavel_nome,
                        "grupo": i.grupo,
                        "obrigacao": i.label,
                        "prazo_int": i.data_prazo_interno.strftime("%d/%m/%Y") if i.data_prazo_interno else "-",
                        "venc_legal": i.data_vencimento_legal.strftime("%d/%m/%Y") if i.data_vencimento_legal else "-",
                        "status_label": STATUS_BADGE_MAP[i.prazo_status][0],
                        "status_color": STATUS_BADGE_MAP[i.prazo_status][1],
                        "valor": str(i.valor) if i.valor is not None else "-",
                    }
                    for i in filtrados[:500]
                ]
                cols = [
                    {"name": "razao_social", "label": "Empresa", "field": "razao_social", "align": "left"},
                    {"name": "contabilidade", "label": "Contabilidade", "field": "contabilidade", "align": "left"},
                    {"name": "responsavel", "label": "Operacional", "field": "responsavel", "align": "left"},
                    {"name": "obrigacao", "label": "Obrigação / Imposto", "field": "obrigacao", "align": "left"},
                    {"name": "prazo_int", "label": "Prazo Interno", "field": "prazo_int", "align": "center"},
                    {"name": "venc_legal", "label": "Venc. Legal", "field": "venc_legal", "align": "center"},
                    {"name": "status_label", "label": "Status", "field": "status_label", "align": "center"},
                    {"name": "acoes", "label": "Abrir", "field": "empresa_id", "align": "right"},
                ]
                with table_box:
                    tbl = ui.table(columns=cols, rows=rows, row_key="id", pagination=20).classes("w-full")
                    tbl.add_slot(
                        "body-cell-status_label",
                        """
                        <q-td :props="props">
                            <q-badge :color="props.row.status_color">{{ props.value }}</q-badge>
                        </q-td>
                        """,
                    )
                    tbl.add_slot(
                        "body-cell-acoes",
                        """
                        <q-td :props="props">
                            <q-btn flat dense color="primary" icon="open_in_new"
                                @click="$parent.$emit('open_emp', props.row.empresa_id)" />
                        </q-td>
                        """,
                    )
                    tbl.on("open_emp", lambda e: ui.navigate.to(f"/empresas/{e.args}"))

            def on_change() -> None:
                state["mes"] = int(mes_sel.value)
                state["ano"] = int(ano_num.value or date.today().year)
                state["cont"] = cont_sel.value
                state["resp"] = resp_sel.value
                state["status"] = status_sel.value
                refresh_report()

            for widget in (mes_sel, ano_num, cont_sel, resp_sel, status_sel):
                widget.on("update:model-value", lambda _: on_change())

            refresh_report()

    @ui.page("/meu-painel")
    def meu_painel_page() -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return

        with app_shell("/meu-painel", "Meu Painel Operacional"):
            resp_id_str = user_info.get("responsavel_id")
            if not resp_id_str and user_info.get("perfil") != "admin":
                with ui.card().classes("p-6 bg-amber-50 border border-amber-200"):
                    ui.label(
                        "Seu usuário ainda não está vinculado a um Responsável Operacional. "
                        "Solicite ao Administrador o vínculo na tela de Usuários."
                    ).classes("text-amber-800")
                return

            state = {"mes": date.today().month, "ano": date.today().year, "filtro": "pendentes"}
            with ui.row().classes("items-center gap-3"):
                mes_sel = ui.select(MESES_PT, value=state["mes"], label="Mês").props("outlined dense").classes("w-40")
                ano_num = ui.number("Ano", value=state["ano"], min=2000, max=2100, step=1).props("outlined dense").classes("w-24")
                flt_sel = ui.select(
                    {"pendentes": "Em Aberto", "concluido": "Já Concluídas (OK)", "todos": "Todas"},
                    value="pendentes",
                    label="Exibir",
                ).props("outlined dense").classes("w-44")

            kpi_row = ui.row().classes("w-full grid grid-cols-3 gap-3")
            alert_box = ui.column().classes("w-full")
            cont_cards_row = ui.row().classes("w-full grid grid-cols-1 md:grid-cols-3 gap-3")
            box = ui.column().classes("w-full")

            def refresh_painel() -> None:
                kpi_row.clear()
                alert_box.clear()
                cont_cards_row.clear()
                box.clear()
                with SessionLocal() as db:
                    itens, resumo = gerar_relatorio_gerencial(
                        db=db,
                        mes=int(state["mes"]),
                        ano=int(state["ano"]),
                        responsavel_id=uuid.UUID(resp_id_str) if resp_id_str else None,
                    )
                    emp_stmt = select(Empresa)
                    if resp_id_str:
                        emp_stmt = emp_stmt.where(Empresa.responsavel_id == uuid.UUID(resp_id_str))
                    minhas_emps = list(db.scalars(emp_stmt).all())
                    cont_map_op = {c.id: c for c in db.scalars(select(Contabilidade)).all()}

                with alert_box:
                    if resumo["atrasado"] > 0 or resumo["atencao"] > 0:
                        with ui.card().classes("w-full bg-amber-50 border-l-4 border-amber-500 p-3"):
                            ui.label(
                                f"Alerta de Vencimentos: você possui {resumo['atrasado']} obrigação(ões) em atraso "
                                f"e {resumo['atencao']} dentro da janela da meta interna!"
                            ).classes("text-sm font-semibold text-amber-900")

                with kpi_row:
                    with ui.card().classes("p-3").style("border-left: 4px solid #059669;"):
                        ui.label("Concluídas (OK)").classes("text-xs text-slate-500")
                        ui.label(str(resumo["concluido"])).classes("text-2xl font-bold text-slate-800")
                    with ui.card().classes("p-3").style("border-left: 4px solid #D97706;"):
                        ui.label("Em Aberto").classes("text-xs text-slate-500")
                        ui.label(str(resumo["total"] - resumo["concluido"])).classes(
                            "text-2xl font-bold text-slate-800"
                        )
                    with ui.card().classes("p-3").style("border-left: 4px solid #DC2626;"):
                        ui.label("Em Atraso").classes("text-xs text-slate-500")
                        ui.label(str(resumo["atrasado"])).classes("text-2xl font-bold text-slate-800")

                # Resumo das Contabilidades da carteira do usuário operacional
                emp_cont_count: dict[str, int] = {}
                for e in minhas_emps:
                    ck = str(e.contabilidade_id) if e.contabilidade_id else "sem_cont"
                    emp_cont_count[ck] = emp_cont_count.get(ck, 0) + 1

                cont_stats: dict[str, dict[str, int]] = {}
                for it in itens:
                    c_nome = it.contabilidade_nome or "Sem Contabilidade"
                    cs = cont_stats.setdefault(c_nome, {"total": 0, "concluido": 0, "atrasado": 0})
                    cs["total"] += 1
                    if it.concluido:
                        cs["concluido"] += 1
                    elif it.prazo_status == "atrasado":
                        cs["atrasado"] += 1

                with cont_cards_row:
                    for cid_key, qtd_emp in emp_cont_count.items():
                        c_obj = cont_map_op.get(uuid.UUID(cid_key)) if cid_key != "sem_cont" else None
                        c_nome = c_obj.nome if c_obj else "Sem Contabilidade"
                        cs = cont_stats.get(c_nome, {"total": 0, "concluido": 0, "atrasado": 0})
                        pct = (cs["concluido"] / cs["total"]) if cs["total"] else 0.0
                        target_url = f"/empresas?cont={cid_key}"
                        with (
                            ui.card()
                            .classes("p-4 bg-white border border-slate-200 rounded-xl cursor-pointer hover:shadow-md")
                            .on("click", lambda u=target_url: ui.navigate.to(u))
                        ):
                            with ui.row().classes("w-full items-center justify-between"):
                                ui.label(c_nome).classes("font-bold text-slate-800")
                                ui.badge(f"{qtd_emp} empresa(s)", color="primary").props("outline")
                            ui.label(
                                f"Responsável Contab.: {c_obj.responsavel or '-'}" if c_obj else "Sem vínculo"
                            ).classes("text-xs text-slate-500 mt-1")
                            ui.linear_progress(value=pct, show_value=False).props("rounded size=6px color=positive").classes("mt-2")
                            ui.label(
                                f"{cs['concluido']}/{cs['total']} concluídas • {cs['atrasado']} atraso(s)"
                            ).classes("text-xs text-slate-600 mt-1")

                if state["filtro"] == "pendentes":
                    lista = [i for i in itens if not i.concluido]
                elif state["filtro"] == "concluido":
                    lista = [i for i in itens if i.concluido]
                else:
                    lista = itens

                rows = [
                    {
                        "id": f"{i.empresa_id}_{i.chave}",
                        "empresa_id": str(i.empresa_id),
                        "chave": i.chave,
                        "razao_social": i.razao_social,
                        "contabilidade": i.contabilidade_nome,
                        "grupo": i.grupo,
                        "obrigacao": i.label,
                        "prazo_int": i.data_prazo_interno.strftime("%d/%m/%Y") if i.data_prazo_interno else "-",
                        "status_label": STATUS_BADGE_MAP[i.prazo_status][0],
                        "status_color": STATUS_BADGE_MAP[i.prazo_status][1],
                        "concluido": i.concluido,
                    }
                    for i in lista
                ]
                cols = [
                    {"name": "razao_social", "label": "Empresa", "field": "razao_social", "align": "left"},
                    {"name": "contabilidade", "label": "Contabilidade", "field": "contabilidade", "align": "left"},
                    {"name": "grupo", "label": "Aba / Grupo", "field": "grupo", "align": "left"},
                    {"name": "obrigacao", "label": "Obrigação", "field": "obrigacao", "align": "left"},
                    {"name": "prazo_int", "label": "Prazo Interno", "field": "prazo_int", "align": "center"},
                    {"name": "status_label", "label": "Status", "field": "status_label", "align": "center"},
                    {"name": "acoes", "label": "Baixa", "field": "id", "align": "right"},
                ]
                with box:
                    tbl = ui.table(columns=cols, rows=rows, row_key="id", pagination=20).classes("w-full")
                    tbl.add_slot(
                        "body-cell-status_label",
                        """
                        <q-td :props="props">
                            <q-badge :color="props.row.status_color">{{ props.value }}</q-badge>
                        </q-td>
                        """,
                    )
                    tbl.add_slot(
                        "body-cell-acoes",
                        """
                        <q-td :props="props">
                            <q-btn v-if="!props.row.concluido" flat dense color="positive" icon="check_circle" label="Dar Baixa (OK)"
                                @click="$parent.$emit('dar_baixa', props.row)" />
                            <q-btn flat dense color="primary" icon="open_in_new"
                                @click="$parent.$emit('abrir_emp', props.row.empresa_id)" />
                        </q-td>
                        """,
                    )
                    tbl.on("dar_baixa", lambda e: _dar_baixa(e.args))
                    tbl.on("abrir_emp", lambda e: ui.navigate.to(f"/empresas/{e.args}"))

            def _dar_baixa(row: dict) -> None:
                try:
                    with SessionLocal() as db:
                        emp = db.get(Empresa, uuid.UUID(row["empresa_id"]))
                        usr = db.get(Usuario, uuid.UUID(user_info["id"]))
                        upsert_competencia(
                            db=db,
                            empresa=emp,
                            mes=int(state["mes"]),
                            ano=int(state["ano"]),
                            dados_especificos={row["chave"]: "OK"},
                            usuario=usr,
                            validar_obrigatorios=False,
                        )
                        db.commit()
                    ui.notify(f"{row['obrigacao']} marcada como OK!", type="positive")
                    refresh_painel()
                except Exception as exc:
                    ui.notify(str(getattr(exc, "detail", exc)), type="negative")

            def on_flt() -> None:
                state["mes"] = int(mes_sel.value)
                state["ano"] = int(ano_num.value or date.today().year)
                state["filtro"] = flt_sel.value
                refresh_painel()

            for w in (mes_sel, ano_num, flt_sel):
                w.on("update:model-value", lambda _: on_flt())

            refresh_painel()

    @ui.page("/baixa-guias")
    def baixa_guias_page() -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return

        with app_shell("/baixa-guias", "Baixa Automática por Guia / Recibo (PDF)"):
            with ui.card().classes("w-full p-5 gap-3"):
                ui.label(
                    "Envie guias de impostos ou recibos de obrigações em PDF. "
                    "O sistema lê o CNPJ e o tipo de guia para dar baixa automática (e disparar ao cliente se configurado)."
                ).classes("text-sm text-slate-600")

                with ui.row().classes("gap-3"):
                    m_in = ui.select(MESES_PT, value=date.today().month, label="Mês de Competência").props("outlined dense").classes("w-44")
                    a_in = ui.number("Ano", value=date.today().year, min=2000, max=2100, step=1).props("outlined dense").classes("w-28")

                log_box = ui.column().classes("w-full gap-2")
                pend_box = ui.column().classes("w-full gap-2")

                def refresh_pendentes() -> None:
                    pend_box.clear()
                    with SessionLocal() as db:
                        pendentes = list(
                            db.scalars(select(Anexo).where(Anexo.conferencia_manual.is_(True))).all()
                        )
                        emps = {
                            str(e.id): f"{e.razao_social} ({e.cnpj})"
                            for e in db.scalars(select(Empresa).order_by(Empresa.razao_social)).all()
                        }
                    if not pendentes:
                        return
                    with pend_box:
                        ui.label(f"Conferência Manual ({len(pendentes)} arquivo(s))").classes(
                            "text-lg font-bold text-amber-800 mt-4"
                        )
                        for anx in pendentes:
                            with ui.card().classes("w-full p-3 bg-amber-50"):
                                with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                                    ui.label(anx.nome_arquivo).classes("font-semibold text-slate-800 flex-1")
                                    emp_sel = ui.select(emps, label="Empresa", with_input=True).props("outlined dense").classes("w-72")
                                    ob_in = ui.input("Chave Obrigação (ex: das, dctf_web)").props("outlined dense").classes("w-56")

                                    def vincular(anexo_id=anx.id, e_s=emp_sel, o_i=ob_in) -> None:
                                        if not e_s.value or not o_i.value:
                                            ui.notify("Selecione a empresa e informe a obrigação.", type="warning")
                                            return
                                        with SessionLocal() as db:
                                            a_db = db.get(Anexo, anexo_id)
                                            emp_db = db.get(Empresa, uuid.UUID(e_s.value))
                                            usr_db = db.get(Usuario, uuid.UUID(user_info["id"]))
                                            if a_db and emp_db:
                                                raw_bytes = Path(a_db.caminho).read_bytes()
                                                processar_upload_guia(
                                                    db=db,
                                                    nome_arquivo=a_db.nome_arquivo,
                                                    file_bytes=raw_bytes,
                                                    mes=int(m_in.value),
                                                    ano=int(a_in.value or date.today().year),
                                                    usuario=usr_db,
                                                    empresa_id_forcado=emp_db.id,
                                                    chave_obrigacao_forcada=o_i.value.strip(),
                                                )
                                                a_db.conferencia_manual = False
                                                db.commit()
                                        ui.notify("Guia vinculada e baixada!", type="positive")
                                        refresh_pendentes()

                                    ui.button("Vincular e Baixar", on_click=vincular).props("no-caps color=primary dense")

                def handle_pdf_upload(e) -> None:
                    with SessionLocal() as db:
                        usr = db.get(Usuario, uuid.UUID(user_info["id"]))
                        res = processar_upload_guia(
                            db=db,
                            nome_arquivo=e.name,
                            file_bytes=e.content.read(),
                            mes=int(m_in.value),
                            ano=int(a_in.value or date.today().year),
                            usuario=usr,
                        )
                    with log_box:
                        cor = "positive" if res.reconhecido_auto else "warning"
                        ui.badge(res.mensagem, color=cor).classes("p-2")
                    refresh_pendentes()

                ui.upload(
                    label="Arraste ou selecione guias/recibos (.pdf)",
                    auto_upload=True,
                    multiple=True,
                    on_upload=handle_pdf_upload,
                ).props("accept=.pdf").classes("w-full")

                refresh_pendentes()
