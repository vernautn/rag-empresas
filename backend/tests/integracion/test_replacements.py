"""Reemplazar un documento con la base de verdad: el cambio entero, o nada."""

import unicodedata
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from app.documents import BUCKET
from tests.helpers import FakeAI
from tests.integracion.race import Pause, held, start, wait_until
from tests.integracion.world import Company, Person, World


def send(
    world: World,
    person: Person,
    company: Company,
    name: str = "precios.txt",
    content: str = "Tornillo: $250",
    **data: str,
) -> httpx.Response:
    return world.client.post(
        f"{company.url}/documents",
        files={"file": (name, content.encode())},
        data=data,
        headers=person.headers,
    )


def listed(world: World, person: Person, company: Company) -> list[dict]:
    return world.client.get(f"{company.url}/documents", headers=person.headers).json()


def files(world: World, company: Company) -> set[str]:
    return {f["name"] for f in world.db.storage.from_(BUCKET).list(company.id)}


def test_the_new_version_takes_the_place_of_the_old_one(world: World, ai: FakeAI) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    folder = world.folder(ana, company, "Precios", caro)
    old = world.upload(caro, company, "precios.txt", folder)
    chat = world.ask(caro, company, document_ids=[old]).json()["conversation_id"]

    replaced = send(world, ana, company, "lista.txt", replaces=old)
    assert (replaced.status_code, replaced.json()["id"]) == (202, old)
    [new] = listed(world, caro, company)
    assert (new["filename"], new["status"], new["folder_id"]) == ("lista.txt", "ready", folder)
    assert (new["previous_ids"], new["can_delete"]) == ([old], True)  # Sigue siendo de Caro.
    assert files(world, company) == {f"{new['id']}.txt"}
    chunks = "select array_agg(content) from public.document_chunks where company_id = %s"
    assert world.one(chunks, company.id) == ["Tornillo: $250"]
    chosen = "select document_ids::text[] from public.conversations where id = %s"
    assert world.one(chosen, chat) == [new["id"]]
    note = (
        "select action, split_part(actor_email, '.', 1), previous_name, document_name, to_folder"
        " from public.activity where company_id = %s order by id desc limit 1"
    )
    assert world.sql.execute(note, (company.id,)).fetchone() == (
        "document_replaced",
        "ana",
        "precios.txt",
        "lista.txt",
        "Precios",
    )

    # Otra vez: la primera también lleva a la de hoy.
    assert send(world, ana, company, "final.txt", "Tornillo: $300", replaces=new["id"]).is_success
    [last] = listed(world, caro, company)
    assert last["previous_ids"] == [old, new["id"]]
    world.ask(caro, company, document_ids=[old])
    assert [f["content"] for f in ai.seen] == ["Tornillo: $300"]
    url = f"{company.url}/conversations/{chat}"
    [exchange] = world.client.get(url, headers=caro.headers).json()
    assert (exchange["outdated"], exchange["sources"]) == (["precios.txt"], [])


def test_only_one_of_two_replacements_at_once(world: World) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    old = world.upload(ana, company, "precios.txt")
    used = world.used(company, "documents")
    with ThreadPoolExecutor(2) as pool:
        with held(world.sql, "documents", 2):
            calls = start(
                pool,
                [
                    lambda name=name: send(world, ana, company, name, name, replaces=old)
                    for name in ("uno.txt", "dos.txt")
                ],
            )
        responses = [call.result() for call in calls]
    assert sorted(r.status_code for r in responses) == [202, 409]
    [document] = listed(world, ana, company)
    assert document["filename"] in ("uno.txt", "dos.txt")
    assert files(world, company) == {f"{document['id']}.txt"}
    assert world.used(company, "documents") == used + 1


@pytest.mark.parametrize("change", ["lo borran", "lo mueven"])
def test_the_old_one_changes_while_the_new_one_is_read(
    world: World, client: TestClient, ai: FakeAI, change: str
) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    folder = world.folder(ana, company, "Dirección")
    old = world.upload(ana, company, "precios.txt")
    url = f"{company.url}/documents/{old}"
    reading = Pause(ai, "embed_documents")
    with ThreadPoolExecutor(1) as pool:
        upload = pool.submit(send, world, ana, company, replaces=old)
        reading.wait_for(1)
        if change == "lo borran":
            assert client.delete(url, headers=ana.headers).status_code == 204
        else:
            body = {"folder_id": folder}
            assert client.patch(url, json=body, headers=ana.headers).status_code == 200
        reading.release()
    assert upload.result().status_code == 202

    assert listed(world, caro, company) == []
    left = listed(world, ana, company)
    assert [d["folder_id"] for d in left] == ([] if change == "lo borran" else [folder])
    assert files(world, company) == {f"{d['id']}.txt" for d in left}
    rows = "select count(*) from public.documents where company_id = %s"
    assert world.one(rows, company.id) == len(left)


def test_deleting_it_at_the_same_time_as_the_change(
    world: World, client: TestClient, ai: FakeAI
) -> None:
    """Las dos esperan la misma fila: gana una, y la otra se entera."""
    ana = world.person("ana")
    company = world.company(ana)
    old = world.upload(ana, company, "precios.txt")
    waiting = "select count(distinct pid) from pg_locks where not granted"
    reading = Pause(ai, "embed_documents")
    with ThreadPoolExecutor(2) as pool:
        upload = pool.submit(send, world, ana, company, replaces=old)
        reading.wait_for(1)
        with world.sql.transaction():
            world.sql.execute("select 1 from public.documents where id = %s for update", (old,))
            url = f"{company.url}/documents/{old}"
            delete = pool.submit(client.delete, url, headers=ana.headers)
            reading.release()
            assert wait_until(lambda: world.one(waiting) == 2)
    assert upload.result().status_code == 202

    left = listed(world, ana, company)
    assert (delete.result().status_code, len(left)) in ((204, 0), (409, 1))
    assert files(world, company) == {f"{d['id']}.txt" for d in left}
    rows = "select count(*) from public.documents where company_id = %s"
    assert world.one(rows, company.id) == len(left)
    assert world.one("select count(*) from public.files_to_delete") == 0


def test_the_same_name_written_differently(world: World) -> None:
    """En una Mac, la tilde viene separada de la letra."""
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    folder = world.folder(ana, company, "Dirección")
    world.upload(ana, company, "Dirección.txt")
    name = unicodedata.normalize("NFD", "DIRECCIÓN.TXT")
    response = send(world, caro, company, name)
    assert response.status_code == 409
    assert response.json()["duplicate"]["can_replace"] is False

    # Uno que no ve, con el mismo nombre y el mismo contenido: no se entera.
    world.upload(ana, company, "sueldos.txt", folder)
    assert send(world, caro, company, "sueldos.txt", "Contenido de sueldos.txt").status_code == 202
    found = send(world, ana, company, "otro.txt", "Contenido de sueldos.txt")
    assert found.status_code == 409


@pytest.mark.parametrize("restricted", [True, False], ids=["privada", "abierta"])
def test_what_was_answered_after_the_document_and_its_folder_are_gone(
    world: World, client: TestClient, restricted: bool
) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    folder = world.folder(ana, company, "Precios", caro)
    url = f"{company.url}/folders/{folder}"
    if not restricted:
        body = {"name": "Precios", "restricted": False, "user_ids": []}
        assert client.put(url, json=body, headers=ana.headers).status_code == 200
    document = world.upload(ana, company, "precios.txt", folder)
    chats = {
        person.id: world.ask(person, company).json()["conversation_id"] for person in (ana, caro)
    }

    def hidden(person: Person) -> bool:
        chat = f"{company.url}/conversations/{chats[person.id]}"
        [exchange] = client.get(chat, headers=person.headers).json()
        assert bool(exchange["answer"]) is not exchange["hidden"]
        return exchange["hidden"]

    path = f"{company.url}/documents/{document}"
    assert client.delete(path, headers=ana.headers).status_code == 204
    assert (hidden(ana), hidden(caro)) == (False, False)  # Caro ve esa carpeta.
    assert client.delete(url, headers=ana.headers).status_code == 204
    # Ya no se sabe quiénes la veían: de una privada, queda para quienes administran.
    assert (hidden(ana), hidden(caro)) == (False, restricted)
