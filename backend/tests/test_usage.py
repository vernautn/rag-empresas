from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.ai import AIError
from app.files import Block, WordContent
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, USER_B
from tests.helpers import FakeAI, FakeSupabase, make_member

URL = f"/companies/{COMPANY_A}"


def upload(client: TestClient, content: bytes | None = None):
    """Cada vez, uno distinto."""
    name = f"{uuid4()}.txt"
    files = {"file": (name, name.encode() if content is None else content)}
    return client.post(f"{URL}/documents", files=files, headers=AUTH_A)


def ask(client: TestClient):
    return client.post(f"{URL}/questions", json={"question": "¿?"}, headers=AUTH_A)


def word(source: int) -> WordContent:
    block = Block(type="paragraph", text="Hola", table=[], sources=[source])
    return WordContent(title="Informe", summary="Listo.", blocks=[block])


def test_counts_what_was_used(client: TestClient, ai: FakeAI) -> None:
    upload(client)
    ask(client)
    ai.file = word(source=1)
    ask(client)
    usage = client.get(f"{URL}/usage", headers=AUTH_A).json()
    assert (usage["plan"], usage["renews_on"]) == ("Inicial", "2027-01-01")
    assert usage["limits"] == [
        {"kind": "questions", "used": 2, "quota": 500},
        {"kind": "files", "used": 1, "quota": 50},
        {"kind": "documents", "used": 1, "quota": 200},
        {"kind": "readings", "used": 0, "quota": 30},
    ]


def test_only_admins_see_the_usage(client: TestClient, db: FakeSupabase) -> None:
    db.tables["company_members"].append(make_member(COMPANY_A, USER_B, "A", "member"))
    assert client.get(f"{URL}/usage", headers=AUTH_B).status_code == 403


def test_stops_at_the_limit(client: TestClient, db: FakeSupabase, ai: FakeAI) -> None:
    db.quotas = {"questions": 2, "files": 0, "documents": 1}
    upload(client)
    response = upload(client)
    assert response.status_code == 429
    assert response.json()["detail"] == (
        "La empresa llegó al límite de 1 documentos subidos por mes. Se renueva el 1/1."
    )
    assert len(db.tables["documents"]) == 1

    ai.file = word(source=1)
    assert "0 archivos armados" in ask(client).json()["detail"]
    ai.file = None  # Pedir ese archivo contó como pregunta: la IA tuvo que leerla.
    assert ask(client).status_code == 200
    ai.answered = ""
    assert ask(client).status_code == 429
    assert ai.answered == ""


def test_failures_do_not_count(client: TestClient, db: FakeSupabase, ai: FakeAI) -> None:
    upload(client)
    ai.error = AIError("IA saturada", temporary=True)
    assert ask(client).status_code == 503
    upload(client)
    db.failures.add(("storage", "upload"))
    assert upload(client).status_code == 502
    ai.error = None
    ai.file = word(source=99)  # Sin datos, no hay archivo.
    assert ask(client).json()["file"] is None
    assert db.used == {"questions": 1, "files": 0, "documents": 1, "readings": 0}


def test_failures_caused_by_the_request_count(
    client: TestClient, db: FakeSupabase, ai: FakeAI
) -> None:
    """Si no, repitiendo algo que siempre falla se usaría la IA sin límite."""
    upload(client)
    ai.error = AIError("Demasiado largo", counts=True)
    assert ask(client).status_code == 502
    upload(client)
    assert db.used == {"questions": 1, "files": 0, "documents": 2, "readings": 0}


@pytest.mark.parametrize("moment", ["waiting", "reading"])
def test_deleting_a_document_halfway_counts(
    client: TestClient, db: FakeSupabase, ai: FakeAI, monkeypatch: pytest.MonkeyPatch, moment: str
) -> None:
    embedded = []
    embed = ai.embed_documents

    def delete_and_embed(title: str, texts: list[str]) -> list:
        embedded.append(texts)
        db.tables["documents"].clear()
        db.failures.add(("document_chunks", "insert"))  # Son de un documento que ya no existe.
        return embed(title, texts)

    monkeypatch.setattr(ai, "embed_documents", delete_and_embed)
    if moment == "waiting":
        finish = db._rpc_finish_upload

        def finish_and_delete(document_id: str) -> bool:
            finished = finish(document_id)
            db.tables["documents"].clear()
            return finished

        monkeypatch.setattr(db, "_rpc_finish_upload", finish_and_delete)
    assert upload(client).status_code == 202
    assert db.used["documents"] == 1
    assert len(embedded) == (moment == "reading")  # Borrado antes de su turno, no se lee.


@pytest.mark.parametrize("counts", [False, True], ids=["sin leerlo", "después de leerlo"])
def test_deleting_a_document_halfway_does_not_count_if_the_ai_did_nothing(
    client: TestClient, db: FakeSupabase, ai: FakeAI, monkeypatch: pytest.MonkeyPatch, counts: bool
) -> None:
    def delete_and_fail(*_: object) -> None:
        db.tables["documents"].clear()
        raise AIError("IA saturada", counts=counts)

    monkeypatch.setattr(ai, "embed_documents", delete_and_fail)
    assert upload(client).status_code == 202
    assert db.used["documents"] == counts


def test_deleting_a_document_that_could_not_be_saved_does_not_count(
    client: TestClient, db: FakeSupabase
) -> None:
    def delete_and_fail(*_: object) -> None:
        db.tables["documents"].clear()
        raise RuntimeError("falla simulada")

    db.storage.from_ = lambda _bucket: SimpleNamespace(
        upload=delete_and_fail, remove=db._remove
    )
    assert upload(client).status_code == 502
    assert db.used["documents"] == 0


def test_deleting_the_chat_halfway_counts(
    client: TestClient, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(db, "_save_exchange", lambda _params: [])
    response = ask(client)
    assert (response.status_code, "se borró" in response.json()["detail"]) == (404, True)
    assert db.used["questions"] == 1


def test_deleting_the_chat_before_its_file_is_saved_counts(
    client: TestClient, db: FakeSupabase, ai: FakeAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload(client)
    ai.file = word(source=1)
    save = db._save_exchange

    def save_and_delete(params: dict) -> list[dict]:
        saved = save(params)
        db.tables["conversation_exchanges"].clear()
        return saved

    monkeypatch.setattr(db, "_save_exchange", save_and_delete)
    response = ask(client)
    assert (response.status_code, response.json()) == (
        404,
        {"detail": "Este chat se borró mientras se respondía la pregunta"},
    )
    assert db.used == {"questions": 1, "files": 1, "documents": 1, "readings": 0}


def test_rejected_files_do_not_count(client: TestClient, db: FakeSupabase) -> None:
    assert upload(client, b"").status_code == 422
    assert db.used["documents"] == 0
