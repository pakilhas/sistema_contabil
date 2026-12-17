from pathlib import Path
from fastapi import FastAPI
from nicegui import app as ng_app, ui

from backend.api.routes import (
    auditoria,
    auth,
    cadastros,
    competencias,
    empresas,
    import_export,
    regimes_campos,
)
from backend.core.config import get_settings
from frontend.auth_ui import register_auth_pages
from frontend.pages_cadastros_relatorios import register_cadastros_relatorios_pages
from frontend.pages_dashboard_envios import register_dashboard_envios_pages
from frontend.pages_empresas import register_empresas_pages
from frontend.pages_operacoes import register_operacoes_pages

settings = get_settings()

app = FastAPI(
    title="Terceirize — Sistema de Gestão Contábil",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)


@app.get("/health", tags=["Sistema"])
def healthcheck() -> dict[str, str]:
    return {"status": "ok", "app": "terceirize-contabil"}


app.include_router(auth.router, prefix="/api/v1")
app.include_router(cadastros.router, prefix="/api/v1")
app.include_router(empresas.router, prefix="/api/v1")
app.include_router(competencias.router, prefix="/api/v1")
app.include_router(regimes_campos.router, prefix="/api/v1")
app.include_router(import_export.router, prefix="/api/v1")
app.include_router(auditoria.router, prefix="/api/v1")

assets_dir = Path(__file__).resolve().parent.parent / "frontend" / "assets"
assets_dir.mkdir(parents=True, exist_ok=True)
ng_app.add_static_files("/assets", str(assets_dir))

register_auth_pages()
register_dashboard_envios_pages()
register_cadastros_relatorios_pages()
register_empresas_pages()
register_operacoes_pages()

ui.run_with(
    app,
    title="Terceirize — Gestão Contábil",
    storage_secret=settings.SECRET_KEY,
    language="pt-BR",
)
