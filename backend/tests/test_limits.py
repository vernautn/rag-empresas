from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app import limits
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, COMPANY_B, USER_A
from tests.helpers import FakeSupabase

DOCUMENTS = f"/companies/{COMPANY_A}/documents"


def in_pieces(piece: bytes, count: int, sent: list[int]) -> Iterator[bytes]:
    """Un pedido que no dice cuánto ocupa."""
    for _ in range(count):
        sent.append(len(piece))
        yield piece


@pytest.mark.parametrize(
    ("url", "content_type"),
    [
        ("/companies", "application/json"),
        (DOCUMENTS, "multipart/form-data; boundary=x"),
    ],
)
def test_huge_requests_are_rejected_before_the_session(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, url: str, content_type: str
) -> None:
    monkeypatch.setattr(limits, "MAX_JSON_BYTES", 1000)
    monkeypatch.setattr(limits, "MAX_UPLOAD_BYTES", 1000)
    headers = {"Content-Type": content_type}
    assert client.post(url, content=b"x" * 1001, headers=headers).status_code == 413
    start = b'--x\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n'
    body = in_pieces(start + b"x" * 400, 5, [])
    assert client.post(url, content=body, headers=headers).status_code == 413


def test_the_browser_can_read_the_rejection(client: TestClient) -> None:
    origin = {"Origin": "http://localhost:3000"}
    response = client.post("/companies", content=b"x" * 300_000, headers=origin)
    assert response.json()["detail"] == "El pedido es demasiado grande"
    assert response.headers["access-control-allow-origin"] == origin["Origin"]


def test_rejects_a_false_size(client: TestClient) -> None:
    response = client.post("/companies", content=b"{}", headers={"Content-Length": "-5"})
    assert response.status_code == 413


def test_responses_carry_the_security_headers(client: TestClient) -> None:
    for response in (client.get("/health"), client.get("/companies"), client.get("/no-existe")):
        assert limits.HEADERS.items() <= dict(
            (name.title(), value) for name, value in response.headers.items()
        ).items()


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_list_of_routes_is_not_public(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


def test_one_person_cannot_take_every_slot(client: TestClient) -> None:
    limits._slow_requests[USER_A] = limits.MAX_SLOW_REQUESTS
    try:
        question = {"question": "¿?"}
        busy = client.post(f"/companies/{COMPANY_A}/questions", json=question, headers=AUTH_A)
        assert (busy.status_code, "en curso" in busy.json()["detail"]) == (429, True)
        # Lo rápido y los demás siguen andando.
        assert client.get(DOCUMENTS, headers=AUTH_A).status_code == 200
        other = client.post(f"/companies/{COMPANY_B}/questions", json=question, headers=AUTH_B)
        assert other.status_code == 200
    finally:
        limits._slow_requests.clear()


def test_the_slot_is_released(client: TestClient, db: FakeSupabase) -> None:
    file = {"file": ("a.txt", b"hola")}
    assert client.post(DOCUMENTS, files=file, headers=AUTH_A).status_code == 202
    db.failures.add(("storage", "upload"))
    file = {"file": ("b.txt", b"chau")}
    assert client.post(DOCUMENTS, files=file, headers=AUTH_A).status_code == 502
    assert not limits._slow_requests
