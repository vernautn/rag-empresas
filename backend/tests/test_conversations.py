from fastapi.testclient import TestClient

from app.ai import AIError
from app.questions import HISTORY_COUNT
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, COMPANY_B, USER_B
from tests.helpers import FakeAI, FakeSupabase, make_member

URL = f"/companies/{COMPANY_A}/conversations"


def ask(
    client: TestClient,
    question: str,
    conversation_id: str | None = None,
    headers: dict = AUTH_A,
    company: str = COMPANY_A,
):
    body = {"question": question, "conversation_id": conversation_id}
    return client.post(f"/companies/{company}/questions", json=body, headers=headers)


def upload(client: TestClient) -> str:
    files = {"file": ("nota.txt", b"Abre a las 8")}
    url = f"/companies/{COMPANY_A}/documents"
    return client.post(url, files=files, headers=AUTH_A).json()["id"]


def test_saves_and_reopens_a_conversation(client: TestClient) -> None:
    upload(client)
    first = ask(client, "¿Cuándo abre?").json()
    conversation_id = first["conversation_id"]
    second = ask(client, "¿Y los sábados?", conversation_id).json()

    assert second["conversation_id"] == conversation_id
    assert client.get(URL, headers=AUTH_A).json() == [
        {"id": conversation_id, "title": "¿Cuándo abre?", "document_ids": None}
    ]
    exchanges = client.get(f"{URL}/{conversation_id}", headers=AUTH_A).json()
    assert [e["question"] for e in exchanges] == ["¿Cuándo abre?", "¿Y los sábados?"]
    assert exchanges[0]["sources"] == first["sources"]
    assert exchanges[0]["sources"][0]["filename"] == "nota.txt"


def test_follow_up_is_completed_with_recent_history(
    client: TestClient, ai: FakeAI
) -> None:
    upload(client)
    conversation_id = ask(client, "0").json()["conversation_id"]
    assert ai.history is None
    for number in range(1, HISTORY_COUNT + 2):
        ask(client, str(number), conversation_id)

    assert [e["question"] for e in ai.history] == [
        str(n) for n in range(1, HISTORY_COUNT + 1)
    ]
    completed = f"completa: {HISTORY_COUNT + 1}"
    assert ai.embedded == ai.answered == completed


def test_conversations_are_private(client: TestClient, db: FakeSupabase) -> None:
    db.tables["company_members"].append(make_member(COMPANY_A, USER_B, "A", "member"))
    conversation_id = ask(client, "privada").json()["conversation_id"]
    url = f"{URL}/{conversation_id}"

    assert client.get(URL, headers=AUTH_B).json() == []
    assert client.get(url, headers=AUTH_B).status_code == 404
    assert client.delete(url, headers=AUTH_B).status_code == 404
    assert ask(client, "x", conversation_id, AUTH_B).status_code == 404
    assert ask(client, "x", conversation_id, AUTH_B, COMPANY_B).status_code == 404
    assert len(client.get(url, headers=AUTH_A).json()) == 1


def test_deletes_a_conversation(client: TestClient) -> None:
    conversation_id = ask(client, "hola").json()["conversation_id"]
    url = f"{URL}/{conversation_id}"
    assert client.delete(url, headers=AUTH_A).status_code == 204
    assert client.get(URL, headers=AUTH_A).json() == []
    assert ask(client, "¿sigue?", conversation_id).status_code == 404


def test_failed_question_is_not_saved(client: TestClient, ai: FakeAI) -> None:
    ai.error = AIError("falló")
    assert ask(client, "hola").status_code == 502
    assert client.get(URL, headers=AUTH_A).json() == []
