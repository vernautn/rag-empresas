"""La demo pública: cualquiera entra sin crear una cuenta, mira una empresa inventada y pregunta.

Cada visitante es un usuario anónimo de Supabase. Qué puede hacer lo decide `get_membership`, y
cuánto puede preguntar, `app.limits`. La empresa la carga `scripts/demo.py`.
"""

import logging

from fastapi import HTTPException
from supabase import Client

from app.db import connect

logger = logging.getLogger(__name__)

STARTUP_SECONDS = 10


def join_demo(supabase: Client, user_id: str) -> None:
    if not supabase.rpc("join_demo", {"p_user_id": user_id}).execute().data:
        raise HTTPException(503, "La demo no está disponible por ahora")


def forget_visitors() -> None:
    """Al arrancar, borra los de hace más de una semana. Si no puede, el servidor prende igual."""
    try:
        forgotten = connect(STARTUP_SECONDS).rpc("forget_visitors", {}).execute().data
    except Exception:  # La base todavía no responde, o le falta la migración.
        logger.exception("No se pudieron borrar los visitantes viejos de la demo")
        return
    if forgotten:
        logger.info("Visitantes viejos de la demo que se borraron: %s", forgotten)
