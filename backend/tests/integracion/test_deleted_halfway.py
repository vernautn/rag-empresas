"""Lo que se borra mientras la IA trabaja cuenta igual, si la IA ya contestó."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.ai import AIError
from tests.helpers import FakeAI, make_image
from tests.integracion.race import Pause
from tests.integracion.world import WORD, World


def test_the_chat_is_deleted_between_the_answer_and_its_file(
    world: World, client: TestClient, ai: FakeAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    world.upload(ana, company, "precios.txt")
    chat = world.ask(ana, company).json()["conversation_id"]
    ai.file = WORD
    table = world.db.table
    answers = "select count(*) from public.conversation_exchanges where conversation_id = %s"
    saved = []

    def delete_first(name: str) -> object:
        if name == "exchange_files":
            saved.append(world.one(answers, chat))
            url = f"{company.url}/conversations/{chat}"
            assert client.delete(url, headers=ana.headers).status_code == 204
        return table(name)

    monkeypatch.setattr(world.db, "table", delete_first)
    response = world.ask(ana, company, conversation_id=chat)

    assert saved == [2]  # La respuesta ya estaba guardada.
    assert (response.status_code, response.json()) == (
        404,
        {"detail": "Este chat se borró mientras se respondía la pregunta"},
    )
    assert world.used(company, "questions") == 2
    assert world.used(company, "files") == 1
    assert world.one(answers, chat) == 0


@pytest.mark.parametrize(
    ("name", "content", "counts"),
    [("a.png", make_image(), True), ("a.txt", b"hola", False)],
    ids=["leyó la imagen", "no contestó nada"],
)
def test_the_document_is_deleted_and_then_the_ai_fails(
    world: World, client: TestClient, ai: FakeAI, name: str, content: bytes, counts: bool
) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    world.use(company, "documents", 5)
    reading = Pause(ai, "embed_documents", AIError("IA saturada", temporary=True))
    url, file = f"{company.url}/documents", {"file": (name, content)}

    with ThreadPoolExecutor(1) as pool:
        upload = pool.submit(client.post, url, files=file, headers=ana.headers)
        reading.wait_for(1)
        [document] = client.get(url, headers=ana.headers).json()
        deleted = client.delete(f"{url}/{document['id']}", headers=ana.headers)
        assert deleted.status_code == 204
        reading.release()

    assert upload.result().status_code == 202
    assert client.get(url, headers=ana.headers).json() == []
    assert world.used(company, "documents") == 5 + counts
