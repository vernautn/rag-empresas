"""Comprueba la API ya publicada, desde afuera. No usa claves ni toca datos.

    python -m scripts.check_published https://….onrender.com
"""

import asyncio
import sys
from collections import Counter
from ipaddress import ip_address

import httpx

from app.limits import MAX_REQUESTS_PER_MINUTE

FORGED = int(ip_address("203.0.113.0"))  # Direcciones reservadas para ejemplos: no son de nadie.
HEADERS = ("CF-Connecting-IP", "X-Forwarded-For", "X-Real-IP", "True-Client-IP")


async def check(url: str, transport: httpx.AsyncBaseTransport | None = None) -> list[str]:
    """Lo que está mal."""
    wrong = []
    limits = httpx.Limits(max_connections=20)
    # Con tiempo: si estaba dormida, tarda cerca de un minuto en contestar.
    async with httpx.AsyncClient(
        base_url=url, timeout=120, limits=limits, transport=transport
    ) as api:
        if (await api.get("/health")).status_code != 200:
            return ["No contesta."]
        if (await api.get("/environment")).status_code != 404:
            wrong.append("Está publicada con APP_ENV=pruebas.")

        # Cloudflare contesta 403 a quien manda la suya. Con ella adentro no llegaría ningún pedido
        # a la API, y no se sabría si el tope anda: se inventan solo las que deja pasar.
        names = [
            name
            for name in HEADERS
            if (await api.get("/health", headers={name: "203.0.113.1"})).status_code != 403
        ]
        print("Cabeceras que se pueden inventar:", ", ".join(names))

        # Cada pedido inventa una dirección distinta. Si la API se la cree, nunca llega al tope.
        async def forged(number: int) -> int:
            address = str(ip_address(FORGED + number % 250))
            headers = dict.fromkeys(names, address)
            return (await api.get("/companies", headers=headers)).status_code

        # El doble y algo más: en el medio puede empezar otro minuto, y con él otra cuenta.
        total = MAX_REQUESTS_PER_MINUTE * 2 + 20
        answers = Counter(await asyncio.gather(*map(forged, range(total))))
        print("Respuestas a los pedidos con la dirección inventada:", dict(answers))
        if not answers[429]:
            wrong.append("El tope de pedidos se puede saltear inventando la dirección.")
    return wrong


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if problems := asyncio.run(check(sys.argv[1])):
        sys.exit("\n".join(problems))
    print("Listo: está bien publicada.")
