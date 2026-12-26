"""El registro de actividad: el cambio y su anotación pasan juntos, y nadie más escribe ahí."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from storage3._sync.file_api import SyncBucketProxy
from supabase import PostgrestAPIError

from app import activity
from tests.integracion.race import held, start
from tests.integracion.world import Company, Person, World


def recorded(world: World, company: Company) -> list[tuple]:
    """Qué, quién, qué documento, de dónde, a dónde y a quién. Del más viejo al más nuevo."""
    return world.sql.execute(
        "select action, split_part(actor_email, '.', 1), document_name, from_folder, to_folder,"
        " split_part(person_email, '.', 1) from public.activity where company_id = %s order by id",
        (company.id,),
    ).fetchall()


def request(
    client: TestClient, person: Person, method: str, url: str, **body: object
) -> httpx.Response:
    return client.request(method, url, headers=person.headers, **body)


def invite(client: TestClient, admin: Person, company: Company, person: Person) -> str:
    body = {"email": person.email}
    url = f"{company.url}/invitations"
    return request(client, admin, "POST", url, json=body).json()["id"]


CREATED = ("company_created", "ana", None, None, None, None)


def test_every_action_is_recorded_once(world: World, client: TestClient) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana)
    accept = f"/invitations/{invite(client, ana, company, caro)}/accept"
    assert request(client, caro, "POST", accept).status_code == 200
    folder = world.folder(ana, company, "Privada")
    document = world.upload(caro, company, "sueldos.txt")
    url = f"{company.url}/documents/{document}"
    for folder_id in (folder, folder, None):  # La segunda vez ya estaba ahí: no cambia nada.
        moved = request(client, ana, "PATCH", url, json={"folder_id": folder_id})
        assert (moved.status_code, moved.json()["folder_id"]) == (200, folder_id)
    private = world.upload(ana, company, "contrato.txt", folder)
    assert request(client, ana, "DELETE", url).status_code == 204
    member = f"{company.url}/members/{caro.id}"
    assert request(client, ana, "DELETE", member).status_code == 204

    expected = [
        CREATED,
        ("member_joined", "caro", None, None, None, None),
        ("document_uploaded", "caro", "sueldos.txt", None, None, None),
        ("document_moved", "ana", "sueldos.txt", None, "Privada", None),
        ("document_moved", "ana", "sueldos.txt", "Privada", None, None),
        ("document_uploaded", "ana", "contrato.txt", None, "Privada", None),
        ("document_deleted", "ana", "sueldos.txt", None, None, None),
        ("member_removed", "ana", None, None, None, "caro"),
    ]
    assert recorded(world, company) == expected

    # Aunque se borren la persona, la carpeta y el documento, sigue diciendo lo mismo.
    world.db.auth.admin.delete_user(caro.id)
    url = f"{company.url}/documents/{private}"
    assert request(client, ana, "DELETE", url).status_code == 204
    assert request(client, ana, "DELETE", f"{company.url}/folders/{folder}").status_code == 204
    expected.append(("document_deleted", "ana", "contrato.txt", "Privada", None, None))
    assert recorded(world, company) == expected


def test_what_fails_is_not_recorded(
    world: World, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ana, caro, eva = (world.person(name) for name in ("ana", "caro", "eva"))
    company, other = world.company(ana, caro), world.company(eva)
    folder = world.folder(ana, company, "Privada")
    document = world.upload(ana, company, "contrato.txt")
    invitation = invite(client, ana, company, eva)
    before = recorded(world, company), recorded(world, other)
    files = {"file": ("nuevo.txt", b"Hola")}
    documents, members = f"{company.url}/documents", f"{company.url}/members"
    foreign = f"{other.url}/documents/{document}"

    attempts = [
        (caro, "DELETE", f"{documents}/{document}", {}, 403),
        (caro, "PATCH", f"{documents}/{document}", {"json": {"folder_id": None}}, 403),
        (caro, "DELETE", f"{members}/{ana.id}", {}, 403),
        (caro, "POST", documents, {"files": files, "data": {"folder_id": folder}}, 404),
        (eva, "DELETE", f"{documents}/{document}", {}, 404),
        (eva, "DELETE", foreign, {}, 404),
        (eva, "PATCH", foreign, {"json": {"folder_id": None}}, 404),
        (ana, "PATCH", f"{documents}/{document}", {"json": {"folder_id": str(uuid4())}}, 404),
        (ana, "DELETE", f"{members}/{ana.id}", {}, 409),
        (ana, "PATCH", f"{members}/{ana.id}", {"json": {"role": "member"}}, 409),
        (caro, "PATCH", f"{members}/{caro.id}", {"json": {"role": "admin"}}, 403),
        (ana, "DELETE", f"{members}/{eva.id}", {}, 404),
        (ana, "POST", documents, {"files": {"file": ("a.exe", b"MZ")}}, 415),
        (ana, "POST", f"/invitations/{invitation}/accept", {}, 404),
    ]
    for person, method, url, body, status in attempts:
        assert request(client, person, method, url, **body).status_code == status, (method, url)

    def fail(*_: object, **__: object) -> None:
        raise RuntimeError("falla simulada")

    with monkeypatch.context() as changed:
        changed.setattr(SyncBucketProxy, "upload", fail)
        assert request(client, ana, "POST", documents, files=files).status_code == 502
    assert (recorded(world, company), recorded(world, other)) == before
    query = "select count(*) from public.documents where company_id = %s"
    assert world.one(query, company.id) == 1


def test_without_a_record_there_is_no_change(world: World, client: TestClient) -> None:
    ana, caro, eva = (world.person(name) for name in ("ana", "caro", "eva"))
    company = world.company(ana, caro)
    folder = world.folder(ana, company, "Privada")
    document = f"{company.url}/documents/{world.upload(ana, company, 'contrato.txt')}"
    invitation = invite(client, ana, company, eva)
    world.use(company, "questions", 1)
    before = {name: rows for name, rows in world.stored(company).items() if name != "archivos"}
    companies = world.one("select count(*) from public.companies")

    # El registro no acepta nada nuevo, como si se hubiera llenado el disco.
    attempts: list[Callable[[], httpx.Response]] = [
        lambda: request(client, ana, "PATCH", document, json={"folder_id": folder}),
        lambda: request(client, ana, "DELETE", f"{company.url}/members/{caro.id}"),
        lambda: request(
            client, ana, "PATCH", f"{company.url}/members/{caro.id}", json={"role": "admin"}
        ),
        lambda: request(client, eva, "POST", f"/invitations/{invitation}/accept"),
        lambda: request(client, eva, "POST", "/companies", json={"name": world.tag}),
        lambda: request(
            client, ana, "POST", f"{company.url}/documents", files={"file": ("b.txt", b"Hola")}
        ),
        lambda: request(client, ana, "DELETE", document),
    ]
    world.sql.execute("alter table public.activity add constraint lleno check (false) not valid")
    try:
        for attempt in attempts:
            try:
                assert attempt().status_code >= 500
            except PostgrestAPIError as error:  # En la app de verdad es un 500.
                assert error.code == "23514"
    finally:
        world.sql.execute("alter table public.activity drop constraint lleno")
    after = {name: rows for name, rows in world.stored(company).items() if name != "archivos"}
    assert after == before
    assert world.one("select count(*) from public.companies") == companies


def test_two_at_once_are_recorded_as_they_happened(world: World, client: TestClient) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    folders = {name: world.folder(ana, company, name) for name in ("Una", "Otra")}
    url = f"{company.url}/documents/{world.upload(ana, company, 'contrato.txt')}"
    moves = [
        lambda id=id: request(client, ana, "PATCH", url, json={"folder_id": id})
        for id in folders.values()
    ]
    with ThreadPoolExecutor(2) as pool:
        with held(world.sql, "activity", 2):
            pending = start(pool, moves)
        assert [call.result().status_code for call in pending] == [200, 200]
    first, second = recorded(world, company)[-2:]
    assert first[3] is None and {first[4], second[4]} == {"Una", "Otra"}
    assert second[3] == first[4]  # Sale de donde lo había dejado el otro.

    with ThreadPoolExecutor(2) as pool:
        with held(world.sql, "documents", 2):
            pending = start(pool, [lambda: request(client, ana, "DELETE", url)] * 2)
        assert {call.result().status_code for call in pending} == {204}
    assert [action for action, *_ in recorded(world, company)].count("document_deleted") == 1


def test_the_key_of_the_app_only_reads_it(world: World, subtests: pytest.Subtests) -> None:
    """Ni la app, ni quien robe su clave, puede cambiarlo o hacer algo sin que quede."""
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    document = world.upload(ana, company, "contrato.txt")
    folder = world.folder(ana, company, "Privada")
    before = world.stored(company)
    db = world.db
    assert db.table("activity").select("id").eq("company_id", company.id).execute().data

    line = {"company_id": company.id, "action": "company_created", "actor_id": ana.id}
    line |= {"actor_email": ana.email}
    member = {"company_id": company.id, "user_id": str(uuid4())}
    new = {"company_id": company.id, "filename": "a", "mime_type": "a", "size_bytes": 1}
    new |= {"storage_path": str(uuid4())}
    attempts = {
        "anotar": lambda: db.table("activity").insert(line),
        "pisar": lambda: db.table("activity").upsert(line),
        "cambiar": lambda: db.table("activity").update({"actor_email": "x"}).gt("id", 0),
        "borrar": lambda: db.table("activity").delete().gt("id", 0),
        "borrar la empresa": lambda: db.table("companies").delete().eq("id", company.id),
        "crear una empresa": lambda: db.table("companies").insert({"name": world.tag}),
        "borrar un documento": lambda: db.table("documents").delete().eq("id", document),
        "moverlo": lambda: db.table("documents").update({"folder_id": folder}).eq("id", document),
        "renombrarlo": lambda: db.table("documents").update({"filename": "x"}).eq("id", document),
        "subirlo ya listo": lambda: db.table("documents").insert(new | {"status": "ready"}),
        "sumar a alguien": lambda: db.table("company_members").insert(member),
        "sacarlo": lambda: db.table("company_members").delete().eq("user_id", caro.id),
        "hacerlo administrador": lambda: (
            db.table("company_members").update({"role": "admin"}).eq("user_id", caro.id)
        ),
    }
    for name, attempt in attempts.items():
        with subtests.test(name):
            with pytest.raises(PostgrestAPIError, match="permission denied for table"):
                attempt().execute()
    with subtests.test("la función que anota"):
        with pytest.raises(PostgrestAPIError, match="Could not find the function"):
            db.rpc("record_activity", {"p_company_id": company.id}).execute()
    # Un documento que ya se subió no se puede borrar como si nunca hubiera estado.
    assert db.rpc("cancel_upload", {"p_document_id": document}).execute().data is None
    assert db.rpc("finish_upload", {"p_document_id": document}).execute().data is False
    assert world.stored(company) == before


def listed(client: TestClient, person: Person, company: Company, **params: object) -> dict:
    response = request(client, person, "GET", f"{company.url}/activity", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_only_admins_of_the_company_read_it(world: World, client: TestClient) -> None:
    ana, caro, eva = (world.person(name) for name in ("ana", "caro", "eva"))
    company = world.company(ana, caro)
    world.company(eva)
    for path in ("activity", "activity/summary"):
        url = f"{company.url}/{path}"
        statuses = [request(client, person, "GET", url).status_code for person in (ana, caro, eva)]
        assert statuses == [200, 403, 404]
        assert client.get(url).status_code == 401


def test_it_is_read_by_pages_from_the_newest(
    world: World, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(activity, "PAGE", 2)
    ana, eva = world.person("ana"), world.person("eva")
    company, other = world.company(ana), world.company(eva)
    for number in range(4):
        world.upload(ana, company, f"{number}.txt")
        world.upload(eva, other, f"ajeno {number}.txt")  # Los números quedan salteados.

    pages, before = [], {}
    while before is not None:
        page = listed(client, ana, company, **before)
        pages.append([entry["document_name"] for entry in page["entries"]])
        before = page["next"] and {"before": page["next"]}
    assert pages == [["3.txt", "2.txt"], ["1.txt", "0.txt"], [None]]
    monkeypatch.setattr(activity, "PAGE", 5)
    assert listed(client, ana, company)["next"] is None  # Justo una página: no hay otra.


def test_it_can_be_filtered_by_person_and_action(world: World, client: TestClient) -> None:
    ana, caro, eva = (world.person(name) for name in ("ana", "caro", "eva"))
    company, other = world.company(ana, caro), world.company(eva)
    world.upload(ana, company, "de ana.txt")
    world.upload(caro, company, "de caro.txt")
    world.upload(eva, other, "de eva.txt")
    member = f"{company.url}/members/{caro.id}"
    assert request(client, ana, "DELETE", member).status_code == 204

    def actions(**params: object) -> list[tuple]:
        entries = listed(client, ana, company, **params)["entries"]
        return [(entry["action"], entry["document_name"]) for entry in entries]

    removed, uploaded = ("member_removed", None), ("document_uploaded", "de caro.txt")
    assert actions(person_id=caro.id) == [removed, uploaded]  # También lo que le hicieron.
    assert actions(action="document_uploaded") == [uploaded, ("document_uploaded", "de ana.txt")]
    assert actions(action="document_uploaded", person_id=caro.id) == [uploaded]
    assert actions(person_id=eva.id) == []
    for wrong in ({"action": "otra"}, {"person_id": "x,company_id.neq.y"}, {"before": 2**63}):
        response = request(client, ana, "GET", f"{company.url}/activity", params=wrong)
        assert response.status_code == 422


def test_the_summary_names_who_is_no_longer_there(world: World, client: TestClient) -> None:
    ana, caro, eva = (world.person(name) for name in ("ana", "caro", "eva"))
    company = world.company(ana, caro)
    world.company(eva)
    created = world.one("select created_at from public.companies where id = %s", company.id)
    member = f"{company.url}/members/{caro.id}"
    assert request(client, ana, "DELETE", member).status_code == 204
    world.db.auth.admin.delete_user(caro.id)
    summary = request(client, ana, "GET", f"{company.url}/activity/summary").json()
    assert summary["people"] == [{"user_id": p.id, "email": p.email} for p in (ana, caro)]
    assert datetime.fromisoformat(summary["since"]) == created

    # Si cambió de correo, se la busca por el último.
    world.sql.execute(
        "insert into public.activity (company_id, actor_id, actor_email, action)"
        " values (%s, %s, 'otro@example.com', 'member_joined')",
        (company.id, ana.id),
    )
    summary = request(client, ana, "GET", f"{company.url}/activity/summary").json()
    assert {p["user_id"]: p["email"] for p in summary["people"]} == {
        ana.id: "otro@example.com",
        caro.id: caro.email,
    }
