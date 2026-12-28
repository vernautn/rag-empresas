"""Varios administradores: se da y se saca el rol, y la empresa nunca se queda sin ninguno."""

from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from supabase import AuthError

from tests.integracion.race import held, start
from tests.integracion.world import Company, Person, World, connect

NO_ADMIN = "se quedaría sin administrador"


@pytest.fixture
def ana(world: World) -> Person:
    return world.person("ana")


@pytest.fixture
def caro(world: World) -> Person:
    return world.person("caro")


@pytest.fixture
def company(world: World, ana: Person, caro: Person) -> Company:
    return world.company(ana, caro)


def change(
    client: TestClient, by: Person, company: Company, person: Person, role: str | None
) -> httpx.Response:
    """Sin rol, sacarla de la empresa."""
    url = f"{company.url}/members/{person.id}"
    if role is None:
        return client.delete(url, headers=by.headers)
    return client.patch(url, json={"role": role}, headers=by.headers)


def roles(world: World, company: Company) -> dict[str, str]:
    query = "select user_id::text, role from public.company_members where company_id = %s"
    return dict(world.sql.execute(query, (company.id,)).fetchall())


def last_actions(world: World, company: Company, count: int) -> list[tuple]:
    query = (
        "select action, actor_email, person_email from public.activity"
        " where company_id = %s order by id desc limit %s"
    )
    return world.sql.execute(query, (company.id, count)).fetchall()[::-1]


def names(client: TestClient, person: Person, company: Company, what: str) -> set[str]:
    rows = client.get(f"{company.url}/{what}", headers=person.headers).json()
    return {row["filename" if what == "documents" else "name"] for row in rows}


def test_the_role_can_be_given_and_taken(
    world: World, client: TestClient, ana: Person, caro: Person, company: Company
) -> None:
    world.upload(ana, company, "sueldos.txt", world.folder(ana, company, "Privada"))
    assert names(client, caro, company, "documents") == set()

    for _ in range(2):  # La segunda vez no cambia nada, y no se anota.
        assert change(client, ana, company, caro, "admin").status_code == 204
    assert names(client, caro, company, "documents") == {"sueldos.txt"}
    assert client.get("/companies", headers=caro.headers).json()[0]["is_admin"] is True

    # Con la misma sesión, en el pedido siguiente ya no puede.
    assert change(client, caro, company, ana, "member").status_code == 204
    assert client.get(f"{company.url}/usage", headers=ana.headers).status_code == 403
    assert names(client, ana, company, "documents") == set()
    assert names(client, ana, company, "folders") == set()
    assert change(client, ana, company, caro, "member").status_code == 403

    assert change(client, caro, company, ana, None).status_code == 204
    assert client.get(f"{company.url}/usage", headers=ana.headers).status_code == 404
    assert last_actions(world, company, 3) == [
        ("admin_granted", ana.email, caro.email),
        ("admin_revoked", caro.email, ana.email),
        ("member_removed", caro.email, ana.email),
    ]


def test_the_folders_someone_had_are_kept_when_the_role_is_taken(
    world: World, client: TestClient, ana: Person, caro: Person, company: Company
) -> None:
    kept, opened = (world.folder(ana, company, name, caro) for name in ("Suya", "Otra"))
    world.folder(ana, company, "Privada")
    change(client, ana, company, caro, "admin")
    folders = client.get(f"{company.url}/folders", headers=ana.headers).json()
    assert [folder["user_ids"] for folder in folders] == [[], [], []]  # Las ve por su rol.
    # Alguien las cambia mientras es administradora: guardarlas no la saca.
    for folder, restricted in ((kept, True), (opened, False), (opened, True)):
        body = {"name": folder, "restricted": restricted, "user_ids": []}
        url = f"{company.url}/folders/{folder}"
        assert client.put(url, json=body, headers=ana.headers).status_code == 200
    change(client, ana, company, caro, "member")
    assert names(client, caro, company, "folders") == {kept}


def test_anyone_can_stop_or_leave_on_their_own(
    world: World, client: TestClient, ana: Person, caro: Person, company: Company
) -> None:
    dani = world.person("dani")
    world.join(company, dani, "admin")
    assert change(client, caro, company, caro, None).status_code == 204
    assert change(client, ana, company, ana, "member").status_code == 204
    assert change(client, ana, company, ana, "admin").status_code == 403  # No hay vuelta atrás.
    assert change(client, ana, company, ana, None).status_code == 204
    assert roles(world, company) == {dani.id: "admin"}
    assert last_actions(world, company, 3) == [
        ("member_left", caro.email, None),
        ("admin_revoked", ana.email, None),
        ("member_left", ana.email, None),
    ]


def test_the_last_admin_stays(
    world: World, client: TestClient, ana: Person, caro: Person, company: Company
) -> None:
    before = world.stored(company)
    for role in ("member", None):
        response = change(client, ana, company, ana, role)
        assert response.status_code == 409
        assert "sin administrador" in response.json()["detail"]

    # Tampoco por afuera de la app: ni desde el panel ni borrando la cuenta.
    mine = "where company_id = %s and user_id = %s"
    for query in (
        f"update public.company_members set role = 'member' {mine}",
        f"delete from public.company_members {mine}",
        f"update public.company_members set company_id = gen_random_uuid() {mine}",
    ):
        with pytest.raises(psycopg.errors.IntegrityError):
            world.sql.execute(query, (company.id, ana.id))
    with pytest.raises(AuthError):
        world.db.auth.admin.delete_user(ana.id)
    assert world.stored(company) == before
    assert client.get("/companies", headers=ana.headers).status_code == 200

    # En una transacción importa cómo termina: se puede cambiar una persona por otra.
    with world.sql.transaction():
        world.sql.execute(f"delete from public.company_members {mine}", (company.id, ana.id))
        world.sql.execute(
            f"update public.company_members set role = 'admin' {mine}", (company.id, caro.id)
        )
    assert roles(world, company) == {caro.id: "admin"}
    # Y la empresa entera se puede borrar.
    world.sql.execute("delete from public.companies where id = %s", (company.id,))
    assert roles(world, company) == {}


@pytest.mark.parametrize("role", ["member", None], ids=["se sacan el rol", "se sacan"])
def test_two_admins_against_each_other_leave_one(
    world: World,
    client: TestClient,
    ana: Person,
    caro: Person,
    company: Company,
    role: str | None,
) -> None:
    assert change(client, ana, company, caro, "admin").status_code == 204
    calls: list[Callable[[], httpx.Response]] = [
        lambda: change(client, ana, company, caro, role),
        lambda: change(client, caro, company, ana, role),
    ]
    with ThreadPoolExecutor(2) as pool:
        with held(world.sql, "company_members", 2):
            futures = start(pool, calls)
        statuses = Counter(future.result().status_code for future in futures)
    # El segundo ya no es administrador cuando le toca.
    assert statuses == {204: 1, 403: 1}
    assert Counter(roles(world, company).values())["admin"] == 1


def test_two_at_once_from_outside_the_app_leave_one(
    world: World, client: TestClient, ana: Person, caro: Person, company: Company
) -> None:
    """La regla de la base alcanza sola, sin la función de la app."""
    assert change(client, ana, company, caro, "admin").status_code == 204
    demote = (
        "update public.company_members set role = 'member' where company_id = %s and user_id = %s"
    )
    with connect() as one, connect() as two:
        one.autocommit = two.autocommit = False
        one.execute(demote, (company.id, ana.id))
        two.execute(demote, (company.id, caro.id))  # Ninguna ve todavía lo de la otra.
        one.commit()
        with pytest.raises(psycopg.errors.RestrictViolation, match=NO_ADMIN):
            two.commit()
    assert roles(world, company) == {ana.id: "member", caro.id: "admin"}


def test_only_admins_of_that_company_can(
    world: World, client: TestClient, ana: Person, caro: Person, company: Company
) -> None:
    dani, eva = world.person("dani"), world.person("eva")
    world.join(company, dani)
    other = world.company(eva)
    before = world.stored(company), world.stored(other)
    for role in ("admin", "member", None):
        assert change(client, caro, company, dani, role).status_code == 403
        assert change(client, caro, company, ana, role).status_code == 403
        assert change(client, eva, company, caro, role).status_code == 404
        assert change(client, eva, other, caro, role).status_code == 404
    assert change(client, caro, company, caro, "admin").status_code == 403
    assert change(client, ana, company, caro, "dueña").status_code == 422
    assert (world.stored(company), world.stored(other)) == before

    # Si le sacaron el rol después de comprobar la sesión, la base lo vuelve a mirar.
    person = {"p_company_id": company.id, "p_user_id": dani.id, "p_actor_id": caro.id}
    for name, more in (("set_member_role", {"p_role": "admin"}), ("remove_member", {})):
        assert world.db.rpc(name, person | more).execute().data == "forbidden"
    assert world.stored(company) == before[0]


def test_accepting_says_the_real_role(
    world: World, client: TestClient, ana: Person, company: Company
) -> None:
    dani = world.person("dani")
    url = f"{company.url}/invitations"
    invited = client.post(url, json={"email": dani.email}, headers=ana.headers).json()
    world.join(company, dani, "admin")  # Entró por otro lado antes de contestar.
    accepted = client.post(f"/invitations/{invited['id']}/accept", headers=dani.headers)
    company_now = {"id": company.id, "name": world.tag, "is_admin": True, "only_look": False}
    assert accepted.json() == company_now
    assert roles(world, company)[dani.id] == "admin"


def test_the_limit_counts_the_companies_created(
    world: World, client: TestClient, ana: Person, caro: Person
) -> None:
    """Si contara las que administra, alcanzaría con pasarle el rol a otra cuenta para seguir."""

    def create(person: Person) -> int:
        body = {"name": world.tag}
        return client.post("/companies", json=body, headers=person.headers).status_code

    for _ in range(5):
        company = world.company(ana)
        world.join(company, caro, "admin")
        assert change(client, ana, company, ana, None).status_code == 204
    assert client.get("/companies", headers=ana.headers).json() == []
    assert create(ana) == 409
    assert create(caro) == 201  # Administra cinco, pero no creó ninguna.
