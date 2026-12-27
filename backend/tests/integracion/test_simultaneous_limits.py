from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.ai import AIError
from tests.helpers import FakeAI
from tests.integracion.race import Pause, held, start, wait_until
from tests.integracion.world import WORD, Company, Person, World

TEN = 10


def calls(
    world: World,
    client: TestClient,
    company: Company,
    people: list[Person],
    kind: str,
    document: str | None = None,
) -> list[Callable[[], httpx.Response]]:
    """Diez pedidos repartidos: cada persona puede tener hasta cuatro lentos a la vez."""

    def call(number: int):
        person = people[number % len(people)]
        if kind == "readings":
            body = {"documents": [{"document_id": document}]}
            url = f"{company.url}/readings/stream"
            return lambda: client.post(url, json=body, headers=person.headers)
        if kind != "documents":
            return lambda: world.ask(person, company)
        file = {"file": (f"{number}.txt", b"hola")}
        return lambda: client.post(
            f"{company.url}/documents", files=file, headers=person.headers
        )

    return [call(number) for number in range(TEN)]


@pytest.mark.parametrize("fails", [False, True], ids=["ok", "falla"])
@pytest.mark.parametrize("kind", ["questions", "files", "documents", "readings"])
def test_ten_requests_for_three_places(
    world: World, client: TestClient, sql: psycopg.Connection, ai: FakeAI, kind: str, fails: bool
) -> None:
    people = [world.person(name) for name in ("ana", "beto", "caro")]
    company = world.company(*people)
    document = None
    if kind in ("files", "readings"):
        document = world.upload(people[0], company, "precios.txt")
    if kind == "files":
        ai.file = WORD
    # Con algo usado antes: devolver dos veces no puede quedar tapado por el cero.
    used = 5 if fails else 0
    world.limit(company, kind, quota=used + 3, used=used)

    step = {
        "questions": "embed_query",
        "files": "build_file",
        "documents": "embed_documents",
        "readings": "summarize",
    }[kind]
    working = Pause(ai, step, AIError("IA saturada", temporary=True) if fails else None)
    requests = calls(world, client, company, people, kind, document)
    with ThreadPoolExecutor(TEN) as pool:
        if kind == "files":  # Antes de armar el archivo, cada uno pasa por la pregunta.
            answering = Pause(ai, "answer")
            futures = start(pool, requests)
            answering.wait_for(TEN)
            with held(sql, "company_usage", TEN):
                answering.release()
        else:
            with held(sql, "company_usage", TEN):
                futures = start(pool, requests)
        # Los que entraron recién siguen cuando ya se rechazó al resto: si no, lo que devuelve uno
        # podría aprovecharlo otro.
        wait_until(lambda: sum(future.done() for future in futures) == TEN - 3)
        working.release()
    statuses = Counter(future.result().status_code for future in futures)

    # Un documento se acepta y se lee después: si la IA falla, se ve en su estado.
    accepted = 202 if kind == "documents" else 503 if fails else 200
    assert statuses == {accepted: 3, 429: 7}
    assert world.used(company, kind) == (used if fails else 3)
    if kind == "files":  # Las siete que pidieron un archivo de más ya habían usado la IA.
        assert world.used(company, "questions") == (7 if fails else TEN)
    if kind == "documents":
        query = "select status, count(*) from public.documents where company_id = %s group by 1"
        stored = sql.execute(query, (company.id,)).fetchall()
        assert stored == [("failed" if fails else "ready", 3)]


def test_ten_failures_at_once_give_back_ten(
    world: World, client: TestClient, sql: psycopg.Connection, ai: FakeAI
) -> None:
    people = [world.person(name) for name in ("ana", "beto", "caro")]
    company, other = world.company(*people), world.company(world.person("eva"))
    world.limit(company, "questions", quota=100, used=5)
    world.use(other, "questions", 5)
    working = Pause(ai, "embed_query", AIError("IA saturada", temporary=True))

    with ThreadPoolExecutor(TEN) as pool:
        futures = start(pool, calls(world, client, company, people, "questions"))
        working.wait_for(TEN)
        assert world.used(company, "questions") == 5 + TEN
        with held(sql, "company_usage", TEN):
            working.release()

    assert {future.result().status_code for future in futures} == {503}
    assert world.used(company, "questions") == 5
    assert world.used(other, "questions") == 5  # Lo que se devuelve es de una sola empresa.


def test_ten_companies_at_once_stop_at_five(
    world: World, client: TestClient, sql: psycopg.Connection
) -> None:
    ana = world.person("ana")
    for _ in range(3):
        world.company(ana)

    def create():
        return client.post("/companies", json={"name": world.tag}, headers=ana.headers)

    with ThreadPoolExecutor(TEN) as pool, held(sql, "company_members", TEN):
        futures = start(pool, [create] * TEN)
    statuses = Counter(future.result().status_code for future in futures)

    assert statuses == {201: 2, 409: 8}
    assert len(client.get("/companies", headers=ana.headers).json()) == 5
    assert create().status_code == 409  # Tampoco de a una.
    # El rechazo no deja una empresa suelta, sin nadie que la administre.
    assert world.one("select count(*) from public.companies where name = %s", world.tag) == 5
