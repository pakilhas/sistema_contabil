from nicegui import app, ui
from sqlalchemy import select

from backend.core.database import SessionLocal
from backend.core.security import verify_password
from backend.models import PerfilUsuarioEnum, Usuario
from frontend.theme import get_logo_url


def register_auth_pages() -> None:
    @ui.page("/login")
    def login_page() -> None:
        if app.storage.user.get("user"):
            ui.navigate.to("/")
            return

        with ui.column().classes("w-full min-h-screen bg-slate-900 items-center justify-center p-4"):
            with ui.card().classes("w-full max-w-md p-8 shadow-2xl rounded-xl"):
                logo_url = get_logo_url()
                with ui.row().classes("items-center gap-3 mb-2"):
                    if logo_url:
                        ui.image(logo_url).classes("h-12 w-auto max-w-[220px] object-contain")
                    else:
                        ui.icon("account_balance", size="lg").classes("text-blue-600")
                        ui.label("TERCEIRIZE").classes("text-2xl font-bold text-slate-800")
                ui.label("Sistema Interno de Gestão Contábil").classes("text-sm text-slate-500 mb-6")

                email_input = ui.input("E-mail", placeholder="admin@terceirize.com.br").classes("w-full")
                pwd_input = ui.input("Senha", password=True, password_toggle_button=True).classes("w-full")

                def do_login() -> None:
                    email = (email_input.value or "").strip().lower()
                    pwd = pwd_input.value or ""
                    if not email or not pwd:
                        ui.notify("Informe e-mail e senha.", type="warning")
                        return

                    with SessionLocal() as db:
                        user = db.scalar(select(Usuario).where(Usuario.email == email))
                        if not user or not user.ativo or not verify_password(pwd, user.senha_hash):
                            ui.notify("Credenciais inválidas ou usuário inativo.", type="negative")
                            return
                        app.storage.user["user"] = {
                            "id": str(user.id),
                            "nome": user.nome,
                            "email": user.email,
                            "perfil": user.perfil.value,
                            "responsavel_id": str(user.responsavel_id) if user.responsavel_id else None,
                        }
                    ui.notify(f"Bem-vindo(a), {user.nome}!", type="positive")
                    ui.navigate.to("/" if user.perfil == PerfilUsuarioEnum.ADMIN else "/meu-painel")

                pwd_input.on("keydown.enter", do_login)
                ui.button("Entrar", icon="login", on_click=do_login).classes(
                    "w-full mt-4 bg-blue-600 text-white"
                ).props("no-caps")
