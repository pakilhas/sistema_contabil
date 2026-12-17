from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import openpyxl
from sqlalchemy import select

from backend.core.config import get_settings
from backend.core.database import Base, SessionLocal, engine
from backend.core.security import hash_password
from backend.models import PerfilUsuarioEnum, Usuario, normalize_regime
from backend.services.excel_service import ensure_regime_campos_from_sheet, parse_sheet_columns
from backend.services.usuario_service import sync_usuario_responsavel


def seed() -> None:
    settings = get_settings()
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        admin = db.scalar(select(Usuario).where(Usuario.email == settings.ADMIN_EMAIL.lower()))
        if not admin:
            resp_adm_id = sync_usuario_responsavel(
                db, settings.ADMIN_NOME, PerfilUsuarioEnum.ADMIN, None, True
            )
            admin = Usuario(
                nome=settings.ADMIN_NOME,
                email=settings.ADMIN_EMAIL.lower(),
                senha_hash=hash_password(settings.ADMIN_SENHA),
                perfil=PerfilUsuarioEnum.ADMIN,
                responsavel_id=resp_adm_id,
                ativo=True,
            )
            db.add(admin)
            print(f"[seed] Usuário admin criado: {admin.email}")

        operador_email = "operador@terceirize.com.br"
        if not db.scalar(select(Usuario).where(Usuario.email == operador_email)):
            resp_op_id = sync_usuario_responsavel(
                db, "Operador Contábil", PerfilUsuarioEnum.OPERADOR, None, True
            )
            db.add(
                Usuario(
                    nome="Operador Contábil",
                    email=operador_email,
                    senha_hash=hash_password("operador123"),
                    perfil=PerfilUsuarioEnum.OPERADOR,
                    responsavel_id=resp_op_id,
                    ativo=True,
                )
            )
            print(f"[seed] Usuário operador criado: {operador_email}")

        planilha = ROOT_DIR / "CONTROLE EMPRESAS.xlsx"
        if planilha.exists():
            wb = openpyxl.load_workbook(planilha, data_only=True)
            total_campos = 0
            for sheet_name in wb.sheetnames:
                regime = normalize_regime(sheet_name)
                if regime:
                    cols = parse_sheet_columns(wb[sheet_name])
                    total_campos += ensure_regime_campos_from_sheet(db, regime, cols)
            print(f"[seed] Campos de regime registrados a partir da planilha: {total_campos}")

        db.commit()


if __name__ == "__main__":
    seed()
