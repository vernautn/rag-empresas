import asyncio

import httpx
import pytest

from app.limits import RateLimit
from scripts.check_published import check


async def api(scope, receive, send) -> None:
    status = {"/health": 200, "/environment": 404}.get(scope["path"], 401)
    await send({"type": "http.response.start", "status": status, "headers": []})
    await send({"type": "http.response.body", "body": b""})


def behind_cloudflare(app):
    async def edge(scope, receive, send) -> None:
        if b"cf-connecting-ip" in dict(scope["headers"]):
            await send({"type": "http.response.start", "status": 403, "headers": []})
            await send({"type": "http.response.body", "body": b""})
        else:
            await app(scope, receive, send)

    return edge


@pytest.mark.parametrize("edge", [lambda app: app, behind_cloudflare])
@pytest.mark.parametrize(("believed", "wrong"), [(False, 0), (True, 1)])
def test_it_finds_a_limit_that_can_be_skipped(
    monkeypatch: pytest.MonkeyPatch, edge, believed: bool, wrong: int
) -> None:
    def address(connection) -> str:
        return connection.headers.get("x-forwarded-for", "") if believed else "198.51.100.7"

    monkeypatch.setattr("app.limits.client_address", address)
    transport = httpx.ASGITransport(edge(RateLimit(api)))
    assert len(asyncio.run(check("http://api", transport))) == wrong


def test_it_notices_a_server_that_does_not_answer() -> None:
    down = httpx.MockTransport(lambda _: httpx.Response(502))
    assert asyncio.run(check("http://api", down)) == ["No contesta."]
