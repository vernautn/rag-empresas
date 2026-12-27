"""Reemplazar un documento por una versión nueva, y avisar cuando se sube uno repetido."""

import pytest
from fastapi.testclient import TestClient

from app import documents
from app.ai import AIError
from app.files import Block, WordContent
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, USER_B
from tests.helpers import FakeAI, FakeSupabase, make_member

URL = f"/companies/{COMPANY_A}"
OLD, NEW = b"Tornillo: $100", b"Tornillo: $250"


def upload(client: TestClient, name: str, content: bytes, headers: dict = AUTH_A, **data: str):
    files = {"file": (name, content)}
    return client.post(f"{URL}/documents", files=files, data=data, headers=headers)


def listed(client: TestClient, headers: dict = AUTH_A) -> list[dict]:
    return client.get(f"{URL}/documents", headers=headers).json()


def ask(client: TestClient, question: str, chat: str | None = None, **body: object) -> dict:
    body |= {"question": question, "conversation_id": chat}
    response = client.post(f"{URL}/questions", json=body, headers=AUTH_A)
    assert response.status_code == 200
    return response.json()


def reopen(client: TestClient, chat: str, headers: dict = AUTH_A) -> list[dict]:
    return client.get(f"{URL}/conversations/{chat}", headers=headers).json()


@pytest.fixture
def prices(client: TestClient) -> str:
    return upload(client, "precios.txt", OLD).json()["id"]


@pytest.fixture
def member(db: FakeSupabase) -> dict:
    """B está en la empresa, sin administrarla."""
    db.tables["company_members"].append(make_member(COMPANY_A, USER_B, "A", "member"))
    return AUTH_B


@pytest.fixture
def paused(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Los documentos quedan subidos sin leer. Cada uno se lee con `read`."""
    waiting = []

    async def wait(*arguments: object) -> None:
        waiting.append(arguments)

    monkeypatch.setattr(documents, "_process_in_turn", wait)
    return waiting


def read(waiting: list[tuple]) -> None:
    documents.process_document(*waiting.pop(0))


# Repetidos


def test_same_name_asks_before_uploading(
    client: TestClient, db: FakeSupabase, prices: str
) -> None:
    files, used = dict(db.files), dict(db.used)
    response = upload(client, "PRECIOS.txt", NEW)
    assert response.status_code == 409
    assert response.json() == {
        "detail": "Ya hay un documento que se llama «precios.txt»",
        "duplicate": {
            "document_id": prices,
            "filename": "precios.txt",
            "folder_name": None,
            "same_content": False,
            "can_replace": True,
        },
    }
    assert (db.files, db.used, len(listed(client))) == (files, used, 1)

    kept = upload(client, "precios.txt", NEW, keep_both="true")
    assert kept.status_code == 202
    assert len(listed(client)) == 2


@pytest.mark.parametrize("decision", [{}, {"keep_both": "true"}, {"replaces": "yes"}])
def test_same_content_is_never_uploaded_twice(
    client: TestClient, db: FakeSupabase, ai: FakeAI, prices: str, decision: dict
) -> None:
    if "replaces" in decision:
        decision = {"replaces": prices}
    ai.error = AssertionError("no tiene que usar la IA")
    used = dict(db.used)
    response = upload(client, "otro nombre.txt", OLD, **decision)
    assert response.status_code == 409
    assert response.json()["duplicate"]["same_content"] is True
    assert "ya está subido como «precios.txt»" in response.json()["detail"]
    assert (db.used, len(listed(client))) == (used, 1)


def test_one_that_failed_can_be_uploaded_again(client: TestClient, ai: FakeAI) -> None:
    ai.error = AIError("La IA está saturada")
    failed = upload(client, "precios.txt", OLD).json()["id"]
    ai.error = None
    # Con el mismo nombre, ofrece reemplazarlo.
    duplicate = upload(client, "precios.txt", OLD).json()["duplicate"]
    assert (duplicate["document_id"], duplicate["same_content"]) == (failed, False)
    assert upload(client, "precios.txt", OLD, replaces=failed).status_code == 202
    [document] = listed(client)
    assert (document["status"], document["replacement"]) == ("ready", None)


def test_says_nothing_about_folders_the_person_does_not_see(
    client: TestClient, member: dict
) -> None:
    data = {"name": "Dirección", "restricted": True, "user_ids": []}
    folder = client.post(f"{URL}/folders", json=data, headers=AUTH_A).json()["id"]
    hidden = upload(client, "sueldos.txt", OLD, folder_id=folder).json()["id"]
    # Ni por el nombre, ni por el contenido, ni probando su identificador.
    assert upload(client, "sueldos.txt", OLD, member).status_code == 202
    assert upload(client, "otro.txt", NEW, member, replaces=hidden).status_code == 404
    assert [d["filename"] for d in listed(client, member)] == ["sueldos.txt"]
    # Quien sí la ve se entera de los dos.
    assert upload(client, "sueldos.txt", OLD).status_code == 409


def test_someone_elses_can_be_kept_but_not_replaced(
    client: TestClient, member: dict, prices: str
) -> None:
    response = upload(client, "precios.txt", NEW, member)
    assert response.json()["duplicate"]["can_replace"] is False
    assert upload(client, "precios.txt", NEW, member, replaces=prices).status_code == 403
    assert client.delete(f"{URL}/documents/{prices}/replacement", headers=member).status_code == 403
    assert upload(client, "precios.txt", NEW, member, keep_both="true").status_code == 202


# El cambio


def test_the_old_one_answers_until_the_new_one_is_ready(
    client: TestClient, db: FakeSupabase, ai: FakeAI, prices: str, paused: list[tuple]
) -> None:
    chat = ask(client, "¿Cuánto sale?", document_ids=[prices])["conversation_id"]
    answer = upload(client, "precios nuevos.txt", NEW, replaces=prices)
    assert answer.status_code == 202
    new = {"filename": "precios nuevos.txt", "status": "pending", "error_message": None}
    [document] = listed(client)
    assert document == answer.json()
    assert (document["id"], document["status"]) == (prices, "ready")
    assert document["replacement"] == new
    ask(client, "¿Cuánto sale?")
    assert [f["content"] for f in ai.seen] == [OLD.decode()]

    read(paused)
    [document] = listed(client)
    assert (document["filename"], document["status"]) == ("precios nuevos.txt", "ready")
    assert (document["replacement"], document["previous_ids"]) == (None, [prices])
    ask(client, "¿Cuánto sale?")
    assert [f["content"] for f in ai.seen] == [NEW.decode()]
    # No queda nada de la vieja, y el chat que la tenía elegida pasó a la nueva.
    assert list(db.files.values()) == [NEW]
    assert db.tables["files_to_delete"] == []
    first = db.tables["conversations"][0]
    assert (first["id"], first["document_ids"]) == (chat, [document["id"]])
    # Una pantalla que todavía tiene la lista de antes manda el identificador viejo.
    ask(client, "¿Cuánto sale?", document_ids=[prices])
    assert [f["content"] for f in ai.seen] == [NEW.decode()]


@pytest.mark.parametrize("failure", ["archivo", "IA", "guardado", "cambio"])
def test_a_failure_leaves_the_old_one(
    client: TestClient, db: FakeSupabase, ai: FakeAI, prices: str, failure: str
) -> None:
    content = NEW
    if failure == "archivo":
        content = b" \n "
    elif failure == "IA":
        ai.error = AIError("La IA está saturada")
    else:
        db.failures.add(
            ("document_chunks", "insert") if failure == "guardado" else ("documents", "swap")
        )
    assert upload(client, "nuevo.txt", content, replaces=prices).status_code == 202
    ai.error = None
    db.failures.clear()

    [document] = listed(client)
    assert (document["id"], document["filename"]) == (prices, "precios.txt")
    assert document["status"] == "ready"
    assert document["replacement"]["status"] == "failed"
    assert document["replacement"]["error_message"]
    ask(client, "¿Cuánto sale?")
    assert [f["content"] for f in ai.seen] == [OLD.decode()]

    if failure == "IA":  # Reintentar descarta el que falló.
        assert upload(client, "nuevo.txt", NEW, replaces=prices).status_code == 202
        assert listed(client)[0]["filename"] == "nuevo.txt"
    else:
        path = f"{URL}/documents/{prices}/replacement"
        assert client.delete(path, headers=AUTH_A).status_code == 204
        assert listed(client)[0]["replacement"] is None
    assert len(db.files) == len(db.tables["documents"]) == 1


def test_losing_the_confirmation_of_the_change_does_not_lose_the_document(
    client: TestClient, db: FakeSupabase, prices: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    change = db._rpc_finish_reading

    def lost(**document: object) -> None:
        change(**document)
        raise ConnectionError("se cortó justo al contestar")

    monkeypatch.setattr(db, "_rpc_finish_reading", lost)
    upload(client, "nuevo.txt", NEW, replaces=prices)
    [document] = listed(client)
    assert (document["filename"], document["status"]) == ("nuevo.txt", "ready")
    assert [c["content"] for c in db.tables["document_chunks"]] == [NEW.decode()]


def test_two_replacements_at_once(
    client: TestClient, db: FakeSupabase, prices: str, paused: list[tuple]
) -> None:
    upload(client, "uno.txt", NEW, replaces=prices)
    used = dict(db.used)
    second = upload(client, "dos.txt", b"Tornillo: $300", replaces=prices)
    assert (second.status_code, "Ya se está reemplazando" in second.json()["detail"]) == (409, True)
    assert db.used == used
    # Una que se está leyendo no se descarta.
    client.delete(f"{URL}/documents/{prices}/replacement", headers=AUTH_A)
    assert listed(client)[0]["replacement"]["filename"] == "uno.txt"
    read(paused)
    assert [d["filename"] for d in listed(client)] == ["uno.txt"]


def test_deleting_it_meanwhile_cancels_the_replacement(
    client: TestClient, db: FakeSupabase, prices: str, paused: list[tuple]
) -> None:
    upload(client, "nuevo.txt", NEW, replaces=prices)
    assert client.delete(f"{URL}/documents/{prices}", headers=AUTH_A).status_code == 204
    read(paused)
    assert (listed(client), db.files) == ([], {})
    assert (db.tables["documents"], db.tables["document_chunks"]) == ([], [])


def test_moving_it_meanwhile_moves_the_new_one(
    client: TestClient, member: dict, prices: str, paused: list[tuple]
) -> None:
    upload(client, "nuevo.txt", NEW, replaces=prices)
    data = {"name": "Dirección", "restricted": True, "user_ids": []}
    folder = client.post(f"{URL}/folders", json=data, headers=AUTH_A).json()["id"]
    url = f"{URL}/documents/{prices}"
    assert client.patch(url, json={"folder_id": folder}, headers=AUTH_A).status_code == 200
    read(paused)
    assert [(d["filename"], d["folder_id"]) for d in listed(client)] == [("nuevo.txt", folder)]
    assert listed(client, member) == []


def test_the_old_file_is_deleted_later_if_it_fails(
    client: TestClient, db: FakeSupabase, prices: str
) -> None:
    db.failures.add(("storage", "remove"))
    upload(client, "nuevo.txt", NEW, replaces=prices)
    assert listed(client)[0]["filename"] == "nuevo.txt"
    assert len(db.files) == 2
    db.failures.clear()
    documents.delete_leftover_files(db)
    assert (list(db.files.values()), db.tables["files_to_delete"]) == ([NEW], [])


def test_replacing_someone_elses_keeps_the_owner(
    client: TestClient, member: dict
) -> None:
    mine = upload(client, "b.txt", OLD, member).json()["id"]
    upload(client, "b.txt", NEW, AUTH_A, replaces=mine)  # Lo reemplaza quien administra.
    assert listed(client, member)[0]["can_delete"] is True


# Lo que ya se había respondido


def test_old_answers_say_so_and_the_ai_forgets_them(
    client: TestClient, ai: FakeAI, prices: str
) -> None:
    upload(client, "horarios.txt", b"Abre a las 8")
    ai.text, ai.sources = "Abre a las 8", [2]
    chat = ask(client, "¿Cuándo abre?")["conversation_id"]
    ai.text, ai.sources = "Sale $100", [1]
    assert ask(client, "¿Cuánto sale?", chat)["outdated"] == []
    # Repite el dato sin citarlo: igual salió de esa lista.
    ai.text, ai.sources = "Salen $100 los dos", []
    ask(client, "¿Y el doble?", chat)

    upload(client, "precios.txt", NEW, replaces=prices)
    shown = reopen(client, chat)
    assert [e["outdated"] for e in shown] == [[], ["precios.txt"], ["precios.txt"]]
    assert [e["answer"] for e in shown] == ["Abre a las 8", "Sale $100", "Salen $100 los dos"]

    ai.text, ai.sources, ai.seen = "Sale $250", [1], []
    now = ask(client, "¿Y ahora?", chat)
    assert (now["answer"], now["outdated"]) == ("Sale $250", [])
    assert [e["question"] for e in ai.history] == ["¿Cuándo abre?", "¿Cuánto sale?", "¿Y el doble?"]
    assert "$100" not in str([ai.history, ai.seen, ai.answered, ai.embedded])
    assert reopen(client, chat)[-1]["outdated"] == []


def test_a_question_that_stands_alone_brings_nothing_from_before(
    client: TestClient, ai: FakeAI, prices: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si no, reemplazar un documento marcaría todo lo que se preguntó después en ese chat."""
    chat = ask(client, "¿Cuánto sale?")["conversation_id"]
    monkeypatch.setattr(ai, "complete_question", lambda question, _history: question.lower())
    ai.sources = []
    ask(client, "¿Quién limpia?", chat)
    upload(client, "precios.txt", NEW, replaces=prices)
    assert [e["outdated"] for e in reopen(client, chat)] == [["precios.txt"], []]


def test_replacing_it_while_the_ai_answers(
    client: TestClient, ai: FakeAI, prices: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = ai.answer

    def answer(*arguments: object):
        monkeypatch.setattr(ai, "answer", original)
        upload(client, "nuevos.txt", NEW, replaces=prices)
        return original(*arguments)

    monkeypatch.setattr(ai, "answer", answer)
    exchange = ask(client, "¿Cuánto sale?")
    assert exchange["outdated"] == ["precios.txt"]
    assert reopen(client, exchange["conversation_id"])[0]["outdated"] == ["precios.txt"]


def test_a_file_names_what_it_could_not_read(
    client: TestClient, ai: FakeAI, monkeypatch: pytest.MonkeyPatch, prices: str
) -> None:
    """El aviso de "no pude leer completos" también sale de esos documentos."""
    from app import file_requests

    long = upload(client, "largo.txt", b"Un texto largo. " * 40).json()["id"]
    monkeypatch.setattr(file_requests, "MAX_CHARS", 100)
    ai.file = WordContent(
        title="Precios",
        summary="Listo",
        blocks=[Block(type="paragraph", text="$100", table=[], sources=[1])],
    )
    exchange = ask(client, "Armame un Word")
    assert "largo.txt" in exchange["answer"]
    upload(client, "largo.txt", b"Otro texto", replaces=long)
    assert reopen(client, exchange["conversation_id"])[0]["outdated"] == ["largo.txt"]


def test_deleting_the_document_does_not_uncover_the_answer(
    client: TestClient, ai: FakeAI, member: dict
) -> None:
    data = {"name": "Dirección", "restricted": True, "user_ids": [USER_B]}
    folder = client.post(f"{URL}/folders", json=data, headers=AUTH_A).json()["id"]
    document = upload(client, "sueldos.txt", OLD, folder_id=folder).json()["id"]
    body = {"question": "¿Cuánto cobra?"}
    chat = client.post(f"{URL}/questions", json=body, headers=member).json()["conversation_id"]

    client.delete(f"{URL}/documents/{document}", headers=AUTH_A)
    assert reopen(client, chat, member)[0]["hidden"] is False
    client.put(f"{URL}/folders/{folder}", json=data | {"user_ids": []}, headers=AUTH_A)
    [exchange] = reopen(client, chat, member)
    assert (exchange["hidden"], exchange["answer"], exchange["outdated"]) == (True, "", [])
