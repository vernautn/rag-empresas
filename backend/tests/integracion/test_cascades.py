from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from storage3.exceptions import StorageApiError

from app.documents import BUCKET
from tests.helpers import FakeAI
from tests.integracion.world import WORD, World, answer


def test_deleting_a_document_takes_its_text_and_its_file(
    world: World, client: TestClient, ai: FakeAI
) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    kept = world.upload(ana, company, "horarios.txt")
    document = world.upload(ana, company, "precios.txt")
    chat = world.ask(ana, company, document_ids=[document]).json()
    assert [source["document_id"] for source in chat["sources"]] == [document]
    path = world.one("select storage_path from public.documents where id = %s", document)
    chunks = "select count(*) from public.document_chunks where document_id = %s"
    assert world.one(chunks, document) == 1

    url = f"{company.url}/documents/{document}"
    assert client.delete(url, headers=ana.headers).status_code == 204

    assert world.one(chunks, document) == 0
    assert world.one("select count(*) from storage.objects where name = %s", path) == 0
    with pytest.raises(StorageApiError):
        world.db.storage.from_(BUCKET).download(path)
    # El chat sigue, pero ya no muestra ese texto ni lo vuelve a usar.
    url = f"{company.url}/conversations/{chat['conversation_id']}"
    [exchange] = client.get(url, headers=ana.headers).json()
    assert (exchange["answer"], exchange["sources"]) == (chat["answer"], [])
    world.ask(ana, company)
    assert [fragment["document_id"] for fragment in ai.seen] == [kept]


def test_removing_someone_cuts_the_access_to_the_company_and_its_chats(
    world: World, client: TestClient, ai: FakeAI
) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    folder = world.folder(ana, company, "Privada", caro)
    document = world.upload(caro, company, "sueldos.txt", folder)
    ai.file = WORD
    exchange = world.ask(caro, company).json()
    chat = f"/conversations/{exchange['conversation_id']}"
    requests = [
        ("GET", "/documents"),
        ("GET", "/folders"),
        ("GET", "/people"),
        ("GET", "/conversations"),
        ("GET", chat),
        ("GET", f"{chat}/files/{exchange['id']}"),
        ("GET", f"{chat}/files/{exchange['id']}/preview"),
        ("DELETE", chat),
        ("DELETE", f"/documents/{document}"),
    ]
    for method, path in requests:
        if method == "GET":
            assert client.get(company.url + path, headers=caro.headers).status_code == 200, path

    url = f"{company.url}/members/{caro.id}"
    assert client.delete(url, headers=ana.headers).status_code == 204

    missing = str(uuid4())
    assert client.get("/companies", headers=caro.headers).json() == []
    for method, path in requests:
        removed, never_existed = (
            answer(client.request(method, f"/companies/{id}{path}", headers=caro.headers), id)
            for id in (company.id, missing)
        )
        assert removed == never_existed, path
        assert removed[0] == 404
    ai.seen = []
    assert world.ask(caro, company).status_code == 404
    assert ai.seen == []

    # Si vuelve a entrar, la carpeta privada no vuelve con ella.
    world.join(company, caro)
    assert client.get(f"{company.url}/folders", headers=caro.headers).json() == []
    assert client.get(f"{company.url}/documents", headers=caro.headers).json() == []
