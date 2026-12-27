"""La respuesta en vivo: el texto a medida que se escribe, y al final lo que se guardó."""

import asyncio
import json
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from app import limits
from app.ai import AIError
from app.files import Block, WordContent
from app.main import app
from tests.conftest import AUTH_A, COMPANY_A, USER_A
from tests.helpers import FakeAI, FakeSupabase

URL = f"/companies/{COMPANY_A}"


@pytest.fixture(autouse=True)
def document(client: TestClient) -> None:
    files = {"file": ("precios.txt", b"Tornillo: $100")}
    assert client.post(f"{URL}/documents", files=files, headers=AUTH_A).status_code == 202


def stream(client: TestClient, **body: object) -> httpx.Response:
    body = {"question": "¿Cuánto sale?"} | body
    return client.post(f"{URL}/questions/stream", json=body, headers=AUTH_A)


def events(response: httpx.Response) -> list[dict]:
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def test_the_text_first_and_then_what_was_saved(client: TestClient, ai: FakeAI) -> None:
    ai.text = "Sale $100.\n\nCon «IVA»"
    *texts, last = events(stream(client))
    assert [e["text"] for e in texts] == ["Sale ", "$100.\n\n", "Con ", "«IVA»"]
    exchange = last["exchange"]
    assert exchange["answer"] == "".join(e["text"] for e in texts)
    # Lo mismo que al volver a abrirlo, y que por la otra ruta.
    chat = exchange.pop("conversation_id")
    [reopened] = client.get(f"{URL}/conversations/{chat}", headers=AUTH_A).json()
    assert reopened | {"offer": None} == exchange
    body = {"question": "¿Cuánto sale?"}
    other = client.post(f"{URL}/questions", json=body, headers=AUTH_A).json()
    same = {key: value for key, value in other.items() if key not in ("id", "conversation_id")}
    assert same == {key: value for key, value in exchange.items() if key != "id"}


def test_a_file_comes_at_the_end(client: TestClient, ai: FakeAI, db: FakeSupabase) -> None:
    block = Block(type="paragraph", text="Hola", table=[], sources=[1])
    ai.file = WordContent(title="Informe", summary="Listo.", blocks=[block])
    [last] = events(stream(client))
    assert (last["exchange"]["answer"], last["exchange"]["file"]["name"]) == ("Listo.", "Informe.docx")
    assert (db.used["questions"], db.used["files"]) == (1, 1)


def test_what_fails_before_the_text_answers_with_its_code(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    missing = stream(client, conversation_id="00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404
    ai.error = AIError("IA saturada", temporary=True)
    saturated = stream(client)
    assert (saturated.status_code, saturated.json()) == (503, {"detail": "IA saturada"})
    ai.error = None
    assert db.used["questions"] == 0
    db.quotas["questions"] = 0
    assert stream(client).status_code == 429
    db.quotas["questions"] = 500
    db.failures.add(("conversations", "update"))
    broken = stream(client, document_ids=["00000000-0000-0000-0000-000000000000"])
    assert "falla simulada" not in broken.text
    assert not limits._slow_requests


def test_what_fails_halfway_says_so_and_is_not_saved(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    ai.text, ai.broken = "Sale cien", AIError("Se cortó la IA", temporary=True, counts=True)
    assert events(stream(client)) == [
        {"text": "Sale "},
        {"text": "cien"},
        {"error": "Se cortó la IA"},
    ]
    assert db.tables["conversation_exchanges"] == []
    assert db.used["questions"] == 1
    assert not limits._slow_requests


def test_cutting_the_connection_does_not_stop_it(
    client: TestClient, ai: FakeAI, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se corta después del primer pedazo: ocupa su lugar hasta terminar, se guarda y cuenta una."""
    writing, original = Event(), ai.answer

    def answer(question: str, fragments: list[dict], on_text):
        on_text("Sale ")
        assert writing.wait(10)
        return original(question, fragments)

    monkeypatch.setattr(ai, "answer", answer)

    async def ask_and_leave() -> None:
        sent, started = [], asyncio.Event()
        body = json.dumps({"question": "¿Cuánto sale?"}).encode()
        path = f"{URL}/questions/stream"
        requests = [{"type": "http.request", "body": body, "more_body": False}]

        async def receive() -> dict:
            if requests:
                return requests.pop()
            await started.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            sent.append(message)
            if message.get("body"):
                started.set()

        scope = {
            "type": "http",
            "method": "POST",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [
                (b"authorization", AUTH_A["Authorization"].encode()),
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
        await asyncio.wait_for(app(scope, receive, send), 10)
        assert b"exchange" not in b"".join(m.get("body", b"") for m in sent)
        assert limits._slow_requests[USER_A] == 1
        assert db.tables["conversation_exchanges"] == []
        writing.set()
        async with asyncio.timeout(10):
            while limits._slow_requests:
                await asyncio.sleep(0.01)

    asyncio.run(ask_and_leave())
    [saved] = db.tables["conversation_exchanges"]
    assert saved["answer"] == ai.text
    assert db.used["questions"] == 1


def test_no_more_than_four_at_once(client: TestClient, ai: FakeAI) -> None:
    limits._slow_requests[USER_A] = limits.MAX_SLOW_REQUESTS
    try:
        busy = stream(client)
        assert (busy.status_code, "en curso" in busy.json()["detail"]) == (429, True)
        assert ai.answered == ""
    finally:
        limits._slow_requests.clear()
