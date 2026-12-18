from collections import defaultdict
from datetime import date
import uuid

from nicegui import app, ui
from sqlalchemy import desc, func, or_, select

from backend.core.database import SessionLocal
from backend.models import (
    REGIME_COLORS,
    REGIME_LABELS,
    Competencia,
    Contabilidade,
    Empresa,
    Municipio,
    PerfilUsuarioEnum,
    RegimeCampo,
    RegimeEnum,
    ResponsavelOperacional,
    StatusCompetenciaEnum,
    StatusEmpresaEnum,
    TipoCampoEnum,
    Usuario,
)
from backend.services.audit import registrar_auditoria, serialize_for_audit
from backend.services.competencia_service import (
    fechar_competencia,
    reabrir_competencia,
    upsert_competencia,
)
from backend.services.excel_service import (
    exportar_empresa_competencia_xlsx,
    exportar_empresas_filtradas_xlsx,
)
from backend.services.pdf_recognition_service import processar_upload_guia
from backend.services.prazo_service import ANTECEDENCIA_OPCOES, gerar_relatorio_gerencial
from backend.services.report_service import (
    exportar_relatorio_gerencial_pdf,
    exportar_relatorio_gerencial_xlsx,
)
from backend.services.validators import format_cnpj, only_digits
from backend.services.usuario_service import sync_usuario_responsavel
from frontend.theme import MESES_PT, app_shell, regime_badge


def _safe_select_val(options: dict, val: str | None, fallback: str = "") -> str:
    if val and val in options:
        return val
    return fallback


def _usuario_responsavel_options(db) -> dict[str, str]:
    """Lista todos os usuários ativos do sistema como opções de Responsável."""
    opts = {"": "Nenhum"}
    users = list(db.scalars(select(Usuario).where(Usuario.ativo.is_(True)).order_by(Usuario.nome)).all())
    dirty = False
    for u in users:
        if u.responsavel_id is None:
            u.responsavel_id = sync_usuario_responsavel(db, u.nome, u.perfil, None, u.ativo)
            dirty = True
        if u.responsavel_id:
            opts[str(u.responsavel_id)] = u.nome
    if dirty:
        db.commit()
    return opts


def _current_user_obj(db) -> Usuario | None:
    user_info = app.storage.user.get("user")
    if not user_info:
        return None
    return db.get(Usuario, uuid.UUID(user_info["id"]))


def register_empresas_pages() -> None:
    @ui.page("/empresas")
    def empresas_list_page(cont: str | None = None) -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return

        is_admin = user_info.get("perfil") == "admin"

        state = {
            "cont": cont or ("all" if not is_admin else ""),
            "q": "",
            "regime": "todos",
            "status": "todos",
            "prazo_filtro": "todos",
            "mes": date.today().month,
            "ano": date.today().year,
            "page": 1,
            "page_size": 20,
        }

        with app_shell("/empresas", "Empresas por Contabilidade" if is_admin else "Minhas Empresas"):
            main_container = ui.column().classes("w-full gap-4")

            def _build_stmt(db):
                stmt = select(Empresa)
                if not is_admin and user_info.get("responsavel_id"):
                    stmt = stmt.where(Empresa.responsavel_id == uuid.UUID(user_info["responsavel_id"]))
                if state["cont"] == "sem_cont":
                    stmt = stmt.where(Empresa.contabilidade_id.is_(None))
                elif state["cont"] and state["cont"] != "all":
                    stmt = stmt.where(Empresa.contabilidade_id == uuid.UUID(state["cont"]))
                q = (state["q"] or "").strip()
                if q:
                    term = f"%{q}%"
                    stmt = stmt.where(
                        or_(
                            Empresa.razao_social.ilike(term),
                            Empresa.nome_fantasia.ilike(term),
                            Empresa.cnpj.ilike(term),
                            Empresa.codigo.ilike(term),
                            Empresa.municipio.ilike(term),
                        )
                    )
                if state["regime"] != "todos":
                    stmt = stmt.where(Empresa.regime == RegimeEnum(state["regime"]))
                if state["status"] != "todos":
                    stmt = stmt.where(Empresa.status == StatusEmpresaEnum(state["status"]))
                if state["mes"] and int(state["mes"]) > 0 and state["ano"]:
                    sub = select(Competencia.empresa_id).where(
                        Competencia.mes == int(state["mes"]),
                        Competencia.ano == int(state["ano"]),
                    )
                    stmt = stmt.where(Empresa.id.in_(sub))
                return stmt

            def _render_contabilidades_view() -> None:
                main_container.clear()
                mes, ano = int(state["mes"]), int(state["ano"])
                with SessionLocal() as db:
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
                    itens, _ = gerar_relatorio_gerencial(db=db, mes=mes, ano=ano)

                emp_count: dict[str, int] = {}
                emp_to_cont: dict[str, str] = {}
                for e in empresas_ativas:
                    k = str(e.contabilidade_id) if e.contabilidade_id else "sem_cont"
                    emp_count[k] = emp_count.get(k, 0) + 1
                    emp_to_cont[str(e.id)] = k

                stats: dict[str, dict[str, int]] = {}
                for item in itens:
                    ck = emp_to_cont.get(str(item.empresa_id), "sem_cont")
                    st = stats.setdefault(ck, {"total": 0, "concluido": 0, "atrasado": 0})
                    st["total"] += 1
                    if item.concluido:
                        st["concluido"] += 1
                    elif item.prazo_status == "atrasado":
                        st["atrasado"] += 1

                with main_container:
                    with ui.card().classes("w-full p-4 bg-white border border-slate-200 rounded-xl"):
                        with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
                            with ui.row().classes("items-center gap-3"):
                                ui.label("Selecione uma Contabilidade para visualizar suas empresas:").classes(
                                    "text-sm font-medium text-slate-600"
                                )
                            with ui.row().classes("gap-2"):
                                ui.button(
                                    "Ver Todas as Empresas",
                                    icon="list",
                                    on_click=lambda: _select_cont("all"),
                                ).props("outline no-caps color=primary dense")
                                ui.button(
                                    "Nova Empresa",
                                    icon="add",
                                    on_click=lambda: open_new_empresa_dialog(),
                                ).props("no-caps color=primary dense")

                    with ui.row().classes("w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4"):
                        for cont in contabilidades:
                            ck = str(cont.id)
                            n_emp = emp_count.get(ck, 0)
                            st = stats.get(ck, {"total": 0, "concluido": 0, "atrasado": 0})
                            pct = (st["concluido"] / st["total"]) if st["total"] else 0.0
                            pct_txt = round(pct * 100, 1)
                            with (
                                ui.card()
                                .classes(
                                    "p-5 bg-white border border-slate-200 rounded-xl shadow-sm "
                                    "hover:shadow-md cursor-pointer transition-all"
                                )
                                .on("click", lambda cid=ck: _select_cont(cid))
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
                                        ui.label(f"Competência {mes:02d}/{ano}").classes("text-slate-500")
                                        ui.label(f"{pct_txt}% ({st['concluido']}/{st['total']})").classes(
                                            "font-semibold text-slate-700"
                                        )
                                    ui.linear_progress(value=pct, show_value=False).props(
                                        "rounded size=8px color=positive"
                                    )
                                with ui.row().classes("w-full justify-between items-center mt-3 pt-2 border-t border-slate-100"):
                                    ui.badge(
                                        f"{st['atrasado']} atraso(s)" if st["atrasado"] else "Em dia",
                                        color="negative" if st["atrasado"] else "positive",
                                    )
                                    ui.label("Abrir carteira →").classes("text-xs font-semibold text-blue-600")

                        if emp_count.get("sem_cont", 0) > 0:
                            n_sem = emp_count["sem_cont"]
                            with (
                                ui.card()
                                .classes(
                                    "p-5 bg-white border border-dashed border-slate-300 rounded-xl "
                                    "hover:shadow-md cursor-pointer"
                                )
                                .on("click", lambda: _select_cont("sem_cont"))
                            ):
                                with ui.row().classes("w-full items-center justify-between"):
                                    ui.label("Sem Contabilidade Vinculada").classes(
                                        "text-base font-bold text-slate-700"
                                    )
                                    ui.badge(f"{n_sem} empresa(s)", color="grey")
                                ui.label("Clique para visualizar e vincular →").classes(
                                    "text-xs text-slate-500 mt-4"
                                )

            def _select_cont(cid: str) -> None:
                state["cont"] = cid
                state["page"] = 1
                refresh_view()

            def _render_empresas_da_contabilidade() -> None:
                main_container.clear()
                cont_title = "Todas as Empresas"
                if state["cont"] == "sem_cont":
                    cont_title = "Empresas Sem Contabilidade"
                elif state["cont"] and state["cont"] != "all":
                    with SessionLocal() as db:
                        c_obj = db.get(Contabilidade, uuid.UUID(state["cont"]))
                        if c_obj:
                            cont_title = f"Contabilidade: {c_obj.nome}"

                with main_container:
                    with ui.card().classes("w-full p-4 bg-white border border-slate-200 rounded-xl"):
                        with ui.row().classes("w-full items-center justify-between flex-wrap gap-3 mb-3"):
                            with ui.row().classes("items-center gap-2"):
                                if is_admin:
                                    ui.button(
                                        "Contabilidades",
                                        icon="arrow_back",
                                        on_click=lambda: _select_cont(""),
                                    ).props("flat dense no-caps color=primary")
                                ui.label(cont_title).classes("text-lg font-bold text-slate-800")
                            with ui.row().classes("gap-2"):
                                ui.button(
                                    "Relatório PDF",
                                    icon="picture_as_pdf",
                                    on_click=lambda: _export_cont_report("pdf"),
                                ).props("outline no-caps color=primary dense")
                                ui.button(
                                    "Exportar Excel",
                                    icon="download",
                                    on_click=lambda: export_filtered(),
                                ).props("outline no-caps color=primary dense")
                                if is_admin:
                                    ui.button(
                                        "Nova Empresa",
                                        icon="add",
                                        on_click=lambda: open_new_empresa_dialog(),
                                    ).props("no-caps color=primary dense")

                        with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                            search_input = (
                                ui.input(
                                    value=state["q"],
                                    placeholder="Buscar por razão social, CNPJ ou código...",
                                )
                                .props("outlined dense clearable")
                                .classes("flex-1 min-w-[220px]")
                            )
                            regime_opts = {
                                "todos": "Todos os Regimes",
                                **{r.value: r.label for r in RegimeEnum},
                            }
                            regime_select = (
                                ui.select(regime_opts, value=state["regime"], label="Regime")
                                .props("outlined dense")
                                .classes("w-44")
                            )
                            status_opts = {
                                "todos": "Todos Status",
                                "ativa": "Ativa",
                                "inativa": "Inativa",
                                "suspensa": "Suspensa",
                            }
                            status_select = (
                                ui.select(status_opts, value=state["status"], label="Status")
                                .props("outlined dense")
                                .classes("w-36")
                            )
                            mes_sel = (
                                ui.select(MESES_PT, value=state["mes"], label="Comp. Mês")
                                .props("outlined dense")
                                .classes("w-36")
                            )
                            ano_in = (
                                ui.number("Ano", value=state["ano"], min=2000, max=2100, step=1)
                                .props("outlined dense")
                                .classes("w-24")
                            )
                            prazo_sel = (
                                ui.select(
                                    {
                                        "todos": "Todos os Prazos",
                                        "atrasado": "Com Atraso Legal",
                                        "atencao": "Na Meta Interna (Atenção)",
                                        "sem_registro": "Sem Confirmação no Mês",
                                        "ok": "Tudo Concluído (OK)",
                                    },
                                    value=state["prazo_filtro"],
                                    label="Situação / Prazo",
                                )
                                .props("outlined dense")
                                .classes("w-52")
                            )

                    with SessionLocal() as db:
                        stmt = select(Empresa)
                        if not is_admin and user_info.get("responsavel_id"):
                            stmt = stmt.where(
                                Empresa.responsavel_id == uuid.UUID(user_info["responsavel_id"])
                            )
                        if state["cont"] == "sem_cont":
                            stmt = stmt.where(Empresa.contabilidade_id.is_(None))
                        elif state["cont"] and state["cont"] != "all":
                            stmt = stmt.where(Empresa.contabilidade_id == uuid.UUID(state["cont"]))
                        if state["q"].strip():
                            term = f"%{state['q'].strip()}%"
                            stmt = stmt.where(
                                or_(
                                    Empresa.razao_social.ilike(term),
                                    Empresa.nome_fantasia.ilike(term),
                                    Empresa.cnpj.ilike(term),
                                    Empresa.codigo.ilike(term),
                                    Empresa.municipio.ilike(term),
                                )
                            )
                        if state["regime"] != "todos":
                            stmt = stmt.where(Empresa.regime == RegimeEnum(state["regime"]))
                        if state["status"] != "todos":
                            stmt = stmt.where(Empresa.status == StatusEmpresaEnum(state["status"]))

                        empresas_todas = list(db.scalars(stmt.order_by(Empresa.razao_social)).all())
                        resp_map_emp = {
                            r.id: r.nome for r in db.scalars(select(ResponsavelOperacional)).all()
                        }
                        comp_map = {
                            c.empresa_id: c
                            for c in db.scalars(
                                select(Competencia).where(
                                    Competencia.mes == int(state["mes"]),
                                    Competencia.ano == int(state["ano"]),
                                )
                            ).all()
                        }
                        cid_param = (
                            uuid.UUID(state["cont"])
                            if state["cont"] not in ("", "all", "sem_cont")
                            else None
                        )
                        rid_param = (
                            uuid.UUID(user_info["responsavel_id"])
                            if (not is_admin and user_info.get("responsavel_id"))
                            else None
                        )
                        itens_rel, _ = gerar_relatorio_gerencial(
                            db=db,
                            mes=int(state["mes"]),
                            ano=int(state["ano"]),
                            contabilidade_id=cid_param,
                            responsavel_id=rid_param,
                        )

                    # Agrupa pendências e prazos por empresa
                    itens_by_emp: dict[str, list] = defaultdict(list)
                    for it in itens_rel:
                        itens_by_emp[str(it.empresa_id)].append(it)

                    empresa_cards_data = []
                    kpi_cont = {"atrasado": 0, "atencao": 0, "sem_registro": 0, "ok": 0}
                    for e in empresas_todas:
                        ek = str(e.id)
                        emp_itens = itens_by_emp.get(ek, [])
                        comp = comp_map.get(e.id)
                        pendentes = [i for i in emp_itens if not i.concluido]
                        atrasados = [i for i in pendentes if i.prazo_status == "atrasado"]
                        atencao = [i for i in pendentes if i.prazo_status == "atencao"]
                        concluidos = len(emp_itens) - len(pendentes)
                        sem_registro = comp is None or concluidos == 0

                        if atrasados:
                            st_key, st_lbl, st_col = "atrasado", f"{len(atrasados)} atraso(s)", "negative"
                        elif atencao:
                            st_key, st_lbl, st_col = "atencao", f"{len(atencao)} atenção", "warning"
                        elif sem_registro and emp_itens:
                            st_key, st_lbl, st_col = "sem_registro", "Sem confirmação", "grey"
                        elif not pendentes and emp_itens:
                            st_key, st_lbl, st_col = "ok", "Tudo OK", "positive"
                        else:
                            st_key, st_lbl, st_col = "no_prazo", "No prazo", "info"

                        if st_key in kpi_cont:
                            kpi_cont[st_key] += 1

                        if state["prazo_filtro"] != "todos" and st_key != state["prazo_filtro"]:
                            continue

                        if not pendentes:
                            faltam_txt = "Nenhuma pendência"
                        else:
                            nomes_faltam = [i.label for i in pendentes[:3]]
                            extra = len(pendentes) - 3
                            faltam_txt = ", ".join(nomes_faltam) + (f" +{extra}" if extra > 0 else "")

                        empresa_cards_data.append(
                            {
                                "id": ek,
                                "razao_social": e.razao_social,
                                "cnpj": e.cnpj,
                                "regime": e.regime.label,
                                "regime_color": e.regime.badge_color,
                                "responsavel": (
                                    resp_map_emp.get(e.responsavel_id, e.responsavel or "-")
                                    if e.responsavel_id
                                    else (e.responsavel or "-")
                                ),
                                "progresso": f"{concluidos}/{len(emp_itens)}",
                                "faltam": faltam_txt,
                                "qtd_faltam": len(pendentes),
                                "prazo_label": st_lbl,
                                "prazo_color": st_col,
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
                                        "status": p.prazo_status,
                                    }
                                    for p in pendentes
                                ],
                            }
                        )

                    # Barra compacta de alertas / resumo da contabilidade
                    with ui.row().classes("w-full grid grid-cols-2 md:grid-cols-4 gap-3"):
                        for k_lbl, k_val, k_cor in [
                            ("Com Atraso Legal", kpi_cont["atrasado"], "#DC2626"),
                            ("Na Meta Interna (Atenção)", kpi_cont["atencao"], "#D97706"),
                            ("Sem Confirmação no Mês", kpi_cont["sem_registro"], "#64748B"),
                            ("Tudo Concluído (OK)", kpi_cont["ok"], "#059669"),
                        ]:
                            with ui.card().classes("p-3 bg-white border border-slate-200 rounded-xl").style(
                                f"border-left: 4px solid {k_cor};"
                            ):
                                ui.label(k_lbl).classes("text-[11px] font-semibold text-slate-500")
                                ui.label(str(k_val)).classes("text-xl font-bold text-slate-800")

                    total = len(empresa_cards_data)
                    total_pages = max(1, (total + state["page_size"] - 1) // state["page_size"])
                    if state["page"] > total_pages:
                        state["page"] = total_pages
                    start_idx = (state["page"] - 1) * state["page_size"]
                    rows_data = empresa_cards_data[start_idx : start_idx + state["page_size"]]

                    ui.label(f"{total} empresa(s) encontrada(s)").classes("text-xs text-slate-500")

                    if not rows_data:
                        with ui.card().classes("w-full p-8 items-center text-center bg-white rounded-xl"):
                            ui.icon("inbox", size="xl").classes("text-slate-300")
                            ui.label("Nenhuma empresa encontrada com os filtros atuais.").classes(
                                "text-slate-500"
                            )
                    else:
                        columns = [
                            {"name": "razao_social", "label": "Empresa", "field": "razao_social", "align": "left", "sortable": True},
                            {"name": "regime", "label": "Regime", "field": "regime", "align": "left"},
                            {"name": "responsavel", "label": "Operacional", "field": "responsavel", "align": "left"},
                            {"name": "progresso", "label": "Feitas", "field": "progresso", "align": "center"},
                            {"name": "faltam", "label": "Obrigações que Faltam", "field": "faltam", "align": "left"},
                            {"name": "prazo_label", "label": "Prazo", "field": "prazo_label", "align": "center"},
                            {"name": "acoes", "label": "Ações", "field": "id", "align": "right"},
                        ]
                        tbl = ui.table(columns=columns, rows=rows_data, row_key="id").classes(
                            "w-full bg-white rounded-xl shadow-sm"
                        )
                        tbl.add_slot(
                            "body-cell-regime",
                            """
                            <q-td :props="props">
                                <q-badge :style="{backgroundColor: props.row.regime_color}" class="text-white q-pa-xs">
                                    {{ props.value }}
                                </q-badge>
                            </q-td>
                            """,
                        )
                        tbl.add_slot(
                            "body-cell-prazo_label",
                            """
                            <q-td :props="props">
                                <q-badge :color="props.row.prazo_color">{{ props.value }}</q-badge>
                            </q-td>
                            """,
                        )
                        tbl.add_slot(
                            "body-cell-acoes",
                            """
                            <q-td :props="props">
                                <q-btn v-if="props.row.qtd_faltam > 0" flat dense color="warning" icon="list_alt"
                                    :label="'Faltam (' + props.row.qtd_faltam + ')'"
                                    @click="$parent.$emit('ver_faltam', props.row)" />
                                <q-btn flat dense color="primary" icon="open_in_new" label="Abrir"
                                    @click="$parent.$emit('open_empresa', props.row.id)" />
                            </q-td>
                            """,
                        )
                        tbl.on("ver_faltam", lambda e: open_faltam_dialog(e.args))
                        tbl.on("open_empresa", lambda e: ui.navigate.to(f"/empresas/{e.args}"))

                    def open_faltam_dialog(row_emp: dict) -> None:
                        with ui.dialog() as dlg_f, ui.card().classes("w-full max-w-2xl p-6"):
                            with ui.row().classes("w-full items-center justify-between mb-3"):
                                with ui.column().classes("gap-0"):
                                    ui.label(row_emp["razao_social"]).classes("text-lg font-bold text-slate-800")
                                    ui.label(
                                        f"Pendências da Competência {int(state['mes']):02d}/{int(state['ano'])} • CNPJ: {row_emp['cnpj']}"
                                    ).classes("text-xs text-slate-500")
                                ui.badge(row_emp["prazo_label"], color=row_emp["prazo_color"])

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
                                    "Abrir Empresa para Preencher",
                                    icon="open_in_new",
                                    on_click=lambda: (dlg_f.close(), ui.navigate.to(f"/empresas/{row_emp['id']}")),
                                ).props("no-caps color=primary")
                        dlg_f.open()

                    with ui.row().classes("w-full justify-end items-center gap-2"):
                        ui.button(
                            icon="chevron_left",
                            on_click=lambda: _set_page(state["page"] - 1),
                        ).props("flat dense").set_enabled(state["page"] > 1)
                        ui.label(f"Página {state['page']} de {total_pages}").classes(
                            "text-sm text-slate-600"
                        )
                        ui.button(
                            icon="chevron_right",
                            on_click=lambda: _set_page(state["page"] + 1),
                        ).props("flat dense").set_enabled(state["page"] < total_pages)

                    def on_filter_change() -> None:
                        state["q"] = search_input.value or ""
                        state["regime"] = regime_select.value or "todos"
                        state["status"] = status_select.value or "todos"
                        state["prazo_filtro"] = prazo_sel.value or "todos"
                        state["mes"] = int(mes_sel.value or date.today().month)
                        state["ano"] = int(ano_in.value or date.today().year)
                        state["page"] = 1
                        _render_empresas_da_contabilidade()

                    search_input.on("keydown.enter", lambda _: on_filter_change())
                    regime_select.on("update:model-value", lambda _: on_filter_change())
                    status_select.on("update:model-value", lambda _: on_filter_change())
                    prazo_sel.on("update:model-value", lambda _: on_filter_change())
                    mes_sel.on("update:model-value", lambda _: on_filter_change())
                    ano_in.on("update:model-value", lambda _: on_filter_change())

            def _set_page(new_page: int) -> None:
                state["page"] = max(1, new_page)
                refresh_view()

            def refresh_view() -> None:
                if is_admin and not state["cont"]:
                    _render_contabilidades_view()
                else:
                    _render_empresas_da_contabilidade()

            def _export_cont_report(formato: str) -> None:
                mes, ano = int(state["mes"]), int(state["ano"])
                cid = (
                    uuid.UUID(state["cont"])
                    if state["cont"] not in ("", "all", "sem_cont")
                    else None
                )
                with SessionLocal() as db:
                    itens, resumo = gerar_relatorio_gerencial(
                        db=db, mes=mes, ano=ano, contabilidade_id=cid
                    )
                if formato == "pdf":
                    content = exportar_relatorio_gerencial_pdf(itens, resumo, mes, ano)
                    ui.download(content, f"Terceirize_Contabilidade_{mes:02d}-{ano}.pdf")
                else:
                    content = exportar_relatorio_gerencial_xlsx(itens, resumo, mes, ano)
                    ui.download(content, f"Terceirize_Contabilidade_{mes:02d}-{ano}.xlsx")
                ui.notify("Relatório exportado!", type="positive")

            def export_filtered() -> None:
                with SessionLocal() as db:
                    stmt = _build_stmt(db)
                    empresas = list(db.scalars(stmt.order_by(Empresa.razao_social)).all())
                    content = exportar_empresas_filtradas_xlsx(db, empresas)
                ui.download(content, "Terceirize_Empresas_Consolidado.xlsx")
                ui.notify("Planilha consolidada exportada!", type="positive")

            def open_new_empresa_dialog() -> None:
                with SessionLocal() as db:
                    cont_opts = {
                        "": "Nenhuma",
                        **{
                            str(c.id): c.nome
                            for c in db.scalars(
                                select(Contabilidade).where(Contabilidade.ativo.is_(True)).order_by(Contabilidade.nome)
                            ).all()
                        },
                    }
                    resp_opts = _usuario_responsavel_options(db)
                    muns_list = list(
                        db.scalars(select(Municipio).where(Municipio.ativo.is_(True)).order_by(Municipio.nome)).all()
                    )
                    mun_opts = {"": "Selecione um município...", **{str(m.id): f"{m.nome} ({m.uf})" if m.uf else m.nome for m in muns_list}}
                    mun_info = {str(m.id): m for m in muns_list}

                default_cont = state["cont"] if state["cont"] not in ("", "all", "sem_cont") else ""

                with ui.dialog() as dlg, ui.card().classes("w-full max-w-lg p-6"):
                    ui.label("Cadastrar Nova Empresa").classes("text-lg font-bold text-slate-800 mb-3")
                    cod_in = ui.input("Código (COD)").classes("w-full")
                    raz_in = ui.input("Razão Social *").classes("w-full")
                    cnpj_in = ui.input("CNPJ * (14 dígitos)").classes("w-full")
                    reg_in = ui.select(
                        {r.value: r.label for r in RegimeEnum},
                        value=RegimeEnum.SIMPLES_NACIONAL.value,
                        label="Regime *",
                    ).classes("w-full")
                    cont_in = ui.select(
                        cont_opts,
                        value=_safe_select_val(cont_opts, default_cont),
                        label="Contabilidade",
                    ).classes("w-full")
                    resp_in = ui.select(resp_opts, value="", label="Responsável Operacional").classes("w-full")
                    with ui.row().classes("w-full gap-2"):
                        possui_ie_in = ui.select({"Sim": "Sim", "Não": "Não"}, value="Não", label="Possui I.E?").classes("w-32")
                        ie_in = ui.input("Número da Inscrição Estadual").classes("flex-1")
                    with ui.row().classes("w-full gap-2"):
                        mun_sel = ui.select(mun_opts, value="", label="Município").classes("flex-1")
                        iss_in = ui.input("Vencimento ISS (Automático)", value="").props("readonly").classes("w-44")

                    def _on_mun_change() -> None:
                        m_obj = mun_info.get(mun_sel.value)
                        if m_obj:
                            iss_in.value = f"Dia {m_obj.dia_vencimento_iss} ({m_obj.regra_feriado_iss})"
                        else:
                            iss_in.value = ""

                    mun_sel.on("update:model-value", lambda _: _on_mun_change())

                    def save_new() -> None:
                        digits = only_digits(cnpj_in.value)
                        if not raz_in.value or len(digits) != 14:
                            ui.notify("Informe Razão Social e um CNPJ válido com 14 dígitos.", type="warning")
                            return
                        cnpj_fmt = format_cnpj(digits)
                        with SessionLocal() as db:
                            if db.scalar(select(Empresa).where(Empresa.cnpj == cnpj_fmt)):
                                ui.notify("CNPJ já cadastrado no sistema.", type="negative")
                                return
                            user_obj = _current_user_obj(db)
                            resp_id = uuid.UUID(resp_in.value) if resp_in.value else None
                            resp_nome = resp_opts.get(resp_in.value) if resp_in.value else None
                            m_obj = mun_info.get(mun_sel.value)
                            emp = Empresa(
                                codigo=cod_in.value or None,
                                razao_social=raz_in.value.strip(),
                                cnpj=cnpj_fmt,
                                regime=RegimeEnum(reg_in.value),
                                contabilidade_id=uuid.UUID(cont_in.value) if cont_in.value else None,
                                responsavel_id=resp_id,
                                responsavel=resp_nome,
                                possui_ie=possui_ie_in.value,
                                inscricao_estadual=ie_in.value.strip() if ie_in.value else None,
                                municipio_id=m_obj.id if m_obj else None,
                                municipio=m_obj.nome if m_obj else None,
                                vencimento_iss=iss_in.value or None,
                            )
                            db.add(emp)
                            db.flush()
                            registrar_auditoria(
                                db,
                                user_obj.id if user_obj else None,
                                "empresa",
                                emp.id,
                                "CRIAR",
                                None,
                                serialize_for_audit(emp),
                            )
                            db.commit()
                        dlg.close()
                        ui.notify("Empresa cadastrada com sucesso!", type="positive")
                        refresh_view()

                    with ui.row().classes("w-full justify-end gap-2 mt-4"):
                        ui.button("Cancelar", on_click=dlg.close).props("flat no-caps")
                        ui.button("Salvar", on_click=save_new).props("no-caps color=primary")
                dlg.open()

            refresh_view()

    @ui.page("/empresas/{empresa_id}")
    def empresa_detail_page(empresa_id: str) -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return
        is_admin_user = user_info.get("perfil") == "admin"

        try:
            emp_uuid = uuid.UUID(empresa_id)
        except ValueError:
            ui.navigate.to("/empresas")
            return

        with SessionLocal() as db:
            empresa = db.get(Empresa, emp_uuid)
            if not empresa:
                ui.notify("Empresa não encontrada.", type="negative")
                ui.navigate.to("/empresas")
                return
            if (
                not is_admin_user
                and user_info.get("responsavel_id")
                and empresa.responsavel_id != uuid.UUID(user_info["responsavel_id"])
            ):
                ui.notify("Acesso restrito às empresas da sua carteira.", type="warning")
                ui.navigate.to("/meu-painel")
                return

        comp_state = {"mes": date.today().month, "ano": date.today().year}
        back_url = (
            f"/empresas?cont={empresa.contabilidade_id}"
            if (is_admin_user and empresa.contabilidade_id)
            else "/empresas"
        )

        with app_shell("/empresas", ""):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
                with ui.row().classes("items-center gap-3"):
                    ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to(back_url)).props("flat round")
                    with ui.column().classes("gap-0"):
                        ui.label(empresa.razao_social).classes("text-2xl font-bold text-slate-800")
                        ui.label(f"CNPJ: {empresa.cnpj}  •  Cód: {empresa.codigo or '-'}").classes(
                            "text-sm text-slate-500"
                        )
                with ui.row().classes("items-center gap-3"):
                    regime_badge(empresa.regime)
                    if is_admin_user:
                        ui.button(
                            "Excluir Empresa",
                            icon="delete",
                            on_click=lambda: confirm_delete_empresa(),
                        ).props("outline dense no-caps color=negative")

            def confirm_delete_empresa() -> None:
                with ui.dialog() as dlg_del, ui.card().classes("p-6 max-w-sm"):
                    ui.label("Excluir Empresa?").classes("text-lg font-bold text-slate-800")
                    ui.label(
                        f"Deseja excluir permanentemente '{empresa.razao_social}' e todas as suas competências?"
                    ).classes("text-sm text-slate-600 mt-1")

                    def do_del_emp() -> None:
                        with SessionLocal() as db:
                            emp_db = db.get(Empresa, emp_uuid)
                            user_obj = _current_user_obj(db)
                            if emp_db:
                                registrar_auditoria(
                                    db,
                                    user_obj.id if user_obj else None,
                                    "empresa",
                                    emp_db.id,
                                    "EXCLUIR",
                                    serialize_for_audit(emp_db),
                                    None,
                                )
                                db.delete(emp_db)
                                db.commit()
                        dlg_del.close()
                        ui.notify("Empresa excluída!", type="info")
                        ui.navigate.to(back_url)

                    with ui.row().classes("w-full justify-end gap-2 mt-4"):
                        ui.button("Cancelar", on_click=dlg_del.close).props("flat no-caps")
                        ui.button("Excluir", on_click=do_del_emp).props("no-caps color=negative")
                dlg_del.open()

            with ui.tabs().classes("w-full") as tabs:
                tab_comp = ui.tab("Regime & Competência", icon="calendar_month")
                tab_cad = ui.tab("Dados Cadastrais", icon="business")
                tab_obrig = ui.tab("Obrigações Aplicáveis", icon="checklist") if is_admin_user else None
                tab_hist = ui.tab("Histórico Mensal", icon="history")
                tab_exp = ui.tab("Exportar", icon="download")

            with ui.tab_panels(tabs, value=tab_comp).classes("w-full bg-transparent"):
                # ABA 1: REGIME & COMPETÊNCIA
                with ui.tab_panel(tab_comp).classes("p-0 pt-4"):
                    comp_container = ui.column().classes("w-full gap-4")

                    def render_competencia() -> None:
                        comp_container.clear()
                        with SessionLocal() as db:
                            emp_db = db.get(Empresa, emp_uuid)
                            campos = list(
                                db.scalars(
                                    select(RegimeCampo)
                                    .where(
                                        RegimeCampo.regime == emp_db.regime,
                                        RegimeCampo.ativo.is_(True),
                                    )
                                    .order_by(RegimeCampo.grupo, RegimeCampo.ordem, RegimeCampo.label)
                                ).all()
                            )
                            comp = db.scalar(
                                select(Competencia).where(
                                    Competencia.empresa_id == emp_uuid,
                                    Competencia.mes == comp_state["mes"],
                                    Competencia.ano == comp_state["ano"],
                                )
                            )
                            user_obj = _current_user_obj(db)
                            is_admin = user_obj and user_obj.perfil == PerfilUsuarioEnum.ADMIN

                        is_closed = comp is not None and comp.status == StatusCompetenciaEnum.FECHADA
                        dados_atuais = dict(comp.dados_especificos) if comp else {}
                        prazos_custom = dict(dados_atuais.get("_prazos_internos") or {})
                        desativadas = set(emp_db.obrigacoes_desativadas or [])
                        inputs_map: dict[str, ui.element] = {}
                        prazos_map: dict[str, ui.element] = {}

                        with comp_container:
                            with ui.card().classes("w-full p-4"):
                                with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
                                    with ui.row().classes("items-center gap-3"):
                                        mes_sel = (
                                            ui.select(MESES_PT, value=comp_state["mes"], label="Mês")
                                            .props("outlined dense")
                                            .classes("w-40")
                                        )
                                        ano_num = (
                                            ui.number(
                                                "Ano",
                                                value=comp_state["ano"],
                                                min=2000,
                                                max=2100,
                                                step=1,
                                            )
                                            .props("outlined dense")
                                            .classes("w-28")
                                        )

                                        def change_period() -> None:
                                            comp_state["mes"] = int(mes_sel.value)
                                            comp_state["ano"] = int(ano_num.value)
                                            render_competencia()

                                        mes_sel.on("update:model-value", lambda _: change_period())
                                        ano_num.on("update:model-value", lambda _: change_period())

                                    with ui.row().classes("items-center gap-2"):
                                        status_text = (
                                            "FECHADA"
                                            if is_closed
                                            else ("ABERTA" if comp else "NOVA COMPETÊNCIA")
                                        )
                                        status_color = (
                                            "negative" if is_closed else ("positive" if comp else "grey")
                                        )
                                        ui.badge(status_text, color=status_color).classes("px-3 py-1")

                                        if comp and not is_closed:
                                            ui.button(
                                                "Fechar Mês",
                                                icon="lock",
                                                on_click=lambda: do_fechar(),
                                            ).props("outline no-caps color=warning")
                                        elif is_closed and is_admin:
                                            ui.button(
                                                "Reabrir Mês",
                                                icon="lock_open",
                                                on_click=lambda: do_reabrir(),
                                            ).props("outline no-caps color=primary")

                            grupos: dict[str, list[RegimeCampo]] = defaultdict(list)
                            for c in campos:
                                if c.chave in desativadas:
                                    continue
                                grupos[c.grupo].append(c)

                            ant_opts = {d: f"{d}d antes" for d in ANTECEDENCIA_OPCOES}

                            for grupo_nome, grupo_campos in grupos.items():
                                with ui.card().classes("w-full p-4"):
                                    ui.label(grupo_nome).classes(
                                        "text-sm font-bold text-slate-700 uppercase tracking-wide mb-3"
                                    )
                                    with ui.grid(columns=2).classes("w-full gap-3"):
                                        for campo in grupo_campos:
                                            val = dados_atuais.get(campo.chave)
                                            venc_info = (
                                                f" (Venc. dia {campo.dia_vencimento_legal})"
                                                if campo.dia_vencimento_legal
                                                else (
                                                    f" ({campo.prazo_legal_texto})"
                                                    if campo.prazo_legal_texto
                                                    else ""
                                                )
                                            )
                                            label_txt = f"{campo.label}{venc_info}{' *' if campo.obrigatorio else ''}"
                                            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                                                if campo.tipo == TipoCampoEnum.SELECAO and campo.opcoes:
                                                    el = ui.select(
                                                        campo.opcoes,
                                                        value=val,
                                                        label=label_txt,
                                                        clearable=True,
                                                    ).props("outlined dense").classes("flex-1")
                                                elif campo.tipo == TipoCampoEnum.BOOLEANO:
                                                    el = ui.switch(label_txt, value=bool(val)).classes("flex-1")
                                                else:
                                                    el = ui.input(
                                                        label_txt,
                                                        value="" if val is None else str(val),
                                                    ).props("outlined dense").classes("flex-1")

                                                if campo.tipo != TipoCampoEnum.BOOLEANO and not is_closed:
                                                    with ui.row().classes("items-center gap-0 no-wrap"):
                                                        ui.button(
                                                            "OK",
                                                            on_click=lambda target_el=el: setattr(target_el, "value", "OK"),
                                                        ).props("flat dense size=sm color=positive").tooltip("Marcar como OK")
                                                        ui.button(
                                                            "NS",
                                                            on_click=lambda target_el=el: setattr(target_el, "value", "NS"),
                                                        ).props("flat dense size=sm color=warning").tooltip("Não Lançado (NS)")

                                                if (
                                                    campo.grupo == "IMPOSTOS" or campo.dispara_email_cliente
                                                ) and not is_closed:
                                                    ui.button(
                                                        icon="send",
                                                        on_click=lambda c_obj=campo: open_enviar_guia_dialog(
                                                            c_obj.chave, c_obj.label
                                                        ),
                                                    ).props("flat dense color=primary").tooltip(
                                                        "Anexar e Enviar Guia ao Cliente/Contabilidade"
                                                    )

                                                ant_val = int(prazos_custom.get(campo.chave, campo.antecedencia_dias or 5))
                                                if ant_val not in ant_opts:
                                                    ant_val = 5
                                                p_el = ui.select(
                                                    ant_opts,
                                                    value=ant_val,
                                                    label="Meta",
                                                ).props("outlined dense").classes("w-28")

                                                if is_closed:
                                                    el.disable()
                                                    p_el.disable()
                                                inputs_map[campo.chave] = el
                                                prazos_map[campo.chave] = p_el

                            with ui.row().classes("w-full justify-end gap-3"):
                                save_btn = ui.button(
                                    f"Salvar Competência ({comp_state['mes']:02d}/{comp_state['ano']})",
                                    icon="save",
                                    on_click=lambda: do_save_comp(),
                                ).props("no-caps color=primary")
                                if is_closed:
                                    save_btn.disable()

                        def open_enviar_guia_dialog(chave_ob: str, label_ob: str) -> None:
                            with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-6"):
                                ui.label(f"Enviar Guia — {label_ob}").classes("text-lg font-bold mb-2")
                                ui.label(
                                    f"Competência: {comp_state['mes']:02d}/{comp_state['ano']} • "
                                    "Ao enviar o PDF, o sistema registra a guia e dá baixa automática."
                                ).classes("text-xs text-slate-500 mb-3")

                                def _on_up(e) -> None:
                                    with SessionLocal() as db:
                                        usr_db = _current_user_obj(db)
                                        res = processar_upload_guia(
                                            db=db,
                                            nome_arquivo=e.name,
                                            file_bytes=e.content.read(),
                                            mes=comp_state["mes"],
                                            ano=comp_state["ano"],
                                            usuario=usr_db,
                                            empresa_id_forcado=emp_uuid,
                                            chave_obrigacao_forcada=chave_ob,
                                        )
                                    dlg.close()
                                    ui.notify(
                                        res.mensagem,
                                        type="positive" if res.baixa_realizada else "info",
                                    )
                                    render_competencia()
                                    render_historico()

                                ui.upload(
                                    label="Selecionar PDF da Guia",
                                    auto_upload=True,
                                    on_upload=_on_up,
                                ).props("accept=.pdf").classes("w-full")

                                with ui.row().classes("w-full justify-end mt-3"):
                                    ui.button("Fechar", on_click=dlg.close).props("flat no-caps")
                            dlg.open()

                        def do_save_comp() -> None:
                            payload_dados = {}
                            for key, el in inputs_map.items():
                                v = el.value
                                payload_dados[key] = None if v == "" else v
                            payload_dados["_prazos_internos"] = {
                                key: int(p_el.value) for key, p_el in prazos_map.items()
                            }
                            try:
                                with SessionLocal() as db:
                                    emp_db = db.get(Empresa, emp_uuid)
                                    user_obj = _current_user_obj(db)
                                    upsert_competencia(
                                        db=db,
                                        empresa=emp_db,
                                        mes=comp_state["mes"],
                                        ano=comp_state["ano"],
                                        dados_especificos=payload_dados,
                                        usuario=user_obj,
                                    )
                                    db.commit()
                                ui.notify("Competência salva com sucesso!", type="positive")
                                render_competencia()
                                render_historico()
                            except Exception as exc:
                                ui.notify(str(getattr(exc, "detail", exc)), type="negative")

                        def do_fechar() -> None:
                            with SessionLocal() as db:
                                comp_db = db.scalar(
                                    select(Competencia).where(
                                        Competencia.empresa_id == emp_uuid,
                                        Competencia.mes == comp_state["mes"],
                                        Competencia.ano == comp_state["ano"],
                                    )
                                )
                                user_obj = _current_user_obj(db)
                                if comp_db and user_obj:
                                    fechar_competencia(db, comp_db, user_obj)
                                    db.commit()
                            ui.notify("Competência fechada!", type="info")
                            render_competencia()
                            render_historico()

                        def do_reabrir() -> None:
                            with SessionLocal() as db:
                                comp_db = db.scalar(
                                    select(Competencia).where(
                                        Competencia.empresa_id == emp_uuid,
                                        Competencia.mes == comp_state["mes"],
                                        Competencia.ano == comp_state["ano"],
                                    )
                                )
                                user_obj = _current_user_obj(db)
                                if comp_db and user_obj:
                                    reabrir_competencia(db, comp_db, user_obj)
                                    db.commit()
                            ui.notify("Competência reaberta!", type="positive")
                            render_competencia()
                            render_historico()

                    render_competencia()

                # ABA 2: DADOS CADASTRAIS
                with ui.tab_panel(tab_cad).classes("p-0 pt-4"):
                    with SessionLocal() as db:
                        cont_opts_cad = {
                            "": "Nenhuma",
                            **{
                                str(c.id): c.nome
                                for c in db.scalars(
                                    select(Contabilidade).where(Contabilidade.ativo.is_(True)).order_by(Contabilidade.nome)
                                ).all()
                            },
                        }
                        resp_opts_cad = _usuario_responsavel_options(db)
                        if empresa.responsavel_id and str(empresa.responsavel_id) not in resp_opts_cad:
                            r_legado = db.get(ResponsavelOperacional, empresa.responsavel_id)
                            if r_legado:
                                resp_opts_cad[str(r_legado.id)] = f"{r_legado.nome} (Legado)"
                        muns_cad = list(
                            db.scalars(
                                select(Municipio).where(Municipio.ativo.is_(True)).order_by(Municipio.nome)
                            ).all()
                        )
                        mun_opts_cad = {
                            "": "Selecione um município...",
                            **{str(m.id): f"{m.nome} ({m.uf})" if m.uf else m.nome for m in muns_cad},
                        }
                        mun_info_cad = {str(m.id): m for m in muns_cad}

                    with ui.card().classes("w-full p-5"):
                        with ui.grid(columns=2).classes("w-full gap-4"):
                            c_cod = ui.input("Código", value=empresa.codigo or "").props("outlined dense")
                            c_raz = ui.input("Razão Social *", value=empresa.razao_social).props("outlined dense")
                            c_cnpj = ui.input("CNPJ *", value=empresa.cnpj).props("outlined dense")
                            c_reg = ui.select(
                                {r.value: r.label for r in RegimeEnum},
                                value=empresa.regime.value,
                                label="Regime",
                            ).props("outlined dense")
                            c_cont = ui.select(
                                cont_opts_cad,
                                value=_safe_select_val(
                                    cont_opts_cad, str(empresa.contabilidade_id) if empresa.contabilidade_id else ""
                                ),
                                label="Contabilidade Responsável",
                            ).props("outlined dense")
                            c_resp_sel = ui.select(
                                resp_opts_cad,
                                value=_safe_select_val(
                                    resp_opts_cad, str(empresa.responsavel_id) if empresa.responsavel_id else ""
                                ),
                                label="Responsável Operacional",
                            ).props("outlined dense")
                            c_ie_possui = ui.select(
                                {"Sim": "Sim", "Não": "Não"},
                                value=empresa.possui_ie if empresa.possui_ie in ("Sim", "Não") else "Não",
                                label="Possui Inscrição Estadual?",
                            ).props("outlined dense")
                            c_ie_num = ui.input(
                                "Número da Inscrição Estadual",
                                value=empresa.inscricao_estadual or "",
                            ).props("outlined dense")
                            c_mun_sel = ui.select(
                                mun_opts_cad,
                                value=_safe_select_val(
                                    mun_opts_cad, str(empresa.municipio_id) if empresa.municipio_id else ""
                                ),
                                label="Município",
                            ).props("outlined dense")
                            c_iss = ui.input(
                                "Vencimento ISS (Automático pelo Município)",
                                value=empresa.vencimento_iss or "",
                            ).props("outlined dense readonly")

                            def _on_cad_mun_change() -> None:
                                m_obj = mun_info_cad.get(c_mun_sel.value)
                                if m_obj:
                                    c_iss.value = f"Dia {m_obj.dia_vencimento_iss} ({m_obj.regra_feriado_iss})"
                                else:
                                    c_iss.value = ""

                            c_mun_sel.on("update:model-value", lambda _: _on_cad_mun_change())
                            c_notas = ui.input("Tipo de Notas", value=empresa.tipo_notas or "").props(
                                "outlined dense"
                            )
                            c_status = ui.select(
                                {s.value: s.value.capitalize() for s in StatusEmpresaEnum},
                                value=empresa.status.value,
                                label="Status",
                            ).props("outlined dense")
                        c_obs = ui.textarea("Observações", value=empresa.observacoes or "").props(
                            "outlined dense"
                        ).classes("w-full mt-3")

                        def save_cadastral() -> None:
                            digits = only_digits(c_cnpj.value)
                            if not c_raz.value or len(digits) != 14:
                                ui.notify("Razão Social e CNPJ (14 dígitos) são obrigatórios.", type="warning")
                                return
                            with SessionLocal() as db:
                                emp_db = db.get(Empresa, emp_uuid)
                                user_obj = _current_user_obj(db)
                                antes = serialize_for_audit(emp_db)
                                emp_db.codigo = c_cod.value or None
                                emp_db.razao_social = c_raz.value.strip()
                                emp_db.cnpj = format_cnpj(digits)
                                emp_db.regime = RegimeEnum(c_reg.value)
                                emp_db.contabilidade_id = uuid.UUID(c_cont.value) if c_cont.value else None
                                emp_db.responsavel_id = uuid.UUID(c_resp_sel.value) if c_resp_sel.value else None
                                emp_db.responsavel = (
                                    resp_opts_cad.get(c_resp_sel.value) if c_resp_sel.value else None
                                )
                                emp_db.possui_ie = c_ie_possui.value
                                emp_db.inscricao_estadual = c_ie_num.value.strip() if c_ie_num.value else None
                                m_obj_cad = mun_info_cad.get(c_mun_sel.value)
                                emp_db.municipio_id = m_obj_cad.id if m_obj_cad else None
                                emp_db.municipio = m_obj_cad.nome if m_obj_cad else emp_db.municipio
                                emp_db.vencimento_iss = c_iss.value or None
                                emp_db.tipo_notas = c_notas.value or None
                                emp_db.status = StatusEmpresaEnum(c_status.value)
                                emp_db.observacoes = c_obs.value or None
                                db.flush()
                                registrar_auditoria(
                                    db,
                                    user_obj.id if user_obj else None,
                                    "empresa",
                                    emp_db.id,
                                    "ATUALIZAR",
                                    antes,
                                    serialize_for_audit(emp_db),
                                )
                                db.commit()
                            ui.notify("Dados cadastrais atualizados!", type="positive")

                        if is_admin_user:
                            with ui.row().classes("w-full justify-end items-center gap-2 mt-4"):
                                ui.button(
                                    icon="delete",
                                    on_click=lambda: confirm_delete_empresa(),
                                ).props("outline color=negative").tooltip("Excluir Empresa")
                                ui.button("Salvar Dados Cadastrais", icon="save", on_click=save_cadastral).props(
                                    "no-caps color=primary"
                                )
                        else:
                            for w_cad in (
                                c_cod, c_raz, c_cnpj, c_reg, c_cont, c_resp_sel,
                                c_ie_possui, c_ie_num, c_mun_sel, c_notas, c_status, c_obs
                            ):
                                w_cad.disable()

                # ABA 3: PERSONALIZAÇÃO DE OBRIGAÇÕES APLICÁVEIS (somente Admin)
                if tab_obrig is not None:
                    with ui.tab_panel(tab_obrig).classes("p-0 pt-4"):
                        with SessionLocal() as db:
                            emp_db = db.get(Empresa, emp_uuid)
                            todos_campos = list(
                                db.scalars(
                                    select(RegimeCampo)
                                    .where(RegimeCampo.regime == emp_db.regime, RegimeCampo.ativo.is_(True))
                                    .order_by(RegimeCampo.grupo, RegimeCampo.ordem, RegimeCampo.label)
                                ).all()
                            )
                            desativadas_set = set(emp_db.obrigacoes_desativadas or [])

                        with ui.card().classes("w-full p-5 gap-4"):
                            ui.label(
                                "Desmarque os impostos ou obrigações acessórias que NÃO se aplicam a esta empresa. "
                                "Eles ficarão ocultos na competência mensal e nos relatórios."
                            ).classes("text-sm text-slate-600")

                            checks_map: dict[str, ui.checkbox] = {}
                            grupos_obrig: dict[str, list[RegimeCampo]] = defaultdict(list)
                            for c in todos_campos:
                                grupos_obrig[c.grupo].append(c)

                            for g_nome, g_lista in grupos_obrig.items():
                                ui.label(g_nome).classes("text-xs font-bold text-slate-700 uppercase mt-2")
                                with ui.grid(columns=3).classes("w-full gap-2"):
                                    for c in g_lista:
                                        checks_map[c.chave] = ui.checkbox(
                                            c.label, value=(c.chave not in desativadas_set)
                                        )

                            def save_obrigacoes() -> None:
                                novas_desativadas = [
                                    chave for chave, chk in checks_map.items() if not chk.value
                                ]
                                with SessionLocal() as db:
                                    emp_db = db.get(Empresa, emp_uuid)
                                    emp_db.obrigacoes_desativadas = novas_desativadas
                                    db.commit()
                                ui.notify("Obrigações da empresa atualizadas!", type="positive")
                                render_competencia()

                            with ui.row().classes("w-full justify-end mt-4"):
                                ui.button(
                                    "Salvar Personalização",
                                    icon="save",
                                    on_click=save_obrigacoes,
                                ).props("no-caps color=primary")

                # ABA 3: HISTÓRICO MENSAL
                with ui.tab_panel(tab_hist).classes("p-0 pt-4"):
                    hist_container = ui.column().classes("w-full gap-3")

                    def render_historico() -> None:
                        hist_container.clear()
                        with SessionLocal() as db:
                            comps = list(
                                db.scalars(
                                    select(Competencia)
                                    .where(Competencia.empresa_id == emp_uuid)
                                    .order_by(desc(Competencia.ano), desc(Competencia.mes))
                                ).all()
                            )
                        with hist_container:
                            if not comps:
                                ui.label("Nenhuma competência registrada ainda para esta empresa.").classes(
                                    "text-slate-500 p-4"
                                )
                            else:
                                rows = [
                                    {
                                        "competencia": f"{c.mes:02d}/{c.ano}",
                                        "mes": c.mes,
                                        "ano": c.ano,
                                        "status": c.status.value.upper(),
                                        "preenchidos": sum(
                                            1
                                            for v in (c.dados_especificos or {}).values()
                                            if v is not None and str(v).strip() != ""
                                        ),
                                        "atualizado_em": c.atualizado_em.strftime("%d/%m/%Y %H:%M"),
                                    }
                                    for c in comps
                                ]
                                cols = [
                                    {"name": "competencia", "label": "Competência", "field": "competencia", "align": "left"},
                                    {"name": "status", "label": "Status", "field": "status", "align": "left"},
                                    {"name": "preenchidos", "label": "Campos Preenchidos", "field": "preenchidos", "align": "center"},
                                    {"name": "atualizado_em", "label": "Última Atualização", "field": "atualizado_em", "align": "left"},
                                ]
                                ht = ui.table(columns=cols, rows=rows, row_key="competencia").classes("w-full")
                                ht.on(
                                    "rowClick",
                                    lambda e: _jump_to_comp(e.args[1]["mes"], e.args[1]["ano"]),
                                )

                    def _jump_to_comp(m: int, a: int) -> None:
                        comp_state["mes"] = m
                        comp_state["ano"] = a
                        tabs.value = tab_comp
                        render_competencia()

                    render_historico()

                # ABA 4: EXPORTAR
                with ui.tab_panel(tab_exp).classes("p-0 pt-4"):
                    with ui.card().classes("w-full p-5 max-w-md"):
                        ui.label("Exportar Competência em Excel (.xlsx)").classes(
                            "text-lg font-semibold text-slate-800 mb-3"
                        )
                        exp_mes = ui.select(MESES_PT, value=comp_state["mes"], label="Mês").props(
                            "outlined dense"
                        )
                        exp_ano = ui.number(
                            "Ano", value=comp_state["ano"], min=2000, max=2100, step=1
                        ).props("outlined dense")

                        def do_export() -> None:
                            with SessionLocal() as db:
                                emp_db = db.get(Empresa, emp_uuid)
                                content, filename = exportar_empresa_competencia_xlsx(
                                    db, emp_db, mes=int(exp_mes.value), ano=int(exp_ano.value)
                                )
                            ui.download(content, filename)
                            ui.notify(f"Arquivo {filename} gerado!", type="positive")

                        ui.button("Baixar Excel (.xlsx)", icon="download", on_click=do_export).props(
                            "no-caps color=primary"
                        ).classes("mt-4")
