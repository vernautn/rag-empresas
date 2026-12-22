from functools import lru_cache

from supabase import Client, create_client

from app.config import get_settings


@lru_cache
def get_supabase() -> Client:
    """Cliente con la clave secreta: ignora RLS, así que cada ruta debe validar la empresa."""
    settings = get_settings()
    return create_client(
        settings.supabase_url, settings.supabase_secret_key.get_secret_value()
    )
