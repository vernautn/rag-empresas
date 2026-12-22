from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


ENV = SettingsConfigDict(
    env_file=Path(__file__).resolve().parent.parent / ".env", extra="ignore"
)


class ServerSettings(BaseSettings):
    """Lo que hace falta para arrancar, separado de las claves."""

    model_config = ENV

    frontend_origin: str = "http://localhost:3000"


class Settings(BaseSettings):
    model_config = ENV

    supabase_url: str
    supabase_secret_key: SecretStr
    gemini_api_key: SecretStr
    gemini_model: str = "gemini-3.5-flash-lite"


@lru_cache
def get_settings() -> Settings:
    return Settings()
