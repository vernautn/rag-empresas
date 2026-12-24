from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.integracion.race import held, start
from tests.integracion.world import Company, Person, World, answer


@pytest.fixture
def ana(world: World) -> Person:
    return world.person("ana")


@pytest.fixture
def company(world: World, ana: Person) -> Company:
    return world.company(ana)


def invite(client: TestClient, company: Company, admin: Person, email: str) -> str:
    url = f"{company.url}/invitations"
    response = client.post(url, json={"email": email}, headers=admin.headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def received(client: TestClient, person: Person) -> list[str]:
    return [i["id"] for i in client.get("/invitations", headers=person.headers).json()]


def companies(client: TestClient, person: Person) -> list[dict]:
    return client.get("/companies", headers=person.headers).json()


def test_only_that_email_can_use_it(
    world: World, client: TestClient, ana: Person, company: Company
) -> None:
    caro, dani = world.person("caro"), world.person("dani")
    invitation = invite(client, company, ana, caro.email.upper())  # Da igual cómo se escriba.

    # Ni otra persona ni quien la mandó.
    for person in (dani, ana):
        before = companies(client, person)
        assert received(client, person) == []
        for method, path in (("POST", "/invitations/{}/accept"), ("DELETE", "/invitations/{}")):
            foreign, missing = (
                answer(client.request(method, path.format(id), headers=person.headers), id)
                for id in (invitation, str(uuid4()))
            )
            assert foreign == missing
        assert companies(client, person) == before

    assert received(client, caro) == [invitation]
    accepted = client.post(f"/invitations/{invitation}/accept", headers=caro.headers)
    assert accepted.status_code == 200
    assert companies(client, caro) == [{"id": company.id, "name": world.tag, "is_admin": False}]


def test_accepting_many_times_at_once_enters_once(
    world: World, client: TestClient, sql: psycopg.Connection, ana: Person, company: Company
) -> None:
    caro = world.person("caro")
    invitation = invite(client, company, ana, caro.email)

    def accept():
        return client.post(f"/invitations/{invitation}/accept", headers=caro.headers)

    with ThreadPoolExecutor(10) as pool, held(sql, "company_invitations", 10):
        futures = start(pool, [accept] * 10)
    assert Counter(future.result().status_code for future in futures) == {200: 1, 404: 9}

    people = client.get(f"{company.url}/people", headers=ana.headers).json()
    assert Counter(p["email"] for p in people["members"]) == {ana.email: 1, caro.email: 1}
    assert people["invitations"] == []


def test_a_cancelled_invitation_is_useless(
    world: World, client: TestClient, ana: Person, company: Company
) -> None:
    caro = world.person("caro")
    invitation = invite(client, company, ana, caro.email)
    cancelled = client.delete(f"{company.url}/invitations/{invitation}", headers=ana.headers)
    assert cancelled.status_code == 204

    assert received(client, caro) == []
    assert client.post(f"/invitations/{invitation}/accept", headers=caro.headers).status_code == 404
    assert companies(client, caro) == []
    assert client.get(f"{company.url}/documents", headers=caro.headers).status_code == 404
