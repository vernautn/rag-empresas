"""Buscar en los chats, y la respuesta en vivo con el servidor de verdad."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.limits import MAX_SLOW_REQUESTS
from tests.helpers import FakeAI
from tests.integracion.race import wait_until
from tests.integracion.test_restart import running
from tests.integracion.world import Company, Person, World


def search(world: World, person: Person, company: Company, text: str) -> list[dict]:
    url = f"{company.url}/conversations/search"
    response = world.client.post(url, json={"text": text}, headers=person.headers)
    assert response.status_code == 200, response.text
    return response.json()


def add_chat(world: World, person: Person, company: Company, *exchanges: tuple[str, str]) -> str:
    chat = None
    for question, answer in exchanges:
        chat = world.one(
            "select conversation_id::text from public.save_exchange(%s, %s, %s, %s, %s, '{}', '{}')",
            company.id,
            person.id,
            chat,
            question,
            answer,
        )
    return chat


def test_finds_it_however_it_is_written(world: World) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    billing = add_chat(
        world, ana, company, ("¿Quién cobra?", "Marta"), ("¿Y qué hace?", "La FACTURACIÓN\ndel mes")
    )
    percent = add_chat(world, ana, company, ("¿Cuánto es?", "Un 50% de (a_b) \"c\" 'd' \\ [e]"))

    [found] = search(world, ana, company, "facturacion")
    assert (found["id"], found["title"]) == (billing, "¿Quién cobra?")
    assert found["excerpt"] == "La FACTURACIÓN\ndel mes"
    [found] = search(world, ana, company, "¿QUIEN")
    assert (found["id"], found["excerpt"]) == (billing, None)  # Está en el nombre.
    for text in ("50%", "a_b", '"c"', "'d'", "(a", "\\", "[e]"):
        assert [f["id"] for f in search(world, ana, company, text)] == [percent], text
    for text in ("%", "_"):
        assert [f["id"] for f in search(world, ana, company, text)] == [percent], text
    for text in ("5%b", "a.b", "nada de esto", ".*"):
        assert search(world, ana, company, text) == [], text


def test_shows_only_a_piece_of_a_long_answer(world: World) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    long = "ñandú " * 200 + "el Dólar está a mil " + "árbol " * 200
    add_chat(world, ana, company, ("¿Y el cambio?", long))
    [found] = search(world, ana, company, "dolar")
    assert found["excerpt"].startswith("…ñandú ") and found["excerpt"].endswith("…")
    assert "el Dólar está a mil" in found["excerpt"]
    assert len(found["excerpt"]) <= 142


def test_searches_every_chat_and_only_their_own(world: World, client: TestClient) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company, other = world.company(ana, caro), world.company(ana)
    oldest = add_chat(world, ana, company, ("¿Dónde está la pileta?", "En el patio"))
    for number in range(105):
        add_chat(world, ana, company, (f"Pregunta {number}", "Respuesta"))
    add_chat(world, caro, company, ("¿Y la pileta?", "Es de Caro"))
    add_chat(world, ana, other, ("¿Y la pileta?", "Es de otra empresa"))

    listed = client.get(f"{company.url}/conversations", headers=ana.headers).json()
    assert oldest not in [chat["id"] for chat in listed]
    assert [f["id"] for f in search(world, ana, company, "pileta")] == [oldest]


def test_renaming_keeps_the_order_and_the_name(world: World, client: TestClient) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    old, new = (add_chat(world, ana, company, (q, "Sí")) for q in ("¿Uno?", "¿Dos?"))
    url = f"{company.url}/conversations"
    response = client.patch(f"{url}/{old}", json={"title": "Año nuevo"}, headers=ana.headers)
    assert response.status_code == 204
    listed = client.get(url, headers=ana.headers).json()
    assert [(c["id"], c["title"]) for c in listed] == [(new, "¿Dos?"), (old, "Año nuevo")]
    assert [found["id"] for found in search(world, ana, company, "ano NUEVO")] == [old]
    world.ask(ana, company, conversation_id=old)
    assert client.get(url, headers=ana.headers).json()[0]["title"] == "Año nuevo"


def test_what_someone_cannot_see_anymore_is_not_found(world: World, ai: FakeAI) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    folder = world.folder(ana, company, "Sueldos", caro)
    world.upload(ana, company, "sueldos.txt", folder)
    ai.text = "Marta cobra 987654"
    for person in (ana, caro):
        world.ask(person, company, question="¿Cuánto cobra?")
        assert len(search(world, person, company, "987654")) == 1

    body = {"name": "Sueldos", "restricted": True, "user_ids": []}
    url = f"{company.url}/folders/{folder}"
    assert world.client.put(url, json=body, headers=ana.headers).status_code == 200
    assert search(world, caro, company, "987654") == []
    assert len(search(world, caro, company, "cobra")) == 1  # La pregunta sí se muestra.
    assert len(search(world, ana, company, "987654")) == 1


def test_opening_and_cutting_many_answers(world: World, tmp_path: Path) -> None:
    """Con el servidor de verdad: nunca hay más de 4 a la vez, y todo lo que empezó cuenta."""
    ana = world.person("ana")
    company = world.company(ana)
    # Tarda un segundo y medio en contestarse: más que abrir y cortar los veinte.
    text = "Tornillo " + " ".join(f"palabra{n}" for n in range(30))
    files = {"file": ("largo.txt", text.encode())}
    ask = ("POST", f"{company.url}/questions/stream")
    body = {"question": "¿Cuánto cuesta el tornillo?"}
    saved = (
        "from public.conversation_exchanges e"
        " join public.conversations c on c.id = e.conversation_id where c.company_id = %s"
    )
    count = lambda: world.one(f"select count(*) {saved}", company.id)
    started = rejected = 0
    with running(tmp_path / "api.log", "-m", "uvicorn", "app.main:app", "--port", "0") as api:
        documents = f"{company.url}/documents"
        assert api.post(documents, files=files, headers=ana.headers).status_code == 202
        ready = lambda: api.get(documents, headers=ana.headers).json()[0]["status"] == "ready"
        assert wait_until(ready, seconds=60)
        for _ in range(20):
            with api.stream(*ask, json=body, headers=ana.headers) as response:
                if response.status_code == 429:
                    rejected += 1
                    continue
                assert "text" in json.loads(next(response.iter_lines()))
                started += 1
            # Se cortó, pero sigue trabajando.
            assert started - count() <= MAX_SLOW_REQUESTS
        assert started >= MAX_SLOW_REQUESTS and rejected > 0
        assert wait_until(lambda: count() == started, seconds=30)
        assert world.used(company, "questions") == started
        assert world.one(f"select distinct answer {saved}", company.id) == f"[IA simulada] {text}"
        # Y al terminar se liberó el lugar.
        with api.stream(*ask, json=body, headers=ana.headers) as response:
            assert "exchange" in json.loads(list(response.iter_lines())[-1])


@pytest.mark.parametrize("path", ["/questions", "/questions/stream"])
def test_both_ways_of_asking_do_the_same(world: World, path: str) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    document = world.upload(ana, company, "precios.txt")
    body = {"question": "¿Cuánto sale?", "document_ids": [document]}
    response = world.client.post(company.url + path, json=body, headers=ana.headers)
    last = json.loads(response.text.splitlines()[-1])
    exchange = last.get("exchange", last)
    assert [source["document_id"] for source in exchange["sources"]] == [document]
    assert world.used(company, "questions") == 1
