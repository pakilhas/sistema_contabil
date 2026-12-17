from contextlib import contextmanager
from pathlib import Path
from nicegui import app, ui

from backend.models import REGIME_COLORS, REGIME_LABELS, RegimeEnum

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

MESES_PT = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}


def get_logo_url() -> str | None:
    for ext in ("png", "jpg", "jpeg", "svg", "webp"):
        candidate = ASSETS_DIR / f"logo.{ext}"
        if candidate.exists():
            return f"/assets/logo.{ext}"
    return None


def regime_badge(regime: RegimeEnum) -> None:
    color = REGIME_COLORS.get(regime, "#475569")
    ui.badge(REGIME_LABELS.get(regime, regime.value)).style(
        f"background-color: {color}; color: white; font-weight: 600; padding: 4px 10px;"
    )


def require_login() -> dict | None:
    user = app.storage.user.get("user")
    if not user:
        ui.navigate.to("/login")
        return None
    return user


@contextmanager
def app_shell(active_route: str, title: str = "Terceirize Contábil"):
    user = require_login()
    ui.colors(primary="#1E293B", secondary="#0F172A", accent="#2563EB")
    logo_url = get_logo_url()

    with ui.header().classes("bg-slate-900 text-white items-center justify-between px-6 py-3 shadow-md"):
        with ui.row().classes("items-center gap-3"):
            if logo_url:
                ui.image(logo_url).classes("h-9 w-auto max-w-[160px] object-contain")
            else:
                ui.icon("account_balance", size="md").classes("text-blue-400")
                ui.label("TERCEIRIZE").classes("text-lg font-bold tracking-wide")
            ui.label("Gestão Contábil").classes("text-sm text-slate-300")
        with ui.row().classes("items-center gap-4"):
            if user:
                perfil_label = "Admin" if user.get("perfil") == "admin" else "Operacional"
                ui.label(f"{user.get('nome')} ({perfil_label})").classes("text-sm text-slate-200")
                ui.button(
                    "Sair",
                    icon="logout",
                    on_click=lambda: (app.storage.user.clear(), ui.navigate.to("/login")),
                ).props("flat color=white dense")

    with ui.left_drawer(value=True).classes("bg-slate-800 text-slate-100 p-4 border-r border-slate-700").props(
        "width=240"
    ):
        is_admin = bool(user and user.get("perfil") == "admin")
        if is_admin:
            nav_sections = [
                (
                    "PRINCIPAL",
                    [
                        ("Dashboard", "dashboard", "/"),
                        ("Empresas", "business", "/empresas"),
                        ("Baixa por Guia PDF", "picture_as_pdf", "/baixa-guias"),
                    ],
                ),
                (
                    "PLANILHAS",
                    [
                        ("Importar Excel", "upload_file", "/importar"),
                        ("Exportar", "download", "/exportar"),
                    ],
                ),
                (
                    "ADMINISTRAÇÃO",
                    [
                        ("Cadastros Base", "folder_shared", "/cadastros"),
                        ("Envios & Mensagens", "mark_email_read", "/envios"),
                        ("Configurações", "settings", "/configuracoes"),
                    ],
                ),
            ]
        else:
            nav_sections = [
                (
                    "OPERACIONAL",
                    [
                        ("Meu Painel", "assignment_turned_in", "/meu-painel"),
                        ("Minhas Empresas", "business", "/empresas"),
                        ("Baixa por Guia PDF", "picture_as_pdf", "/baixa-guias"),
                    ],
                ),
            ]

        for idx, (sec_title, items) in enumerate(nav_sections):
            if idx > 0:
                ui.separator().classes("my-3 bg-slate-700")
            ui.label(sec_title).classes(
                "text-[11px] font-semibold text-slate-400 tracking-wider mb-2 px-1"
            )
            for label, icon, path in items:
                is_active = active_route == path
                btn_classes = (
                    "w-full justify-start mb-1 rounded-lg px-3 py-2 "
                    + ("bg-blue-600 font-semibold" if is_active else "hover:bg-slate-700")
                )
                btn_style = "color: #FFFFFF !important;" if is_active else "color: #E2E8F0 !important;"
                ui.button(label, icon=icon, on_click=lambda p=path: ui.navigate.to(p)).props(
                    "flat no-caps align=left text-color=white"
                ).classes(btn_classes).style(btn_style)

    ui.query("body").classes("bg-slate-50")
    with ui.column().classes("w-full max-w-7xl mx-auto p-6 pb-16 gap-5"):
        if title:
            ui.label(title).classes("text-2xl font-bold text-slate-800 tracking-tight")
        yield

    with ui.footer().classes(
        "bg-white text-slate-500 border-t border-slate-200 px-6 py-2 justify-between items-center text-xs"
    ):
        ui.label("Terceirize Gestão Contábil • Controle Fiscal & Operacional")
        ui.label("Versão 1.0 • © 2026 Terceirize")
