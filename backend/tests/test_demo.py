"""La demo pública: qué puede hacer un visitante, y cuánto. Con la base, en tests/integracion."""

from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from starlette.requests import HTTPConnection

from app import demo, limits
from app.config import get_settings
from app.main import app
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, COMPANY_B, USER_B
from tests.helpers import FakeSupabase

URL = f"/companies/{COMPANY_A}"
QUESTION = {"question": "¿?"}

# Lo único que un visitante puede hacer además de mirar. Con sus propios chats y avisos.
ALLOWED = {
    ("POST", "/companies/{company_id}/questions"),
    ("POST", "/companies/{company_id}/questions/stream"),
    ("POST", "/companies/{company_id}/readings/stream"),
    ("POST", "/companies/{company_id}/conversations/search"),
    ("PATCH", "/companies/{company_id}/conversations/{conversation_id}"),
    ("DELETE", "/companies/{company_id}/conversations/{conversation_id}"),
    ("POST", "/companies/{company_id}/dates/seen"),
}


@pytest.fixture(autouse=True)
def visitor(db: FakeSupabase) -> Iterator[None]:
    """La empresa A es la demo y la administra A. El usuario B entró como visitante."""
    db.tables["company_members"].pop()
    db.tables["company_members"][0]["companies"]["is_demo"] = True
    db.visitors.add(USER_B)
    yield
    limits._DemoQuestions.asked.clear()


@pytest.fixture
def published(monkeypatch: pytest.MonkeyPatch) -> None:
    """Como en internet: la dirección del visitante llega en una cabecera."""
    monkeypatch.setattr(get_settings(), "client_ip_header", "CF-Connecting-IP")


def enter(client: TestClient) -> list[dict]:
    return client.get("/companies", headers=AUTH_B).json()


def test_a_visitor_enters_and_asks(client: TestClient) -> None:
    assert client.get(f"{URL}/documents", headers=AUTH_B).status_code == 404  # Todavía no entró.
    assert enter(client) == enter(client)
    assert enter(client) == [
        {"id": COMPANY_A, "name": "Empresa", "is_admin": False, "only_look": True}
    ]
    assert client.get(f"{URL}/documents", headers=AUTH_B).status_code == 200
    assert client.post(f"{URL}/questions", json=QUESTION, headers=AUTH_B).status_code == 200


def test_without_a_demo_there_is_nothing_to_see(client: TestClient, db: FakeSupabase) -> None:
    db.tables["company_members"][0]["companies"]["is_demo"] = False
    response = client.get("/companies", headers=AUTH_B)
    assert (response.status_code, "demo" in response.json()["detail"]) == (503, True)
    assert client.get(f"{URL}/documents", headers=AUTH_B).status_code == 404


def test_a_visitor_only_does_what_is_allowed(
    client: TestClient, subtests: pytest.Subtests
) -> None:
    """Prueba cada ruta que hay, también las que se agreguen: lo que no está en la lista, no puede."""
    enter(client)
    ids = {"company_id": COMPANY_A} | dict.fromkeys(
        ("document_id", "folder_id", "conversation_id", "exchange_id", "invitation_id"), COMPANY_B
    )
    ids |= {"user_id": USER_B, "date_id": 1}
    changes = {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        for method in route.methods or []
        if method not in ("GET", "HEAD") and route.path.startswith("/companies")
    }
    assert ALLOWED < changes
    for method, path in sorted(changes):
        with subtests.test(method=method, path=path):
            sent = {"json": {"name": "Otra"}} if path == "/companies" else {}
            response = client.request(method, path.format(**ids), headers=AUTH_B, **sent)
            rejected = (response.status_code, response.json()["detail"]) == (403, demo_message())
            assert rejected == ((method, path) not in ALLOWED)


def demo_message() -> str:
    return "En la demo podés mirar y preguntar, pero no cambiar nada"


def test_who_runs_the_demo_can_change_it(client: TestClient) -> None:
    [company] = client.get("/companies", headers=AUTH_A).json()
    assert (company["is_admin"], company["only_look"]) == (True, False)
    file = {"file": ("a.txt", b"hola")}
    assert client.post(f"{URL}/documents", files=file, headers=AUTH_A).status_code == 202


def test_questions_per_day(
    client: TestClient, published: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "MAX_DEMO_QUESTIONS", 2)
    monkeypatch.setattr(limits, "MAX_DEMO_QUESTIONS_IN_TOTAL", 3)
    enter(client)

    def ask(address: str, headers: dict = AUTH_B, path: str = "questions") -> int:
        headers = headers | {"CF-Connecting-IP": address}
        return client.post(f"{URL}/{path}", json=QUESTION, headers=headers).status_code

    assert [ask("192.0.2.1"), ask("192.0.2.1", path="questions/stream")] == [200, 200]
    assert ask("192.0.2.1") == 429
    # Aunque diga ser otro: la dirección la pone quien aloja la app.
    assert ask("192.0.2.1", AUTH_B | {"X-Forwarded-For": "192.0.2.9"}) == 429
    assert [ask("192.0.2.2"), ask("192.0.2.3")] == [200, 429]  # Se terminaron las de todos.
    assert ask("192.0.2.1", AUTH_A) == 200  # A quien la administra no lo limita.

    monkeypatch.setattr(limits, "today", lambda: limits.date(2100, 1, 1))
    assert ask("192.0.2.1") == 200


def test_other_companies_are_not_limited(
    client: TestClient, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    db.tables["company_members"][0]["companies"]["is_demo"] = False
    monkeypatch.setattr(limits, "MAX_DEMO_QUESTIONS", 0)
    assert client.post(f"{URL}/questions", json=QUESTION, headers=AUTH_A).status_code == 200


@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        ("192.0.2.1", "192.0.2.1"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:ffff::1", "2001:db8:1:2::/64"),
        ("cualquier cosa", "desconocida"),
        (None, "desconocida"),
    ],
)
def test_client_address(published: None, sent: str | None, expected: str) -> None:
    headers = [(b"cf-connecting-ip", sent.encode())] if sent else []
    headers.append((b"x-forwarded-for", b"198.51.100.1"))
    scope = {"type": "http", "headers": headers, "client": ("10.0.0.1", 1)}
    assert limits.client_address(HTTPConnection(scope)) == expected


def test_too_many_requests_in_a_minute(published: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits, "MAX_REQUESTS_PER_MINUTE", 2)
    clock = SimpleNamespace(now=600.0)
    monkeypatch.setattr(limits, "monotonic", lambda: clock.now)
    client = TestClient(limits.RateLimit(app))

    def get(address: str, path: str = "/companies") -> int:
        return client.get(path, headers={"CF-Connecting-IP": address}).status_code

    assert [get("192.0.2.1") for _ in range(4)] == [401, 401, 429, 429]
    assert get("192.0.2.2") == 401
    assert get("192.0.2.1", "/health") == 200  # La pide quien aloja la app, para saber si anda.
    clock.now += 60
    assert get("192.0.2.1") == 401


def test_old_visitors_are_forgotten_on_startup(
    db: FakeSupabase, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    called = []
    db._rpc_forget_visitors = lambda: called.append(1) or 3
    monkeypatch.setattr(demo, "connect", lambda _seconds: db)
    caplog.set_level("INFO")
    demo.forget_visitors()
    assert called and "borraron: 3" in caplog.text

    def broken(_seconds: int) -> None:
        raise RuntimeError("la base no responde")

    monkeypatch.setattr(demo, "connect", broken)
    demo.forget_visitors()  # No frena el arranque.
    assert "No se pudieron borrar" in caplog.text
