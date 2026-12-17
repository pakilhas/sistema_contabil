from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = "postgresql+psycopg://terceirize:terceirize_secret_change_me@localhost:5432/terceirize_contabil"
    SECRET_KEY: str = "troque-esta-chave-secreta-em-producao-min-32-chars"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    ADMIN_NOME: str = "Administrador Terceirize"
    ADMIN_EMAIL: str = "admin@terceirize.com.br"
    ADMIN_SENHA: str = "admin123"

    APP_ENV: str = "development"
    APP_PORT: int = 9030
    STORAGE_DIR: str = "storage/anexos"

    # Notificações por E-mail (Google Workspace / SMTP)
    NOTIFICATIONS_ENABLED: bool = False
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "contabil@terceirize.com.br"


@lru_cache
def get_settings() -> Settings:
    return Settings()
