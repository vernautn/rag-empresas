"""Leer documentos enteros, con la base de verdad."""

import json

import httpx
import psycopg
import pytest

from tests.helpers import FakeAI
from tests.integracion.world import Company, Person, World


def read(world: World, person: Person, company: Company, *documents: str) -> httpx.Response:
    body = {"documents": [{"document_id": id} for id in documents]}
    url = f"{company.url}/readings/stream"
    return world.client.post(url, json=body, headers=person.headers)


def upload(world: World, person: Person, company: Company, name: str, text: str) -> str:
    response = world.client.post(
        f"{company.url}/documents",
        files={"file": (name, text.encode())},
        headers=person.headers,
    )
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_the_ai_gets_every_word_in_order(world: World, ai: FakeAI) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    # Más de mil fragmentos: una consulta común trae hasta mil filas.
    words = [f"palabra{n}ñ" for n in range(30_000)]
    long = upload(world, ana, company, "largo.txt", " ".join(words))
    chunks = "select count(*) from public.document_chunks where document_id = %s"
    assert world.one(chunks, long) > 400
    response = read(world, ana, company, long)
    assert (response.status_code, ai.seen) == (413, [])  # Entero no entra.

    words = words[:25_000]
    fits = upload(world, ana, company, "entra.txt", " ".join(words))
    assert read(world, ana, company, fits).status_code == 200
    assert " ".join(f["content"] for f in ai.seen).split() == words
    assert world.used(company, "readings") == 1


def test_what_is_not_theirs_is_not_read(world: World, ai: FakeAI) -> None:
    ana, caro, eva = (world.person(name) for name in ("ana", "caro", "eva"))
    company, other = world.company(ana, caro), world.company(eva)
    private = world.upload(ana, company, "sueldos.txt", world.folder(ana, company, "Privada"))
    shared = world.upload(ana, company, "precios.txt")
    foreign = world.upload(eva, other, "ajeno.txt")
    for documents in ((private,), (foreign,), (shared, private), (shared, foreign)):
        assert read(world, caro, company, *documents).status_code == 404
    assert read(world, caro, other, foreign).status_code == 404
    assert (ai.seen, world.used(company, "readings"), world.used(other, "readings")) == ([], 0, 0)
    assert read(world, ana, company, private).status_code == 200


def test_reads_todays_version(world: World, ai: FakeAI) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    old = upload(world, ana, company, "precios.txt", "El tornillo sale 100")
    response = world.client.post(
        f"{company.url}/documents",
        files={"file": ("precios.txt", b"El tornillo sale 150")},
        data={"replaces": old},
        headers=ana.headers,
    )
    assert response.status_code == 202, response.text
    assert read(world, ana, company, old).status_code == 200
    assert [f["content"] for f in ai.seen] == ["El tornillo sale 150"]


@pytest.mark.parametrize(("used", "allowed"), [(8, True), (9, False), (10, False)])
def test_two_at_once_or_none(world: World, used: int, allowed: bool) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    world.limit(company, "readings", quota=10, used=used)
    row = "select allowed::text || ' ' || remaining from public.use_quota(%s, 'readings', 2)"
    assert world.one(row, company.id) == f"{str(allowed).lower()} {10 - used}"
    assert world.used(company, "readings") == (10 if allowed else used)
    world.sql.execute("select public.refund_quota(%s, 'readings', 2)", (company.id,))
    assert world.used(company, "readings") == (8 if allowed else used - 2)
    # Con una cantidad negativa se podría sumar cupo.
    with pytest.raises(psycopg.errors.RaiseException):
        world.sql.execute("select public.use_quota(%s, 'readings', -5)", (company.id,))


def test_the_answer_is_hidden_with_the_folder(world: World) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    folder = world.folder(ana, company, "Sueldos", caro)
    document = world.upload(ana, company, "sueldos.txt", folder)
    exchange = json.loads(read(world, caro, company, document).text.splitlines()[-1])["exchange"]
    url = f"{company.url}/conversations/{exchange['conversation_id']}"
    body = {"name": "Sueldos", "restricted": True, "user_ids": []}
    folder_url = f"{company.url}/folders/{folder}"
    assert world.client.put(folder_url, json=body, headers=ana.headers).status_code == 200
    [seen] = world.client.get(url, headers=caro.headers).json()
    assert (seen["hidden"], seen["answer"], seen["sources"]) == (True, "", [])
