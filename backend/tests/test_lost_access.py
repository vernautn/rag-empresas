"""Perder el acceso a una carpeta también tapa las respuestas y los archivos que usaron lo de ahí."""

from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient

from app import conversations
from app.files import Block, WordContent
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, USER_B
from tests.helpers import FakeAI, FakeSupabase, make_member

URL = f"/companies/{COMPANY_A}"
SALARY = "Marta cobra 987654"
# Usa los dos documentos: el privado y el que ve toda la empresa.
REPORT = WordContent(
    title="Informe de Marta",
    summary=SALARY,
    blocks=[Block(type="paragraph", text=SALARY, table=[], sources=[1, 2])],
)
SECRETS = ("987654", "Informe", "sueldos.txt")


@dataclass(frozen=True)
class Folder:
    """La carpeta con el documento privado. B, que no administra la empresa, empieza viéndolo."""

    client: TestClient
    way: str
    id: str
    document_id: str

    def lose(self) -> None:
        self._set(sees=False)

    def recover(self) -> None:
        self._set(sees=True)

    def _set(self, sees: bool) -> None:
        if self.way == "el documento se mueve":
            url, body = f"{URL}/documents/{self.document_id}", {"folder_id": None if sees else self.id}
            response = self.client.patch(url, json=body, headers=AUTH_A)
        else:
            url, body = f"{URL}/folders/{self.id}", folder_data(self.way, sees)
            response = self.client.put(url, json=body, headers=AUTH_A)
        assert response.status_code == 200


def folder_data(way: str, sees: bool) -> dict:
    chosen = sees and way == "lo sacan de la carpeta"
    return {
        "name": "Dirección",
        "restricted": not (sees and way == "la carpeta se cierra"),
        "user_ids": [USER_B] if chosen else [],
    }


@pytest.fixture(params=["lo sacan de la carpeta", "la carpeta se cierra", "el documento se mueve"])
def folder(request: pytest.FixtureRequest, client: TestClient, db: FakeSupabase) -> Folder:
    db.tables["company_members"].append(make_member(COMPANY_A, USER_B, "A", "member"))
    way = request.param
    data = folder_data(way, sees=True)
    folder_id = client.post(f"{URL}/folders", json=data, headers=AUTH_A).json()["id"]
    inside = None if way == "el documento se mueve" else folder_id
    document_id = upload(client, "sueldos.txt", inside)
    upload(client, "horarios.txt")
    return Folder(client, way, folder_id, document_id)


def upload(client: TestClient, name: str, folder_id: str | None = None) -> str:
    data = {"folder_id": folder_id} if folder_id else {}
    files = {"file": (name, name.encode())}
    response = client.post(f"{URL}/documents", files=files, data=data, headers=AUTH_A)
    return response.json()["id"]


def ask(client: TestClient, question: str, chat: str | None = None, headers: dict = AUTH_B) -> dict:
    body = {"question": question, "conversation_id": chat}
    response = client.post(f"{URL}/questions", json=body, headers=headers)
    assert response.status_code == 200
    return response.json()


def reopen(client: TestClient, chat: str, headers: dict = AUTH_B) -> list[dict]:
    response = client.get(f"{URL}/conversations/{chat}", headers=headers)
    assert response.status_code == 200
    return response.json()


def only_the_question(exchange: dict) -> dict:
    return {
        "id": exchange["id"],
        "question": exchange["question"],
        "answer": "",
        "sources": [],
        "file": None,
        "hidden": True,
        "outdated": [],
    }


def test_hides_the_answer_and_its_file_until_access_returns(
    client: TestClient, ai: FakeAI, folder: Folder
) -> None:
    ai.file = REPORT
    exchange = ask(client, "¿Cuánto cobra?")
    chat, path = exchange["conversation_id"], exchange["file"]["path"]
    assert [s["filename"] for s in exchange["sources"]] == ["sueldos.txt", "horarios.txt"]
    before = reopen(client, chat)
    assert (before[0]["answer"], before[0]["hidden"]) == (SALARY, False)

    # Las direcciones que quedaron guardadas de antes. La última, en un formato que no tiene.
    ways_in = ["", "?format=docx", "?format=pdf", "/preview", "?format=xlsx"]
    missing = path.replace(f"/files/{exchange['id']}", "/files/99")

    def get(file: str) -> list[tuple]:
        responses = [client.get(file + way, headers=AUTH_B) for way in ways_in]
        return [(r.status_code, r.content if r.status_code == 404 else None) for r in responses]

    assert [status for status, _ in get(path)] == [200, 200, 200, 200, 422]

    folder.lose()
    # Ni la fuente que sí ve: con el nombre ya se sabría de qué era.
    assert reopen(client, chat) == [only_the_question(exchange)]
    assert get(path) == get(missing)
    assert {status for status, _ in get(path)} == {404}

    folder.recover()
    assert reopen(client, chat) == before
    assert [status for status, _ in get(path)] == [200, 200, 200, 200, 422]


@pytest.mark.parametrize("cited", [[1, 2], [2, 1]])
def test_one_source_is_enough(
    client: TestClient, ai: FakeAI, folder: Folder, cited: list[int]
) -> None:
    ai.sources = cited
    exchange = ask(client, "¿Cuánto cobra?")
    assert len(exchange["sources"]) == 2
    folder.lose()
    assert reopen(client, exchange["conversation_id"]) == [only_the_question(exchange)]


def test_the_ai_receives_only_the_other_exchanges(
    client: TestClient, ai: FakeAI, folder: Folder
) -> None:
    ai.text, ai.sources = "Abre a las 8", [2]
    public = ask(client, "¿Cuándo abre?")
    chat = public["conversation_id"]
    ai.text, ai.sources = "No lo encontré", []
    without_sources = ask(client, "¿Quién limpia?", chat)
    ai.file, ai.text = REPORT, "Respuesta"
    secret = ask(client, "¿Cuánto cobra?", chat)
    # Repite el dato sin citarlo: también salió de ahí.
    ai.file, ai.text = None, "El doble de 987654"
    repeated = ask(client, "¿Y el doble?", chat)

    folder.lose()
    ai.seen, ai.sources = [], [1]
    ask(client, "¿Y el sábado?", chat)
    assert ai.history == [
        {"question": "¿Cuándo abre?", "answer": "Abre a las 8", "file": None},
        {"question": "¿Quién limpia?", "answer": "No lo encontré", "file": None},
    ]
    received = str([ai.history, ai.embedded, ai.answered, ai.seen])
    assert "horarios.txt" in received
    assert not [text for text in (*SECRETS, "cobra") if text in received]
    # Las demás del mismo chat se siguen viendo.
    shown = reopen(client, chat)
    assert shown[2:4] == [only_the_question(secret), only_the_question(repeated)]
    for index, exchange in ((0, public), (1, without_sources)):
        assert shown[index] | {"conversation_id": chat, "offer": None} == exchange

    folder.recover()
    ask(client, "¿Y ella?", chat)
    assert ai.history[2] == {
        "question": "¿Cuánto cobra?",
        "answer": SALARY,
        "file": "Informe de Marta.docx",
    }


def test_a_chat_with_nothing_visible_starts_over(
    client: TestClient, ai: FakeAI, folder: Folder
) -> None:
    chat = ask(client, "¿Cuánto cobra?")["conversation_id"]
    folder.lose()
    ask(client, "¿Y Juan?", chat)
    assert ai.history is None
    assert ai.answered == ai.embedded == "¿Y Juan?"


def test_nothing_changes_for_admins(client: TestClient, ai: FakeAI, folder: Folder) -> None:
    ai.file = REPORT
    exchange = ask(client, "¿Cuánto cobra?", headers=AUTH_A)
    chat, path = exchange["conversation_id"], exchange["file"]["path"]
    before = reopen(client, chat, AUTH_A)

    folder.lose()
    assert reopen(client, chat, AUTH_A) == before
    assert before[0]["answer"] == SALARY
    for way in ("", "?format=pdf", "/preview"):
        assert client.get(path + way, headers=AUTH_A).status_code == 200
    ask(client, "¿Y Juan?", chat, AUTH_A)
    assert [e["answer"] for e in ai.history] == [SALARY]


def test_losing_it_while_the_ai_answers(
    client: TestClient, ai: FakeAI, folder: Folder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Armar un archivo tarda hasta dos minutos: en ese tiempo puede cambiar quién ve la carpeta."""
    ai.file = REPORT

    def build_file(*_: object) -> WordContent:
        folder.lose()
        return REPORT

    monkeypatch.setattr(ai, "build_file", build_file)
    exchange = ask(client, "¿Cuánto cobra?")
    chat = exchange["conversation_id"]
    assert exchange == only_the_question(exchange) | {"conversation_id": chat, "offer": None}

    folder.recover()  # Quedó guardada entera.
    assert (reopen(client, chat)[0]["answer"], reopen(client, chat)[0]["hidden"]) == (SALARY, False)


@pytest.mark.parametrize("deleted", ["el chat", "el documento"])
def test_deleting_something_meanwhile_does_not_uncover_it(
    client: TestClient,
    db: FakeSupabase,
    ai: FakeAI,
    folder: Folder,
    monkeypatch: pytest.MonkeyPatch,
    deleted: str,
) -> None:
    """Se borra entre que se guarda la respuesta y que se controla si todavía la puede ver."""
    ai.file = REPORT

    def build_file(*_: object) -> WordContent:
        folder.lose()
        return REPORT

    def file_link(*args: object) -> dict:  # Se llama justo en el medio.
        saved = db.tables["conversation_exchanges"]
        # Lo que la base borra en cascada.
        (saved if deleted == "el chat" else saved[0]["exchange_sources"]).clear()
        return link(*args)

    link = conversations.file_link
    monkeypatch.setattr(ai, "build_file", build_file)
    monkeypatch.setattr(conversations, "file_link", file_link)
    body = {"question": "¿Cuánto cobra?"}
    response = client.post(f"{URL}/questions", json=body, headers=AUTH_B)
    if deleted == "el chat":
        assert (response.status_code, "se borró" in response.json()["detail"]) == (404, True)
    else:
        assert (response.status_code, response.json()["hidden"]) == (200, True)
    assert not [text for text in SECRETS if text in response.text]
