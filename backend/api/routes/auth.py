import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, require_admin
from backend.core.database import get_db
from backend.core.security import create_access_token, hash_password, verify_password
from backend.models import PerfilUsuarioEnum, Usuario
from backend.schemas.auth import LoginRequest, TokenResponse, UsuarioCreate, UsuarioOut, UsuarioUpdate
from backend.services.usuario_service import sync_usuario_responsavel

router = APIRouter(prefix="/auth", tags=["Autenticação e Usuários"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(Usuario).where(Usuario.email == payload.email.lower().strip()))
    if not user or not verify_password(payload.password, user.senha_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha inválidos.",
        )
    if not user.ativo:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Usuário desativado.")
    token = create_access_token(str(user.id), extra={"perfil": user.perfil.value})
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UsuarioOut)
def get_me(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    return current_user


@router.get("/usuarios", response_model=list[UsuarioOut])
def listar_usuarios(
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> list[Usuario]:
    return list(db.scalars(select(Usuario).order_by(Usuario.nome)).all())


@router.post("/usuarios", response_model=UsuarioOut, status_code=status.HTTP_201_CREATED)
def criar_usuario(
    payload: UsuarioCreate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> Usuario:
    email_norm = payload.email.lower().strip()
    if db.scalar(select(Usuario).where(Usuario.email == email_norm)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="E-mail já cadastrado.")
    resp_id = sync_usuario_responsavel(
        db=db,
        nome=payload.nome,
        perfil=payload.perfil,
        responsavel_id=payload.responsavel_id,
        ativo=True,
    )
    user = Usuario(
        nome=payload.nome.strip(),
        email=email_norm,
        senha_hash=hash_password(payload.password),
        perfil=payload.perfil,
        responsavel_id=resp_id,
        ativo=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/usuarios/{usuario_id}", response_model=UsuarioOut)
def atualizar_usuario(
    usuario_id: uuid.UUID,
    payload: UsuarioUpdate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
) -> Usuario:
    user = db.get(Usuario, usuario_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuário não encontrado.")
    if payload.nome is not None:
        user.nome = payload.nome.strip()
    if payload.perfil is not None:
        user.perfil = payload.perfil
    if "responsavel_id" in payload.model_fields_set:
        user.responsavel_id = payload.responsavel_id
    if payload.ativo is not None:
        user.ativo = payload.ativo
    if payload.password is not None:
        user.senha_hash = hash_password(payload.password)
    user.responsavel_id = sync_usuario_responsavel(
        db=db,
        nome=user.nome,
        perfil=user.perfil,
        responsavel_id=user.responsavel_id,
        ativo=user.ativo,
    )
    db.commit()
    db.refresh(user)
    return user
