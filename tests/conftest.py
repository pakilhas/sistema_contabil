from collections.abc import Generator
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.core.database import Base, get_db
from backend.core.security import create_access_token, hash_password
from backend.main import app
from backend.models import PerfilUsuarioEnum, Usuario


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def admin_user(db_session: Session) -> Usuario:
    user = Usuario(
        nome="Admin Teste",
        email="admin@teste.com",
        senha_hash=hash_password("admin123"),
        perfil=PerfilUsuarioEnum.ADMIN,
        ativo=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture()
def operador_user(db_session: Session) -> Usuario:
    user = Usuario(
        nome="Operador Teste",
        email="operador@teste.com",
        senha_hash=hash_password("operador123"),
        perfil=PerfilUsuarioEnum.OPERADOR,
        ativo=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def auth_headers(user: Usuario) -> dict[str, str]:
    token = create_access_token(str(user.id), extra={"perfil": user.perfil.value})
    return {"Authorization": f"Bearer {token}"}
