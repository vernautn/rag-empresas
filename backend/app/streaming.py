"""Respuestas que llegan a medida que la IA las escribe."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from functools import partial

from anyio import CapacityLimiter, to_thread
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.limits import MAX_SLOW_REQUESTS_IN_TOTAL, slow_request

logger = logging.getLogger(__name__)

# Recibe cada pedazo de texto, en cuanto está.
type OnText = Callable[[str], None]

# Aparte de los hilos del servidor: así lo demás no espera a que la IA termine de escribir.
_threads = CapacityLimiter(MAX_SLOW_REQUESTS_IN_TOTAL)
_unfinished: set[asyncio.Task] = set()  # Python puede descartar a mitad una que nadie guarda.


async def stream(user_id: str, work: Callable[[OnText], BaseModel]) -> StreamingResponse:
    """Responde un JSON por renglón: `{"text": …}` por cada pedazo y, al final, `{"exchange": …}`
    con lo que devuelve `work`, o `{"error": …}`.

    Lo que falla antes del primer pedazo responde con su código, como en cualquier ruta. Si se corta
    la conexión, igual se termina y se guarda: la IA ya está trabajando, y si no contara, cortando a
    tiempo se la podría usar sin límite.
    """
    events: asyncio.Queue[dict | HTTPException] = asyncio.Queue()
    send = partial(asyncio.get_running_loop().call_soon_threadsafe, events.put_nowait)

    async def run() -> None:
        try:
            # Hasta que termina de verdad, y no hasta que se corta la conexión.
            with slow_request(user_id):
                saved = await to_thread.run_sync(
                    work, lambda text: send({"text": text}), limiter=_threads
                )
            events.put_nowait({"exchange": saved.model_dump(mode="json")})
        except HTTPException as error:
            events.put_nowait(error)
        except Exception:
            logger.exception("Falló una respuesta en vivo")
            events.put_nowait(HTTPException(500, "Algo falló al responder. Probá de nuevo."))

    task = asyncio.create_task(run())
    _unfinished.add(task)
    task.add_done_callback(_unfinished.discard)

    first = await events.get()
    if isinstance(first, HTTPException):
        raise first

    async def lines() -> AsyncIterator[str]:
        event = first
        while "text" in event:
            yield json.dumps(event, ensure_ascii=False) + "\n"
            event = await events.get()
            if isinstance(event, HTTPException):
                event = {"error": event.detail}
        yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")
