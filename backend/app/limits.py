"""Frenos para que una sola persona no pueda trabar el servidor, y cabeceras de seguridad."""

from collections import Counter
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import date
from ipaddress import ip_address, ip_network
from time import monotonic

from fastapi import Depends, HTTPException, Request
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth import MembershipDep, UserDep
from app.config import get_settings
from app.date_text import today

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

MAX_REQUESTS_PER_MINUTE = 240  # Por dirección. Una oficina entera puede salir por la misma.
# En la demo, por día. La IA gratuita también tiene un tope por día, que es de todos.
MAX_DEMO_QUESTIONS = 20  # Por dirección: un visitante puede entrar muchas veces, como si fuera otro.
MAX_DEMO_QUESTIONS_IN_TOTAL = 150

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


def client_address(connection: HTTPConnection) -> str:
    """De dónde viene un pedido, para contar los de cada uno."""
    header = get_settings().client_ip_header
    client = connection.client
    found = connection.headers.get(header) if header else client and client.host
    try:
        address = ip_address(found or "")
    except ValueError:
        return "desconocida"  # Todas juntas: que falte el dato no puede servir para saltear el tope.
    # Con IPv6, cada casa recibe muchísimas direcciones que empiezan igual.
    return str(ip_network((address, 64), strict=False) if address.version == 6 else address)


class RateLimit:
    """Corta a quien manda demasiados pedidos seguidos, antes de mirar la sesión."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.minute = 0
        self.requests: Counter[str] = Counter()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/health":
            await self.app(scope, receive, send)
            return
        minute = int(monotonic() // 60)
        if minute != self.minute:  # Así, además, nunca junta direcciones viejas.
            self.minute, self.requests = minute, Counter()
        address = client_address(HTTPConnection(scope))
        self.requests[address] += 1
        if self.requests[address] > MAX_REQUESTS_PER_MINUTE:
            message = {"detail": "Son demasiados pedidos seguidos. Esperá un minuto."}
            await JSONResponse(message, 429, {"Retry-After": "60"})(scope, receive, send)
            return
        await self.app(scope, receive, send)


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


class _DemoQuestions:
    """Las de hoy, por dirección. Se guardan en memoria: si el servidor se reinicia, empieza de cero."""

    day = date.min
    asked: Counter[str] = Counter()


async def _count_demo_question(request: Request, membership: MembershipDep) -> None:
    """Cuenta también las que fallan: igual pudieron usar la IA."""
    if not membership.is_demo or membership.is_admin:
        return
    if _DemoQuestions.day != today():
        _DemoQuestions.day, _DemoQuestions.asked = today(), Counter()
    asked, address = _DemoQuestions.asked, client_address(request)
    if asked[address] >= MAX_DEMO_QUESTIONS:
        raise HTTPException(
            429, f"Llegaste a las {MAX_DEMO_QUESTIONS} preguntas por día de la demo. Volvé mañana."
        )
    if asked.total() >= MAX_DEMO_QUESTIONS_IN_TOTAL:
        raise HTTPException(429, "Hoy ya se hicieron muchas preguntas en la demo. Volvé mañana.")
    asked[address] += 1


DemoQuestion = Depends(_count_demo_question)
