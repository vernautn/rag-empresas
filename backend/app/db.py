from functools import lru_cache

import httpx
from supabase import Client, ClientOptions, create_client

from app.config import get_settings

# Códigos de error de Postgres.
UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"


@lru_cache
def get_supabase() -> Client:
    """Cliente con la clave secreta: ignora RLS, así que cada ruta debe validar la empresa."""
    return connect(60)


def connect(seconds: int) -> Client:
    """El mismo cliente, con esa espera como máximo."""
    settings = get_settings()
    # Con HTTP/2, el que trae por defecto, los pedidos simultáneos comparten una sola conexión
    # y en Windows se cortan. Con HTTP/1.1 cada uno usa la suya.
    http = httpx.Client(timeout=seconds, follow_redirects=True)
    return create_client(
        settings.supabase_url,
        settings.supabase_secret_key.get_secret_value(),
        ClientOptions(httpx_client=http),
    )
