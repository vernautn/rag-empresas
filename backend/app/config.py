import os
from functools import lru_cache
from pathlib import Path

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parent.parent
KEY_FILES = {"pruebas": ".env.pruebas", "produccion": ".env"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
PRODUCTION_PROJECT = "cdxdhwmzuhavvqspccug"
NO_GEMINI_KEY = "falta-la-clave-de-pruebas"  # Lo que pone scripts/local_env.py al crear el entorno.


class Settings(BaseSettings):
    # Sin mostrar lo recibido: el error de una clave que falta incluiría las demás.
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    supabase_url: str
    supabase_secret_key: SecretStr
    gemini_api_key: SecretStr
    gemini_model: str = "gemini-3.5-flash-lite"
    frontend_origin: str = "http://localhost:3000"
    simulated_ai: bool = False


def app_env() -> str:
    """Sale del proceso y no de un archivo, porque decide qué archivo de claves se lee."""
    value = os.environ.get("APP_ENV")
    if value not in KEY_FILES:
        raise RuntimeError(
            f'Falta APP_ENV: tiene que ser "pruebas" o "produccion", y es {value!r}. Ver README.md.'
        )
    return value


def is_local(url: str) -> bool:
    """Mira a qué computadora se conectaría httpx, que es quien va a usar la dirección."""
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return False
    return (
        parsed.scheme in ("http", "https")
        and parsed.host in LOCAL_HOSTS
        and PRODUCTION_PROJECT not in url.lower()
    )


@lru_cache
def get_settings() -> Settings:
    environment = app_env()
    settings = Settings(_env_file=BACKEND / KEY_FILES[environment])
    if environment == "pruebas" and not is_local(settings.supabase_url):
        raise RuntimeError(
            "Con APP_ENV=pruebas, SUPABASE_URL tiene que ser de esta computadora."
            " Revisá backend/.env.pruebas."
        )
    if environment != "pruebas" and settings.simulated_ai:
        raise RuntimeError(
            "SIMULATED_AI es solo para APP_ENV=pruebas: en producción, las respuestas no servirían."
        )
    return settings
