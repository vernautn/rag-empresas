"""Frenos para que una sola persona no pueda trabar el servidor, y cabeceras de seguridad."""

from collections import Counter
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager

from fastapi import Depends, HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth import UserDep

MAX_FILE_BYTES = 20 * 1024 * 1024
FILE_TOO_LARGE = "El archivo supera el máximo de 20 MB"
MAX_UPLOAD_BYTES = MAX_FILE_BYTES + 64 * 1024  # El formulario agrega algo alrededor del archivo.
MAX_LOGO_BYTES = 2 * 1024 * 1024
LOGO_TOO_LARGE = "El logo supera el máximo de 2 MB"
MAX_BRAND_BYTES = MAX_LOGO_BYTES + 64 * 1024
MAX_JSON_BYTES = 256 * 1024

MAX_SLOW_REQUESTS = 4  # Por persona.
# Entre todos. El servidor tiene 40 hilos: el resto queda siempre para los pedidos rápidos.
MAX_SLOW_REQUESTS_IN_TOTAL = 30

HEADERS = {
    # Las respuestas son privadas y son datos: ni se guardan, ni se abren como página.
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
}


class BodyLimit:
    """Corta los pedidos demasiado grandes.

    FastAPI recibe el pedido entero antes de mirar la sesión: sin esto, alguien sin cuenta puede
    llenar la memoria o el disco.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit, message = _limit_for(scope["path"])
        declared = Headers(scope=scope).get("content-length", "0")
        if not declared.isdecimal() or int(declared) > limit:
            await JSONResponse({"detail": message}, 413)(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            # El tamaño declarado puede faltar, así que además se cuenta lo que llega.
            nonlocal received
            part = await receive()
            received += len(part.get("body", b""))
            if received > limit:
                raise HTTPException(413, message)
            return part

        await self.app(scope, limited_receive, send)


def _limit_for(path: str) -> tuple[int, str]:
    if path.endswith("/documents"):
        return MAX_UPLOAD_BYTES, FILE_TOO_LARGE
    if path.endswith(("/brand", "/brand/sample")):
        return MAX_BRAND_BYTES, LOGO_TOO_LARGE
    return MAX_JSON_BYTES, "El pedido es demasiado grande"


class SecurityHeaders:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(HEADERS)
            await send(message)

        await self.app(scope, receive, send_with_headers)


_slow_requests: Counter[str] = Counter()


@contextmanager
def slow_request(user_id: str) -> Iterator[None]:
    """Los pedidos lentos ocupan un hilo cada uno: nadie puede acaparar todos.

    Se usa siempre desde el hilo principal, así que contar y anotar no se cruza con otro pedido.
    """
    if _slow_requests[user_id] >= MAX_SLOW_REQUESTS:
        raise HTTPException(429, "Tenés varios pedidos en curso. Esperá a que terminen.")
    _slow_requests[user_id] += 1
    try:
        yield
    finally:
        _slow_requests[user_id] -= 1
        if not _slow_requests[user_id]:
            del _slow_requests[user_id]


async def _take_slot(user: UserDep) -> AsyncIterator[None]:
    with slow_request(user.id):
        yield


# Con "function" se libera al terminar la ruta, sin esperar a que se procese el documento.
SlowRequest = Depends(
    _take_slot, scope="function", max_concurrency=MAX_SLOW_REQUESTS_IN_TOTAL
)
