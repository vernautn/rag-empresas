"""La demo que carga scripts/local_env.py, con visitantes de verdad: entran con la clave pública."""

from collections.abc import Callable, Iterator
from uuid import uuid4

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from supabase import AuthApiError, PostgrestAPIError

from app.auth import ONLY_LOOK
from app.limits import _DemoQuestions
from tests.integracion.test_isolation import BODIES
from tests.integracion.world import Company, Person, World, web_client


@pytest.fixture
def visit(world: World) -> Iterator[Callable[[], Person]]:
    """Entra alguien nuevo. Al terminar se borran: la demo queda, porque nadie la puede cambiar."""
    visitors: list[str] = []

    def enter() -> Person:
        web = web_client()
        session = web.auth.sign_in_anonymously().session
        visitors.append(session.user.id)
        return Person(session.user.id, "", web, {"Authorization": f"Bearer {session.access_token}"})

    _DemoQuestions.asked.clear()
    yield enter
    for user_id in visitors:
        if world.one("select count(*) from auth.users where id = %s", user_id):
            world.db.auth.admin.delete_user(user_id)
    _DemoQuestions.asked.clear()


def companies(client: TestClient, person: Person) -> list[dict]:
    response = client.get("/companies", headers=person.headers)
    assert response.status_code == 200, response.text
    return response.json()


def get(client: TestClient, person: Person, url: str) -> object:
    response = client.get(url, headers=person.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_visitor_sees_the_demo_and_nothing_else(
    world: World, client: TestClient, visit: Callable[[], Person]
) -> None:
    other = world.company(world.person("ana"))
    visitor = visit()
    [demo] = companies(client, visitor)
    assert (demo["is_admin"], demo["only_look"]) == (False, True)

    url = f"/companies/{demo['id']}"
    documents = get(client, visitor, f"{url}/documents")
    assert len(documents) == 8
    assert {document["status"] for document in documents} == {"ready"}
    assert not any(document["can_delete"] for document in documents)
    assert len(get(client, visitor, f"{url}/folders")) == 3
    dates = get(client, visitor, f"{url}/dates")["dates"]
    assert {date["status"] for date in dates} == {"confirmed"}
    assert not any(date["can_edit"] for date in dates)

    assert client.get(f"{other.url}/documents", headers=visitor.headers).status_code == 404
    assert client.post("/companies", json={"name": "X"}, headers=visitor.headers).status_code == 403


def test_visitors_do_not_show_up(
    world: World, client: TestClient, visit: Callable[[], Person]
) -> None:
    visitor = visit()
    [demo] = companies(client, visitor)
    people = get(client, visitor, f"/companies/{demo['id']}/people")["members"]
    assert len(people) == 3
    assert all(person["email"].endswith("@nandu-azul.example.com") for person in people)
    joined = "select count(*) from public.activity where person_id = %s or actor_id = %s"
    assert world.one(joined, visitor.id, visitor.id) == 0


def test_each_visitor_has_their_own_chats(
    world: World, client: TestClient, visit: Callable[[], Person]
) -> None:
    first, second = visit(), visit()
    [demo] = companies(client, first)
    companies(client, second)
    demo = Company(demo["id"])
    chat = world.ask(first, demo).json()["conversation_id"]
    assert [c["id"] for c in get(client, first, f"{demo.url}/conversations")] == [chat]
    assert get(client, second, f"{demo.url}/conversations") == []

    url = f"{demo.url}/conversations/{chat}"
    assert client.get(url, headers=second.headers).status_code == 404
    assert client.delete(url, headers=second.headers).status_code == 404
    renamed = client.patch(url, json={"title": "Mío"}, headers=first.headers)
    assert (renamed.status_code, client.delete(url, headers=first.headers).status_code) == (204, 204)


def test_a_visitor_cannot_change_the_demo(
    world: World, client: TestClient, visit: Callable[[], Person]
) -> None:
    visitor = visit()
    [demo] = companies(client, visitor)
    demo = Company(demo["id"])
    url = f"{demo.url}/documents"
    document = get(client, visitor, url)[0]["id"]
    date = get(client, visitor, f"{demo.url}/dates")["dates"][0]["id"]
    ids = dict.fromkeys(("folder_id", "invitation_id"), str(uuid4()))
    ids |= {"company_id": demo.id, "document_id": document, "date_id": date, "user_id": visitor.id}
    before = world.stored(demo)

    tried = 0
    for route in iter_route_contexts(client.app.routes):
        for method in set(route.methods or []) - {"GET", "HEAD"}:
            if "{company_id}" not in route.path or getattr(
                route.original_route.endpoint, "open_to_visitors", False
            ):
                continue
            body = BODIES.get((method, route.path), {})
            response = client.request(
                method, route.path.format(**ids), headers=visitor.headers, **body
            )
            assert (response.status_code, response.json()) == (403, {"detail": ONLY_LOOK}), route.path
            tried += 1
    assert tried > 15
    assert world.stored(demo) == before


def test_the_public_key_does_not_give_a_visitor_more(
    world: World, client: TestClient, visit: Callable[[], Person]
) -> None:
    visitor = visit()
    companies(client, visitor)
    for table in ("documents", "document_chunks", "company_members", "conversations"):
        with pytest.raises(PostgrestAPIError, match="permission denied"):
            visitor.web.table(table).select("*").limit(1).execute()
    # Con una contraseña y un correo sin confirmar, sigue siendo un visitante.
    with pytest.raises(AuthApiError):
        visitor.web.auth.update_user({"password": "Prueba1234"})
    visitor.web.auth.update_user({"email": f"visita.{world.tag}@example.com"})
    assert [company["only_look"] for company in companies(client, visitor)] == [True]


def test_who_creates_an_account_later_still_cannot_change_it(
    world: World, client: TestClient, visit: Callable[[], Person]
) -> None:
    """Aunque deje de ser anónimo, lo que manda es que la empresa es la demo."""
    visitor = visit()
    [demo] = companies(client, visitor)
    world.sql.execute("update auth.users set is_anonymous = false where id = %s", (visitor.id,))
    response = client.post(
        f"/companies/{demo['id']}/documents",
        files={"file": ("a.txt", b"hola")},
        headers=visitor.headers,
    )
    assert (response.status_code, response.json()["detail"]) == (403, ONLY_LOOK)


def test_only_old_visitors_are_forgotten(
    world: World, client: TestClient, visit: Callable[[], Person]
) -> None:
    ana, old, recent = world.person("ana"), visit(), visit()
    [demo] = companies(client, old)
    companies(client, recent)
    world.ask(old, Company(demo["id"]))
    for person in (ana, old):
        world.sql.execute(
            "update auth.users set created_at = now() - interval '8 days' where id = %s",
            (person.id,),
        )

    assert world.db.rpc("forget_visitors", {}).execute().data >= 1

    left = "select count(*) from auth.users where id = %s"
    assert [world.one(left, person.id) for person in (ana, old, recent)] == [1, 0, 1]
    assert world.one("select count(*) from public.conversations where user_id = %s", old.id) == 0


def test_only_visitors_join_and_there_is_one_demo(world: World) -> None:
    ana = world.person("ana")
    assert world.db.rpc("join_demo", {"p_user_id": ana.id}).execute().data is True
    joined = "select count(*) from public.company_members where user_id = %s"
    assert world.one(joined, ana.id) == 0

    demo = world.one("select id from public.companies where is_demo")
    again = {"p_name": world.tag, "p_admin_id": ana.id}
    assert world.db.rpc("create_demo", again).execute().data == str(demo)
    assert world.one(joined, ana.id) == 0
