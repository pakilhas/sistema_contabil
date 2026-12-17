from datetime import date
from pathlib import Path
import uuid

from nicegui import app, ui
from sqlalchemy import desc, select

from backend.core.config import get_settings
from backend.core.database import SessionLocal
from backend.core.security import hash_password
from backend.models import (
    Auditoria,
    Empresa,
    PerfilUsuarioEnum,
    RegimeCampo,
    RegimeEnum,
    ResponsavelOperacional,
    TipoCampoEnum,
    Usuario,
)
from backend.services.audit import registrar_auditoria, serialize_for_audit
from backend.services.excel_service import (
    exportar_empresa_competencia_xlsx,
    exportar_empresas_filtradas_xlsx,
    importar_planilha_excel,
)
from backend.services.prazo_service import ANTECEDENCIA_OPCOES
from backend.services.usuario_service import sync_usuario_responsavel
from backend.services.validators import slugify_key
from frontend.theme import ASSETS_DIR, MESES_PT, app_shell


def register_operacoes_pages() -> None:
    @ui.page("/importar")
    def importar_page() -> None:
        if not app.storage.user.get("user"):
            ui.navigate.to("/login")
            return

        with app_shell("/importar", "Importar Planilha Excel"):
            with ui.card().classes("w-full max-w-2xl p-6 gap-4"):
                ui.label(
                    "Importe a planilha CONTROLE EMPRESAS.xlsx (5 abas). "
                    "Colunas vazias são aceitas como NULL e inconsistências são listadas abaixo."
                ).classes("text-sm text-slate-600")

                with ui.row().classes("gap-3"):
                    mes_in = ui.select(MESES_PT, value=date.today().month, label="Mês de Referência").props(
                        "outlined dense"
                    ).classes("w-44")
                    ano_in = ui.number("Ano", value=date.today().year, min=2000, max=2100, step=1).props(
                        "outlined dense"
                    ).classes("w-28")

                result_box = ui.column().classes("w-full gap-2")

                def handle_upload(e) -> None:
                    result_box.clear()
                    file_bytes = e.content.read()
                    user_info = app.storage.user.get("user")
                    with SessionLocal() as db:
                        user_obj = db.get(Usuario, uuid.UUID(user_info["id"])) if user_info else None
                        rel = importar_planilha_excel(
                            db=db,
                            file_bytes=file_bytes,
                            mes=int(mes_in.value),
                            ano=int(ano_in.value),
                            usuario=user_obj,
                        )

                    ui.notify("Importação concluída!", type="positive")
                    with result_box:
                        with ui.card().classes("w-full bg-slate-50 p-4"):
                            ui.label("Resumo da Importação").classes("font-bold text-slate-800 mb-2")
                            ui.label(f"• Empresas criadas: {rel.empresas_criadas}")
                            ui.label(f"• Empresas atualizadas: {rel.empresas_atualizadas}")
                            ui.label(f"• Competências salvas: {rel.competencias_salvas}")
                            ui.label(f"• Novos campos de regime registrados: {rel.campos_registrados}")
                            ui.label(f"• Linhas ignoradas: {rel.linhas_ignoradas}")
                            if rel.inconsistencias:
                                ui.label("Inconsistências encontradas:").classes(
                                    "font-semibold text-amber-700 mt-3"
                                )
                                for inc in rel.inconsistencias[:50]:
                                    ui.label(
                                        f"[{inc.get('aba')} - Linha {inc.get('linha')}] {inc.get('motivo')}"
                                    ).classes("text-xs text-amber-800")

                ui.upload(
                    label="Selecionar arquivo .xlsx",
                    auto_upload=True,
                    on_upload=handle_upload,
                ).props("accept=.xlsx").classes("w-full")

    @ui.page("/exportar")
    def exportar_page() -> None:
        if not app.storage.user.get("user"):
            ui.navigate.to("/login")
            return

        with app_shell("/exportar", "Exportação de Planilhas (.xlsx)"):
            with ui.grid(columns=2).classes("w-full gap-4"):
                with ui.card().classes("p-5 gap-3"):
                    ui.label("Exportar por Empresa e Competência").classes("text-lg font-bold text-slate-800")
                    with SessionLocal() as db:
                        emps = list(db.scalars(select(Empresa).order_by(Empresa.razao_social)).all())
                    emp_opts = {str(e.id): f"{e.razao_social} ({e.cnpj})" for e in emps}
                    emp_sel = ui.select(emp_opts, label="Empresa", with_input=True).props("outlined dense").classes("w-full")
                    with ui.row().classes("gap-3"):
                        m_sel = ui.select(MESES_PT, value=date.today().month, label="Mês").props("outlined dense").classes("w-40")
                        a_num = ui.number("Ano", value=date.today().year, min=2000, max=2100, step=1).props("outlined dense").classes("w-28")

                    def exp_emp() -> None:
                        if not emp_sel.value:
                            ui.notify("Selecione uma empresa.", type="warning")
                            return
                        with SessionLocal() as db:
                            emp_db = db.get(Empresa, uuid.UUID(emp_sel.value))
                            content, filename = exportar_empresa_competencia_xlsx(
                                db, emp_db, mes=int(m_sel.value), ano=int(a_num.value)
                            )
                        ui.download(content, filename)
                        ui.notify(f"Exportado: {filename}", type="positive")

                    ui.button("Exportar Empresa (.xlsx)", icon="download", on_click=exp_emp).props(
                        "no-caps color=primary"
                    )

                with ui.card().classes("p-5 gap-3"):
                    ui.label("Exportar Lista Consolidada por Regime").classes("text-lg font-bold text-slate-800")
                    reg_opts = {"todos": "Todos os Regimes", **{r.value: r.label for r in RegimeEnum}}
                    reg_sel = ui.select(reg_opts, value="todos", label="Regime").props("outlined dense").classes("w-full")

                    def exp_consolidado() -> None:
                        with SessionLocal() as db:
                            stmt = select(Empresa)
                            if reg_sel.value != "todos":
                                stmt = stmt.where(Empresa.regime == RegimeEnum(reg_sel.value))
                            lista = list(db.scalars(stmt.order_by(Empresa.razao_social)).all())
                            content = exportar_empresas_filtradas_xlsx(db, lista)
                        ui.download(content, "Terceirize_Empresas_Consolidado.xlsx")
                        ui.notify("Lista consolidada exportada!", type="positive")

                    ui.button("Exportar Consolidado (.xlsx)", icon="table_view", on_click=exp_consolidado).props(
                        "outline no-caps color=primary"
                    )

    @ui.page("/configuracoes")
    def configuracoes_page() -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return
        is_admin = user_info.get("perfil") == "admin"

        with app_shell("/configuracoes", "Configurações do Sistema"):
            with ui.tabs().classes("w-full") as tabs:
                t_campos = ui.tab("Impostos & Obrigações", icon="tune")
                t_users = ui.tab("Usuários", icon="group")
                t_logo = ui.tab("Logo & Notificações", icon="palette")
                t_audit = ui.tab("Auditoria", icon="history")

            with ui.tab_panels(tabs, value=t_campos).classes("w-full bg-transparent"):
                # TAB 1: CAMPOS DINÂMICOS POR REGIME
                with ui.tab_panel(t_campos).classes("p-0 pt-4"):
                    selected_regime = {"val": RegimeEnum.SIMPLES_NACIONAL.value}
                    campos_box = ui.column().classes("w-full gap-3")

                    with ui.row().classes("w-full items-center justify-between mb-3"):
                        reg_sel = ui.select(
                            {r.value: r.label for r in RegimeEnum},
                            value=selected_regime["val"],
                            label="Regime",
                        ).props("outlined dense").classes("w-64")
                        if is_admin:
                            ui.button(
                                "Adicionar Novo Campo",
                                icon="add",
                                on_click=lambda: open_add_campo(),
                            ).props("no-caps color=primary")

                    def refresh_campos() -> None:
                        campos_box.clear()
                        with SessionLocal() as db:
                            campos = list(
                                db.scalars(
                                    select(RegimeCampo)
                                    .where(RegimeCampo.regime == RegimeEnum(selected_regime["val"]))
                                    .order_by(RegimeCampo.grupo, RegimeCampo.ordem, RegimeCampo.label)
                                ).all()
                            )
                        rows = [
                            {
                                "id": str(c.id),
                                "grupo": c.grupo,
                                "label": c.label,
                                "chave": c.chave,
                                "tipo": c.tipo.value,
                                "vencimento": f"Dia {c.dia_vencimento_legal}"
                                if c.dia_vencimento_legal
                                else (c.prazo_legal_texto or "-"),
                                "antecedencia": f"{c.antecedencia_dias}d antes",
                                "obrigatorio": "Sim" if c.obrigatorio else "Não",
                                "ativo": "Ativo" if c.ativo else "Inativo",
                            }
                            for c in campos
                        ]
                        cols = [
                            {"name": "grupo", "label": "Aba / Grupo", "field": "grupo", "align": "left"},
                            {"name": "label", "label": "Nome do Campo", "field": "label", "align": "left"},
                            {"name": "vencimento", "label": "Venc. Legal", "field": "vencimento", "align": "center"},
                            {"name": "antecedencia", "label": "Meta Padrão", "field": "antecedencia", "align": "center"},
                            {"name": "obrigatorio", "label": "Obrigatório", "field": "obrigatorio", "align": "center"},
                            {"name": "ativo", "label": "Status", "field": "ativo", "align": "center"},
                            {"name": "acoes", "label": "Ações", "field": "id", "align": "right"},
                        ]
                        with campos_box:
                            tbl_c = ui.table(columns=cols, rows=rows, row_key="id").classes("w-full")
                            if is_admin:
                                tbl_c.add_slot(
                                    "body-cell-acoes",
                                    """
                                    <q-td :props="props">
                                        <q-btn flat dense color="primary" icon="edit" label="Editar"
                                            @click="$parent.$emit('edit_campo', props.row.id)" />
                                    </q-td>
                                    """,
                                )
                                tbl_c.on("edit_campo", lambda e: open_campo_dialog(e.args))

                    def on_reg_change() -> None:
                        selected_regime["val"] = reg_sel.value
                        refresh_campos()

                    reg_sel.on("update:model-value", lambda _: on_reg_change())

                    def open_add_campo() -> None:
                        open_campo_dialog(None)

                    def open_campo_dialog(campo_id: str | None) -> None:
                        campo_obj = None
                        if campo_id:
                            with SessionLocal() as db:
                                campo_obj = db.get(RegimeCampo, uuid.UUID(campo_id))

                        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-6"):
                            ui.label(
                                f"Editar Campo: {campo_obj.label}" if campo_obj else "Novo Imposto / Obrigação"
                            ).classes("text-lg font-bold mb-3")
                            grp_in = ui.select(
                                [
                                    "NOTAS",
                                    "IMPOSTOS",
                                    "ALÍQUOTAS ESTADUAIS/MUNICIPAIS",
                                    "OBRIGAÇÕES ACESSÓRIAS MENSAIS",
                                    "PARCELAMENTOS",
                                    "CERTIDÕES / CONTÁBIL",
                                    "OBRIGAÇÕES ACESSÓRIAS ANUAIS",
                                    "Operacional",
                                ],
                                value=campo_obj.grupo if campo_obj else "IMPOSTOS",
                                label="Aba / Grupo",
                                new_value_mode="add-unique",
                            ).classes("w-full")
                            lbl_in = ui.input(
                                "Nome do Imposto ou Obrigação *",
                                value=campo_obj.label if campo_obj else "",
                            ).classes("w-full")
                            tipo_in = ui.select(
                                {t.value: t.value.capitalize() for t in TipoCampoEnum},
                                value=campo_obj.tipo.value if campo_obj else TipoCampoEnum.TEXTO.value,
                                label="Tipo",
                            ).classes("w-full")
                            with ui.row().classes("w-full gap-2"):
                                dia_in = ui.number(
                                    "Dia Venc. Legal (1-31)",
                                    value=campo_obj.dia_vencimento_legal if campo_obj else None,
                                    min=1,
                                    max=31,
                                    step=1,
                                ).classes("flex-1")
                                ant_in = ui.select(
                                    {d: f"{d} dias antes" for d in ANTECEDENCIA_OPCOES},
                                    value=(
                                        campo_obj.antecedencia_dias
                                        if campo_obj and campo_obj.antecedencia_dias in ANTECEDENCIA_OPCOES
                                        else 5
                                    ),
                                    label="Meta Interna",
                                ).classes("w-40")
                            regra_fer_in = ui.select(
                                {
                                    "posterga": "Posterga (próximo dia útil)",
                                    "antecipa": "Antecipa (dia útil anterior)",
                                    "nenhuma": "Não altera",
                                },
                                value=campo_obj.regra_feriado if campo_obj else "posterga",
                                label="Regra Fim de Semana / Feriado",
                            ).classes("w-full")
                            prazo_txt_in = ui.input(
                                "Prazo Legal (texto opcional, ex: Último dia útil)",
                                value=(campo_obj.prazo_legal_texto or "") if campo_obj else "",
                            ).classes("w-full")
                            obrig_in = ui.switch(
                                "Campo obrigatório?",
                                value=bool(campo_obj.obrigatorio) if campo_obj else False,
                            )
                            anexo_in = ui.switch(
                                "Exige anexo (PDF) para dar baixa?",
                                value=bool(campo_obj.exige_anexo_baixa) if campo_obj else False,
                            )
                            email_in = ui.switch(
                                "Disparar guia por e-mail ao cliente?",
                                value=bool(campo_obj.dispara_email_cliente) if campo_obj else False,
                            )
                            ativo_in = ui.switch(
                                "Campo ativo?",
                                value=bool(campo_obj.ativo) if campo_obj else True,
                            )

                            def save_campo() -> None:
                                if not lbl_in.value or not lbl_in.value.strip():
                                    ui.notify("Informe o nome do campo.", type="warning")
                                    return
                                reg_enum = RegimeEnum(selected_regime["val"])
                                with SessionLocal() as db:
                                    if campo_obj:
                                        c_db = db.get(RegimeCampo, campo_obj.id)
                                        if not c_db:
                                            return
                                        antes = serialize_for_audit(c_db)
                                        c_db.grupo = str(grp_in.value or "Geral")
                                        c_db.label = lbl_in.value.strip()
                                        c_db.tipo = TipoCampoEnum(tipo_in.value)
                                        c_db.obrigatorio = bool(obrig_in.value)
                                        c_db.dia_vencimento_legal = int(dia_in.value) if dia_in.value else None
                                        c_db.regra_feriado = regra_fer_in.value
                                        c_db.prazo_legal_texto = (
                                            prazo_txt_in.value.strip() if prazo_txt_in.value else None
                                        )
                                        c_db.antecedencia_dias = int(ant_in.value or 5)
                                        c_db.exige_anexo_baixa = bool(anexo_in.value)
                                        c_db.dispara_email_cliente = bool(email_in.value)
                                        c_db.ativo = bool(ativo_in.value)
                                        db.flush()
                                        registrar_auditoria(
                                            db,
                                            uuid.UUID(user_info["id"]),
                                            "regimes_campos",
                                            c_db.id,
                                            "ATUALIZAR",
                                            antes,
                                            serialize_for_audit(c_db),
                                        )
                                    else:
                                        chave = slugify_key(lbl_in.value)
                                        if db.scalar(
                                            select(RegimeCampo).where(
                                                RegimeCampo.regime == reg_enum,
                                                RegimeCampo.chave == chave,
                                            )
                                        ):
                                            ui.notify(f"Campo '{chave}' já existe neste regime.", type="negative")
                                            return
                                        campo = RegimeCampo(
                                            regime=reg_enum,
                                            grupo=str(grp_in.value or "Geral"),
                                            chave=chave,
                                            label=lbl_in.value.strip(),
                                            tipo=TipoCampoEnum(tipo_in.value),
                                            obrigatorio=bool(obrig_in.value),
                                            dia_vencimento_legal=int(dia_in.value) if dia_in.value else None,
                                            regra_feriado=regra_fer_in.value,
                                            prazo_legal_texto=(
                                                prazo_txt_in.value.strip() if prazo_txt_in.value else None
                                            ),
                                            antecedencia_dias=int(ant_in.value or 5),
                                            exige_anexo_baixa=bool(anexo_in.value),
                                            dispara_email_cliente=bool(email_in.value),
                                            ordem=99,
                                            ativo=bool(ativo_in.value),
                                        )
                                        db.add(campo)
                                        db.flush()
                                        registrar_auditoria(
                                            db,
                                            uuid.UUID(user_info["id"]),
                                            "regimes_campos",
                                            campo.id,
                                            "CRIAR",
                                            None,
                                            serialize_for_audit(campo),
                                        )
                                    db.commit()
                                dlg.close()
                                ui.notify("Configuração do campo salva!", type="positive")
                                refresh_campos()

                            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                                ui.button("Cancelar", on_click=dlg.close).props("flat no-caps")
                                ui.button("Salvar", on_click=save_campo).props("no-caps color=primary")
                        dlg.open()

                    refresh_campos()

                # TAB 2: USUÁRIOS
                with ui.tab_panel(t_users).classes("p-0 pt-4"):
                    if not is_admin:
                        ui.label("Somente administradores podem gerenciar usuários.").classes("text-slate-500")
                    else:
                        render_usuarios_panel(user_info["id"])

                # TAB 3: LOGO & NOTIFICAÇÕES
                with ui.tab_panel(t_logo).classes("p-0 pt-4"):
                    if not is_admin:
                        ui.label("Somente administradores podem alterar identidade visual e notificações.").classes(
                            "text-slate-500"
                        )
                    else:
                        settings = get_settings()
                        with ui.grid(columns=2).classes("w-full gap-4"):
                            with ui.card().classes("p-5 gap-3"):
                                ui.label("Logotipo Oficial do Cliente").classes("text-lg font-bold text-slate-800")
                                ui.label(
                                    "Envie a imagem do logotipo (PNG, JPG ou SVG). Ela aparecerá no cabeçalho e na tela de login."
                                ).classes("text-sm text-slate-600")

                                def upload_logo(e) -> None:
                                    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
                                    ext = Path(e.name).suffix.lower() or ".png"
                                    if ext not in (".png", ".jpg", ".jpeg", ".svg", ".webp"):
                                        ui.notify("Formato inválido. Use PNG, JPG, SVG ou WEBP.", type="warning")
                                        return
                                    for old in ASSETS_DIR.glob("logo.*"):
                                        old.unlink(missing_ok=True)
                                    (ASSETS_DIR / f"logo{ext}").write_bytes(e.content.read())
                                    ui.notify("Logotipo atualizado! Recarregue a página (F5).", type="positive")

                                ui.upload(
                                    label="Enviar Logotipo",
                                    auto_upload=True,
                                    on_upload=upload_logo,
                                ).props("accept=image/*").classes("w-full")

                            with ui.card().classes("p-5 gap-3"):
                                ui.label("Notificações por E-mail (Google Workspace)").classes(
                                    "text-lg font-bold text-slate-800"
                                )
                                sw_notif = ui.switch(
                                    "Ativar disparo automático de e-mails",
                                    value=bool(settings.NOTIFICATIONS_ENABLED),
                                )
                                smtp_host_in = ui.input("Servidor SMTP", value=settings.SMTP_HOST).props("outlined dense").classes("w-full")
                                smtp_port_in = ui.number("Porta SMTP", value=settings.SMTP_PORT, min=1, max=65535, step=1).props("outlined dense").classes("w-full")
                                smtp_from_in = ui.input("E-mail Remetente Genérico", value=settings.SMTP_FROM).props("outlined dense").classes("w-full")
                                smtp_user_in = ui.input("Usuário SMTP (Google Workspace)", value=settings.SMTP_USER).props("outlined dense").classes("w-full")
                                smtp_pwd_in = ui.input(
                                    "Senha de App / SMTP",
                                    value=settings.SMTP_PASSWORD,
                                    password=True,
                                    password_toggle_button=True,
                                ).props("outlined dense").classes("w-full")

                                def salvar_smtp_env() -> None:
                                    env_path = Path(".env")
                                    if not env_path.exists() and Path(".env.example").exists():
                                        env_path.write_text(Path(".env.example").read_text(encoding="utf-8"), encoding="utf-8")
                                    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
                                    updates = {
                                        "NOTIFICATIONS_ENABLED": "true" if sw_notif.value else "false",
                                        "SMTP_HOST": (smtp_host_in.value or "smtp.gmail.com").strip(),
                                        "SMTP_PORT": str(int(smtp_port_in.value or 587)),
                                        "SMTP_FROM": (smtp_from_in.value or "").strip(),
                                        "SMTP_USER": (smtp_user_in.value or "").strip(),
                                        "SMTP_PASSWORD": smtp_pwd_in.value or "",
                                    }
                                    new_lines = []
                                    seen_keys: set[str] = set()
                                    for line in lines:
                                        key = line.split("=", 1)[0].strip() if "=" in line and not line.strip().startswith("#") else None
                                        if key and key in updates:
                                            new_lines.append(f"{key}={updates[key]}")
                                            seen_keys.add(key)
                                        else:
                                            new_lines.append(line)
                                    for k, v in updates.items():
                                        if k not in seen_keys:
                                            new_lines.append(f"{k}={v}")
                                    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
                                    get_settings.cache_clear()
                                    ui.notify("Configurações de e-mail salvas!", type="positive")

                                ui.button("Salvar Configurações de E-mail", icon="save", on_click=salvar_smtp_env).props(
                                    "no-caps color=primary"
                                )

                # TAB 3: AUDITORIA
                with ui.tab_panel(t_audit).classes("p-0 pt-4"):
                    if not is_admin:
                        ui.label("Somente administradores podem consultar o log de auditoria.").classes(
                            "text-slate-500"
                        )
                    else:
                        with SessionLocal() as db:
                            logs = list(
                                db.scalars(
                                    select(Auditoria).order_by(desc(Auditoria.timestamp)).limit(100)
                                ).all()
                            )
                        rows = [
                            {
                                "timestamp": a.timestamp.strftime("%d/%m/%Y %H:%M:%S"),
                                "entidade": a.entidade,
                                "acao": a.acao,
                                "entidade_id": str(a.entidade_id),
                            }
                            for a in logs
                        ]
                        cols = [
                            {"name": "timestamp", "label": "Data/Hora", "field": "timestamp", "align": "left"},
                            {"name": "entidade", "label": "Entidade", "field": "entidade", "align": "left"},
                            {"name": "acao", "label": "Ação", "field": "acao", "align": "left"},
                            {"name": "entidade_id", "label": "ID Registro", "field": "entidade_id", "align": "left"},
                        ]
                        ui.table(columns=cols, rows=rows, row_key="timestamp").classes("w-full")

    @ui.page("/usuarios")
    def usuarios_page() -> None:
        user_info = app.storage.user.get("user")
        if not user_info:
            ui.navigate.to("/login")
            return

        with app_shell("/usuarios", "Gerenciamento de Usuários"):
            if user_info.get("perfil") != "admin":
                ui.label("Acesso restrito a administradores.").classes("text-slate-500")
                return
            render_usuarios_panel(user_info["id"])


def render_usuarios_panel(current_user_id: str) -> None:
    users_box = ui.column().classes("w-full gap-3")

    def refresh_users() -> None:
        users_box.clear()
        with SessionLocal() as db:
            users = list(db.scalars(select(Usuario).order_by(Usuario.nome)).all())
        rows = [
            {
                "id": str(u.id),
                "nome": u.nome,
                "email": u.email,
                "perfil": "Administrador" if u.perfil == PerfilUsuarioEnum.ADMIN else "Operacional",
                "perfil_val": u.perfil.value,
                "ativo": "Ativo" if u.ativo else "Inativo",
                "ativo_bool": u.ativo,
            }
            for u in users
        ]
        cols = [
            {"name": "nome", "label": "Nome", "field": "nome", "align": "left"},
            {"name": "email", "label": "E-mail", "field": "email", "align": "left"},
            {"name": "perfil", "label": "Perfil", "field": "perfil", "align": "left"},
            {"name": "ativo", "label": "Status", "field": "ativo", "align": "center"},
            {"name": "acoes", "label": "Ações", "field": "id", "align": "right"},
        ]
        with users_box:
            with ui.row().classes("w-full justify-between items-center"):
                ui.label(f"{len(rows)} usuário(s) cadastrado(s)").classes("text-sm text-slate-600")
                ui.button("Novo Usuário", icon="person_add", on_click=open_new_user).props(
                    "no-caps color=primary"
                )
            tbl = ui.table(columns=cols, rows=rows, row_key="id").classes("w-full")
            tbl.add_slot(
                "body-cell-ativo",
                """
                <q-td :props="props">
                    <q-badge :color="props.row.ativo_bool ? 'positive' : 'grey'">
                        {{ props.value }}
                    </q-badge>
                </q-td>
                """,
            )
            tbl.add_slot(
                "body-cell-acoes",
                """
                <q-td :props="props">
                    <q-btn flat dense color="primary" icon="edit" label="Editar / Senha"
                        @click="$parent.$emit('edit_user', props.row)" />
                </q-td>
                """,
            )
            tbl.on("edit_user", lambda e: open_edit_user(e.args))

    def open_new_user() -> None:
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-6"):
            ui.label("Cadastrar Novo Usuário").classes("text-lg font-bold mb-3")
            n_in = ui.input("Nome completo *").classes("w-full")
            e_in = ui.input("E-mail de acesso *").classes("w-full")
            s_in = ui.input("Senha * (mín. 6 caracteres)", password=True, password_toggle_button=True).classes(
                "w-full"
            )
            p_in = ui.select(
                {"operador": "Operacional (Funcionário)", "admin": "Administrador"},
                value="operador",
                label="Perfil de Acesso",
            ).classes("w-full")

            def save_user() -> None:
                if not n_in.value or not e_in.value or len(s_in.value or "") < 6:
                    ui.notify("Preencha nome, e-mail e senha (mínimo 6 caracteres).", type="warning")
                    return
                with SessionLocal() as db:
                    email_norm = e_in.value.strip().lower()
                    if db.scalar(select(Usuario).where(Usuario.email == email_norm)):
                        ui.notify("Este e-mail já está cadastrado.", type="negative")
                        return
                    perfil_sel = PerfilUsuarioEnum(p_in.value)
                    resp_id = sync_usuario_responsavel(
                        db=db,
                        nome=n_in.value,
                        perfil=perfil_sel,
                        responsavel_id=None,
                        ativo=True,
                    )
                    db.add(
                        Usuario(
                            nome=n_in.value.strip(),
                            email=email_norm,
                            senha_hash=hash_password(s_in.value),
                            perfil=perfil_sel,
                            responsavel_id=resp_id,
                            ativo=True,
                        )
                    )
                    db.commit()
                dlg.close()
                ui.notify("Usuário criado com sucesso!", type="positive")
                refresh_users()

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancelar", on_click=dlg.close).props("flat no-caps")
                ui.button("Criar Usuário", on_click=save_user).props("no-caps color=primary")
        dlg.open()

    def open_edit_user(row: dict) -> None:
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-6"):
            ui.label(f"Editar Usuário: {row['email']}").classes("text-lg font-bold mb-3")
            n_in = ui.input("Nome", value=row["nome"]).classes("w-full")
            p_in = ui.select(
                {"operador": "Operacional (Funcionário)", "admin": "Administrador"},
                value=row["perfil_val"],
                label="Perfil de Acesso",
            ).classes("w-full")
            s_in = ui.input(
                "Nova Senha (deixe em branco para manter)",
                password=True,
                password_toggle_button=True,
            ).classes("w-full")
            ativo_sw = ui.switch("Usuário ativo", value=bool(row["ativo_bool"]))
            if row["id"] == current_user_id:
                ativo_sw.disable()

            def update_user() -> None:
                if s_in.value and len(s_in.value) < 6:
                    ui.notify("A nova senha deve ter no mínimo 6 caracteres.", type="warning")
                    return
                with SessionLocal() as db:
                    u = db.get(Usuario, uuid.UUID(row["id"]))
                    if not u:
                        ui.notify("Usuário não encontrado.", type="negative")
                        return
                    u.nome = (n_in.value or u.nome).strip()
                    u.perfil = PerfilUsuarioEnum(p_in.value)
                    if row["id"] != current_user_id:
                        u.ativo = bool(ativo_sw.value)
                    if s_in.value:
                        u.senha_hash = hash_password(s_in.value)
                    u.responsavel_id = sync_usuario_responsavel(
                        db=db,
                        nome=u.nome,
                        perfil=u.perfil,
                        responsavel_id=u.responsavel_id,
                        ativo=u.ativo,
                    )
                    db.commit()
                dlg.close()
                ui.notify("Usuário atualizado!", type="positive")
                refresh_users()

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancelar", on_click=dlg.close).props("flat no-caps")
                ui.button("Salvar Alterações", on_click=update_user).props("no-caps color=primary")
        dlg.open()

    refresh_users()
