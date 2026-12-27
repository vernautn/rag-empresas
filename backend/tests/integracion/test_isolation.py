"""Lo ajeno responde igual que lo que no existe, en cada ruta que recibe un identificador."""

import json
import re
from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient

from tests.helpers import FakeAI
from tests.integracion.world import WORD, Company, Person, World, answer

COMPANY = "/companies/{company_id}"
CHAT = COMPANY + "/conversations/{conversation_id}"

# Qué contesta cada ruta cuando ese identificador es ajeno o no existe. Si no es 404, es porque no
# hizo nada (204) o porque siguió sin tenerlo en cuenta (200 y 201).
ROUTES = {
    ("GET", COMPANY + "/conversations"): {"company_id": 404},
    ("GET", CHAT): {"company_id": 404, "conversation_id": 404},
    ("DELETE", CHAT): {"company_id": 404, "conversation_id": 404},
    ("PATCH", CHAT): {"company_id": 404, "conversation_id": 404},
    ("POST", COMPANY + "/conversations/search"): {"company_id": 404},
    ("GET", CHAT + "/files/{exchange_id}"): {
        "company_id": 404,
        "conversation_id": 404,
        "exchange_id": 404,
    },
    ("GET", CHAT + "/files/{exchange_id}/preview"): {
        "company_id": 404,
        "conversation_id": 404,
        "exchange_id": 404,
    },
    ("GET", COMPANY + "/activity"): {"company_id": 404, "person_id": 200},
    ("GET", COMPANY + "/activity/summary"): {"company_id": 404},
    ("GET", COMPANY + "/documents"): {"company_id": 404},
    ("POST", COMPANY + "/documents"): {"company_id": 404, "folder_id": 404, "replaces": 404},
    ("PATCH", COMPANY + "/documents/{document_id}"): {
        "company_id": 404,
        "document_id": 404,
        "folder_id": 404,
    },
    ("DELETE", COMPANY + "/documents/{document_id}"): {"company_id": 404, "document_id": 404},
    ("DELETE", COMPANY + "/documents/{document_id}/replacement"): {
        "company_id": 404,
        "document_id": 404,
    },
    ("POST", COMPANY + "/documents/{document_id}/dates"): {"company_id": 404, "document_id": 404},
    ("GET", COMPANY + "/dates"): {"company_id": 404},
    ("PATCH", COMPANY + "/dates/{date_id}"): {"company_id": 404, "date_id": 404},
    ("POST", COMPANY + "/dates/seen"): {"company_id": 404, "date_ids": 204},
    ("PUT", COMPANY + "/notice-days"): {"company_id": 404},
    ("GET", COMPANY + "/folders"): {"company_id": 404},
    ("POST", COMPANY + "/folders"): {"company_id": 404, "user_ids": 201},
    ("PUT", COMPANY + "/folders/{folder_id}"): {
        "company_id": 404,
        "folder_id": 404,
        "user_ids": 200,
    },
    ("DELETE", COMPANY + "/folders/{folder_id}"): {"company_id": 404, "folder_id": 204},
    ("GET", COMPANY + "/people"): {"company_id": 404},
    ("POST", COMPANY + "/invitations"): {"company_id": 404},
    ("DELETE", COMPANY + "/invitations/{invitation_id}"): {"company_id": 404, "invitation_id": 204},
    ("DELETE", COMPANY + "/members/{user_id}"): {"company_id": 404, "user_id": 404},
    ("PATCH", COMPANY + "/members/{user_id}"): {"company_id": 404, "user_id": 404},
    ("POST", COMPANY + "/questions"): {
        "company_id": 404,
        "conversation_id": 404,
        "document_ids": 200,
    },
    ("POST", COMPANY + "/questions/stream"): {
        "company_id": 404,
        "conversation_id": 404,
        "document_ids": 200,
    },
    ("GET", COMPANY + "/readings"): {"company_id": 404},
    ("POST", COMPANY + "/readings/stream"): {
        "company_id": 404,
        "conversation_id": 404,
        "documents": 404,
    },
    ("GET", COMPANY + "/usage"): {"company_id": 404},
    ("GET", COMPANY + "/brand"): {"company_id": 404},
    ("PUT", COMPANY + "/brand"): {"company_id": 404},
    ("GET", COMPANY + "/brand/logo"): {"company_id": 404},
    ("POST", COMPANY + "/brand/sample"): {"company_id": 404},
    ("POST", "/invitations/{invitation_id}/accept"): {"invitation_id": 404},
    ("DELETE", "/invitations/{invitation_id}"): {"invitation_id": 204},
}
BODIES = {
    ("POST", COMPANY + "/documents"): {"files": {"file": ("nuevo.txt", b"hola")}, "data": {}},
    ("PATCH", COMPANY + "/documents/{document_id}"): {"json": {"folder_id": None}},
    ("PATCH", COMPANY + "/dates/{date_id}"): {"json": {"status": "confirmed"}},
    ("POST", COMPANY + "/dates/seen"): {"json": {}},
    ("PUT", COMPANY + "/notice-days"): {"json": {"days": 7}},
    ("POST", COMPANY + "/folders"): {"json": {"name": "", "restricted": True}},
    ("PUT", COMPANY + "/folders/{folder_id}"): {"json": {"name": "", "restricted": True}},
    ("POST", COMPANY + "/invitations"): {"json": {"email": "nadie@example.com"}},
    ("PATCH", COMPANY + "/members/{user_id}"): {"json": {"role": "admin"}},
    ("POST", COMPANY + "/questions"): {"json": {"question": "¿?"}},
    ("POST", COMPANY + "/questions/stream"): {"json": {"question": "¿?"}},
    ("POST", COMPANY + "/readings/stream"): {"json": {"documents": []}},
    ("PUT", COMPANY + "/brand"): {"files": {"nada": (None, "")}, "data": {"footer": "Otro"}},
    ("POST", COMPANY + "/brand/sample"): {"files": {"nada": (None, "")}, "data": {}},
    ("PATCH", CHAT): {"json": {"title": "Otro nombre"}},
    ("POST", COMPANY + "/conversations/search"): {"json": {"text": "precios"}},
}


def has_uuid(schema: dict, schemas: dict) -> bool:
    text = json.dumps(schema)
    inside = re.findall(r"#/components/schemas/([\w.-]+)", text)
    return '"uuid"' in text or any(has_uuid(schemas[name], schemas) for name in inside)


def identifiers(app: FastAPI) -> dict[tuple[str, str], set[str]]:
    """Los identificadores que recibe cada ruta: en la dirección, en la consulta o en el cuerpo."""
    api = app.openapi()
    schemas = api["components"]["schemas"]
    found = {}
    for path, operations in api["paths"].items():
        for method, operation in operations.items():
            names = set(re.findall(r"{(\w+)}", path))
            fields = {p["name"]: p["schema"] for p in operation.get("parameters", [])}
            for content in operation.get("requestBody", {}).get("content", {}).values():
                fields |= schemas[content["schema"]["$ref"].rpartition("/")[2]]["properties"]
            names |= {
                name
                for name, schema in fields.items()
                if name.endswith(("_id", "_ids")) or has_uuid(schema, schemas)
            }
            found[method.upper(), path] = names
    return found


def test_every_route_is_covered(client: TestClient) -> None:
    """Si falla porque hay una ruta nueva, se agrega a ROUTES: el test de abajo la va a probar."""
    app = client.app
    found = identifiers(app)
    registered = {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        for method in route.methods or [type(route.original_route).__name__]
    }
    assert set(found) == registered  # Ninguna escondida.

    assert {route: names for route, names in found.items() if names} == {
        route: set(names) for route, names in ROUTES.items()
    }


def fill(world: World, ai: FakeAI, company: Company, admin: Person) -> dict[str, object]:
    """Le carga a la empresa algo de cada cosa. Devuelve los identificadores, como en ROUTES."""
    member = world.person(f"socio-{company.id[:8]}")
    world.join(company, member)
    # Sin carpeta: adentro de una, la carpeta sola ya alcanzaría para taparlo.
    document = world.upload(admin, company, "precios.txt")
    ai.file = WORD
    exchange = world.ask(admin, company).json()
    ai.file = None
    invitation = world.client.post(
        f"{company.url}/invitations",
        json={"email": f"invitado.{world.tag}@example.com"},
        headers=admin.headers,
    )
    world.brand(admin, company, f"Marca de {company.id}")
    # Confirmada y para hoy: avisa.
    [(date_id,)] = world.sql.execute(
        "insert into public.document_dates"
        " (company_id, document_id, due_on, found_on, title, quote, calculated, status)"
        " values (%s, %s, current_date, current_date, 'Vence', 'Vence', false, 'confirmed')"
        " returning id",
        (company.id, document),
    )
    return {
        "company_id": company.id,
        "date_id": date_id,
        "date_ids": [date_id],
        "user_id": member.id,
        "person_id": member.id,
        "user_ids": [member.id],
        "document_id": document,
        "document_ids": [document],
        "documents": [{"document_id": document}],
        "replaces": document,
        "folder_id": world.folder(admin, company, "Privada", member),
        "conversation_id": exchange["conversation_id"],
        "exchange_id": exchange["id"],
        "invitation_id": invitation.json()["id"],
    }


def missing(name: str) -> object:
    if name in ("exchange_id", "date_id"):
        return 2**53
    if name == "date_ids":
        return [2**53]
    if name == "documents":
        return [{"document_id": str(uuid4())}]
    return [str(uuid4())] if name.endswith("_ids") else str(uuid4())


def send(
    client: TestClient, person: Person, route: tuple[str, str], name: str, value: object, ids: dict
) -> tuple:
    method, path = route
    options = deepcopy(BODIES.get(route, {"params": {}}))
    fields = next(options[key] for key in ("json", "data", "params") if key in options)
    identifier = value[0] if isinstance(value, list) else value
    if isinstance(identifier, dict):
        identifier = identifier["document_id"]
    if "documents" in fields:  # El propio: si no, fallaría por eso y no por lo ajeno.
        fields["documents"] = ids["documents"]
    if "name" in fields:
        fields["name"] = f"{method} {identifier}"  # Dos carpetas no se pueden llamar igual.
    if f"{{{name}}}" in path:
        ids = ids | {name: value}
    else:
        fields[name] = value
    url = path.format(**ids)
    return answer(client.request(method, url, headers=person.headers, **options), identifier)


@pytest.mark.parametrize("owner", ["otra persona", "la misma persona"])
def test_foreign_looks_like_missing(
    world: World, client: TestClient, ai: FakeAI, subtests: pytest.Subtests, owner: str
) -> None:
    """También entre dos empresas de la misma persona: ahí no alcanza con mirar de quién es."""
    ana = world.person("ana")
    other = world.person("eva") if owner == "otra persona" else ana
    company, foreign = world.company(ana), world.company(other)
    mine, theirs = fill(world, ai, company, ana), fill(world, ai, foreign, other)
    before = world.stored(foreign)

    for route, expected in ROUTES.items():
        in_path = re.findall(r"{(\w+)}", route[1])
        for name, status in expected.items():
            if name == "company_id" and other is ana:
                continue
            with subtests.test(route=" ".join(route), identifier=name):
                # Lo que en la dirección va después de lo ajeno también es de ahí.
                position = in_path.index(name) if name in in_path else len(in_path)
                ids = mine | {later: theirs[later] for later in in_path[position:]}
                seen = send(client, ana, route, name, theirs[name], ids)
                assert seen == send(client, ana, route, name, missing(name), ids)
                assert seen[0] == status

    assert world.stored(foreign) == before
    assert ai.history is None  # Ni la IA llegó a leer un chat ajeno.


@pytest.mark.parametrize("owner", ["otra persona", "la misma persona"])
def test_lists_do_not_mix_companies(
    world: World, client: TestClient, ai: FakeAI, owner: str
) -> None:
    ana = world.person("ana")
    other = world.person("eva") if owner == "otra persona" else ana
    company, foreign = world.company(ana), world.company(other)
    theirs = fill(world, ai, foreign, other)
    hidden = [value for value in theirs.values() if isinstance(value, str)] + ["precios.txt"]
    world.upload(ana, company, "horarios.txt")
    world.brand(ana, company, "Marca de Ana")

    world.ask(ana, company)
    assert [fragment["filename"] for fragment in ai.seen] == ["horarios.txt"]
    ai.file = WORD  # Para armar un archivo se leen los documentos enteros, por otro camino.
    world.ask(ana, company)
    assert [fragment["filename"] for fragment in ai.seen] == ["horarios.txt"]

    lists = [path for method, path in identifiers(client.app) if method == "GET"]
    lists = [path for path in lists if set(re.findall(r"{(\w+)}", path)) <= {"company_id"}]
    assert {COMPANY + "/documents", COMPANY + "/conversations"} <= set(lists)
    if other is ana:  # Las que no son de una empresa tienen que mostrar las dos.
        lists = [path for path in lists if path.startswith(COMPANY)]
    else:
        hidden += [other.id, other.email]
    for path in lists:
        response = client.get(path.format(company_id=company.id), headers=ana.headers)
        assert response.status_code == 200, path
        for value in hidden:
            assert value not in response.text, path
