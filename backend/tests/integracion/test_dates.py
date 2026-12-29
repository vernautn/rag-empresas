"""Quién ve cada vencimiento y cuándo le avisa, con la base de verdad y otro día en el reloj."""

from datetime import date, timedelta

import httpx
import pytest

from app import date_finder, dates
from app.ai import FoundDate
from app.date_text import today
from app.documents import fail_interrupted
from tests.helpers import FakeAI
from tests.integracion.world import WORD, Company, Person, World

DUE = date(2028, 3, 1)
END = "El alquiler vence el 01/03/2028."


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[date]:
    """Qué día es. Se cambia para adelantar el reloj."""
    days = [date(2027, 6, 1)]
    for module in (dates, date_finder):
        monkeypatch.setattr(module, "today", lambda: days[0])
    return days


@pytest.fixture(autouse=True)
def found(ai: FakeAI) -> None:
    ai.dates = [proposal(END, DUE)]


def proposal(quote: str, day: date, title: str = "Vence el alquiler") -> FoundDate:
    return FoundDate(title=title, quote=quote, start_quote="", date=str(day))


def upload(
    world: World, person: Person, company: Company, text: str = END, **data: str
) -> None:
    file = {"file": ("contrato.txt", text.encode())}
    url = f"{company.url}/documents"
    response = world.client.post(url, files=file, data=data, headers=person.headers)
    assert response.status_code == 202, response.text


def seen(world: World, person: Person, company: Company) -> list[dict]:
    response = world.client.get(f"{company.url}/dates", headers=person.headers)
    assert response.status_code == 200, response.text
    return response.json()["dates"]


def alerts(world: World, person: Person, company: Company) -> list[str]:
    return [row["due_on"] for row in seen(world, person, company) if row["alert"]]


def review(
    world: World, person: Person, company: Company, date_id: int, **changes: object
) -> httpx.Response:
    body = {"status": "confirmed"} | changes
    url = f"{company.url}/dates/{date_id}"
    return world.client.patch(url, json=body, headers=person.headers)


def mark_seen(world: World, person: Person, company: Company, *ids: int) -> None:
    url = f"{company.url}/dates/seen"
    response = world.client.post(url, json={"date_ids": ids}, headers=person.headers)
    assert response.status_code == 204, response.text


def test_only_what_is_confirmed_alerts_and_only_once(world: World, clock: list[date]) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    upload(world, ana, company)
    clock[0] = DUE
    [proposed] = seen(world, ana, company)
    assert (proposed["status"], proposed["quote"], proposed["alert"]) == ("proposed", END, False)
    # Quien no la puede confirmar, ni la ve.
    assert seen(world, caro, company) == []
    assert review(world, caro, company, proposed["id"]).status_code == 404

    clock[0] = DUE - timedelta(31)
    assert review(world, ana, company, proposed["id"]).status_code == 204
    assert [alerts(world, person, company) for person in (ana, caro)] == [[], []]
    clock[0] = DUE - timedelta(30)
    assert [alerts(world, person, company) for person in (ana, caro)] == [[str(DUE)]] * 2

    # Cada quien marca el suyo. Que lo mande de nuevo no molesta.
    for _ in range(2):
        mark_seen(world, ana, company, proposed["id"])
    assert [alerts(world, person, company) for person in (ana, caro)] == [[], [str(DUE)]]
    clock[0] = DUE + timedelta(3)
    assert [alerts(world, person, company) for person in (ana, caro)] == [[], [str(DUE)]]

    # Corregida, es otro aviso. Y Caro la ve, pero no la puede tocar.
    later = DUE + timedelta(10)
    assert review(world, caro, company, proposed["id"]).status_code == 403
    changes = {"due_on": str(later), "title": " Vence el depósito "}
    assert review(world, ana, company, proposed["id"], **changes).status_code == 204
    assert [alerts(world, person, company) for person in (ana, caro)] == [[str(later)]] * 2
    [now] = seen(world, caro, company)
    assert (now["title"], now["can_edit"]) == ("Vence el depósito", False)

    assert review(world, ana, company, proposed["id"], status="dismissed").status_code == 204
    assert seen(world, ana, company) == seen(world, caro, company) == []
    assert review(world, ana, company, proposed["id"]).status_code == 404


def test_how_long_before_is_of_the_company_or_of_the_date(
    world: World, clock: list[date]
) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    upload(world, caro, company)
    [row] = seen(world, caro, company)
    clock[0] = DUE - timedelta(45)
    url = f"{company.url}/notice-days"
    # Quien la subió la confirma, pero la anticipación de la empresa la cambian los administradores.
    assert review(world, caro, company, row["id"]).status_code == 204
    assert world.client.put(url, json={"days": 60}, headers=caro.headers).status_code == 403
    assert alerts(world, ana, company) == []
    assert world.client.put(url, json={"days": 60}, headers=ana.headers).status_code == 204
    assert alerts(world, ana, company) == [str(DUE)]
    assert review(world, caro, company, row["id"], notice_days=7).status_code == 204
    assert alerts(world, ana, company) == []
    # Lo que no se manda queda como estaba; vacío, vuelve a la de la empresa.
    assert review(world, caro, company, row["id"], title="Otro").status_code == 204
    assert alerts(world, ana, company) == []
    assert review(world, caro, company, row["id"], notice_days=None).status_code == 204
    assert alerts(world, ana, company) == [str(DUE)]


def test_only_who_sees_the_document_now(world: World, clock: list[date]) -> None:
    ana, caro, dani, eva = (world.person(name) for name in ("ana", "caro", "dani", "eva"))
    company, other = world.company(ana, caro, dani), world.company(eva)
    folder = world.folder(ana, company, "Dirección", caro)
    upload(world, ana, company)
    [row] = seen(world, ana, company)
    review(world, ana, company, row["id"])
    clock[0] = DUE
    everyone = (ana, caro, dani)
    assert [alerts(world, person, company) for person in everyone] == [[str(DUE)]] * 3

    url = f"{company.url}/documents/{row['document_id']}"
    body = {"folder_id": folder}
    assert world.client.patch(url, json=body, headers=ana.headers).status_code == 200
    assert [seen(world, person, company) != [] for person in everyone] == [True, True, False]
    # Tampoco puede marcarla ni tocarla. Y Eva, de otra empresa, menos.
    mark_seen(world, dani, company, row["id"])
    mark_seen(world, eva, other, row["id"])
    assert world.one("select count(*) from public.seen_dates where date_id = %s", row["id"]) == 0
    assert review(world, dani, company, row["id"]).status_code == 404
    for company_url in (company, other):
        assert review(world, eva, company_url, row["id"]).status_code == 404
    assert seen(world, eva, other) == []

    # Quien lo subió y perdió la carpeta, tampoco.
    world.sql.execute(
        "update public.documents set uploaded_by = %s where id = %s", (dani.id, row["document_id"])
    )
    assert seen(world, dani, company) == []
    assert world.client.post(f"{url}/dates", headers=dani.headers).status_code == 404


def test_a_file_only_has_the_dates_that_person_can_see(
    world: World, ai: FakeAI, clock: list[date]
) -> None:
    ana, caro, dani, eva = (world.person(name) for name in ("ana", "caro", "dani", "eva"))
    company, other = world.company(ana, caro, dani), world.company(eva)
    folder = world.folder(ana, company, "Dirección", caro)
    policy = proposal("El seguro vence el 10/05/2028.", date(2028, 5, 10), "Vence el seguro")
    upload(world, ana, company)
    ai.dates = [policy]
    upload(world, ana, company, policy.quote, folder_id=folder, keep_both="true")
    upload(world, eva, other, policy.quote)
    ids = {}
    for person, owner in ((ana, company), (eva, other)):
        for row in seen(world, person, owner):
            ids[row["title"]] = row["document_id"]
            assert review(world, person, owner, row["id"]).status_code == 204
    # Sin confirmar no va, aunque la vea quien la puede confirmar.
    ai.dates = [proposal("La oferta vence el 02/02/2028.", date(2028, 2, 2), "Vence la oferta")]
    upload(world, ana, company, ai.dates[0].quote, keep_both="true")
    ai.file = WORD

    def given(person: Person, company: Company, **body: object) -> list[tuple[str, str]]:
        response = world.ask(person, company, **body)
        assert (response.status_code, response.json()["file"] is not None) == (200, True)
        texts = [fragment["content"] for fragment in ai.seen]
        return [(due["title"], texts[due["fragment"] - 1]) for due in ai.due_dates]

    lease, insurance = ("Vence el alquiler", END), (policy.title, policy.quote)
    assert given(ana, company) == given(caro, company) == [lease, insurance]
    assert given(dani, company) == [lease]
    assert given(eva, other) == [insurance]
    # Con documentos elegidos, solo los de esos.
    assert given(ana, company, document_ids=[ids["Vence el alquiler"]]) == [lease]


def test_who_joins_later_is_not_told_what_already_expired(
    world: World, ai: FakeAI, clock: list[date]
) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana)
    world.sql.execute(
        "update public.company_members set created_at = now() - interval '20 days'"
        " where company_id = %s",
        (company.id,),
    )
    yesterday = today() - timedelta(1)
    ai.dates = [proposal(f"La póliza vence el {yesterday:%d/%m/%Y}.", yesterday)]
    clock[0] = yesterday
    upload(world, ana, company, ai.dates[0].quote)
    [row] = seen(world, ana, company)
    review(world, ana, company, row["id"])
    world.join(company, caro)
    clock[0] = today()
    assert alerts(world, ana, company) == [str(yesterday)]
    assert alerts(world, caro, company) == []
    assert len(seen(world, caro, company)) == 1  # En la lista está igual.


def test_a_new_version_keeps_what_is_still_true(
    world: World, ai: FakeAI, clock: list[date]
) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    insurance = "El seguro vence el 10/05/2028."
    offer = "La oferta vence el 02/02/2028."
    ai.dates = [
        proposal(END, DUE, "Alquiler"),
        proposal(insurance, date(2028, 5, 10), "Seguro"),
        proposal(offer, date(2028, 2, 2), "Oferta"),
    ]
    upload(world, caro, company, f"{END}\n{insurance}\n{offer}")
    rows = {row["title"]: row for row in seen(world, ana, company)}
    corrected = str(DUE + timedelta(1))
    review(world, ana, company, rows["Alquiler"]["id"], due_on=corrected, notice_days=5)
    review(world, ana, company, rows["Seguro"]["id"])
    review(world, ana, company, rows["Oferta"]["id"], status="dismissed")

    now_says = "El seguro vence el 10/05/2029."
    ai.dates = [
        proposal(END, DUE),
        proposal(now_says, date(2029, 5, 10), "Seguro nuevo"),
        proposal(offer, date(2028, 2, 2), "Oferta"),
    ]
    old = rows["Alquiler"]["document_id"]
    upload(world, ana, company, f"{offer}\n{now_says}\n{END}", replaces=old)
    after = {row["title"]: row for row in seen(world, ana, company)}
    assert old not in {row["document_id"] for row in after.values()}
    assert {
        title: (row["due_on"], row["status"], row["notice_days"], row["alert"])
        for title, row in after.items()
    } == {
        "Alquiler": (corrected, "confirmed", 5, False),
        "Seguro": ("2028-05-10", "review", None, True),
        "Seguro nuevo": ("2029-05-10", "proposed", None, False),
    }
    # Le avisa a quien lo reemplazó. Caro, que es de quien es el documento, la ve sin aviso.
    states = {row["title"]: (row["status"], row["alert"]) for row in seen(world, caro, company)}
    assert states["Seguro"] == ("review", False)
    clock[0] = date(2028, 5, 10)
    assert "2028-05-10" not in alerts(world, caro, company)
    review(world, ana, company, after["Seguro"]["id"])
    assert "2028-05-10" in alerts(world, caro, company)


def test_a_search_that_was_cut_can_be_done_again(
    world: World, ai: FakeAI, clock: list[date], monkeypatch: pytest.MonkeyPatch
) -> None:
    ana, caro = world.person("ana"), world.person("caro")
    company = world.company(ana, caro)
    with monkeypatch.context() as cut:
        cut.setattr("app.documents.find_dates", lambda *_: None)
        upload(world, ana, company)

    def document() -> dict:
        [row] = world.client.get(f"{company.url}/documents", headers=ana.headers).json()
        return row

    assert (document()["status"], document()["dates_status"]) == ("ready", "searching")
    fail_interrupted()
    assert document()["dates_status"] == "failed"
    url = f"{company.url}/documents/{document()['id']}/dates"
    assert world.client.post(url, headers=caro.headers).status_code == 403
    assert world.client.post(url, headers=ana.headers).status_code == 202
    assert [fragment["content"] for fragment in ai.seen_for_dates] == [END]
    ai.seen_for_dates = None  # Otra vez no la busca: ya está.
    assert world.client.post(url, headers=ana.headers).status_code == 202
    assert ai.seen_for_dates is None
    assert (document()["dates_status"], len(seen(world, ana, company))) == ("ready", 1)


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "proposed"},
        {"due_on": None},
        {"due_on": "1999-12-31"},
        {"title": "  "},
        {"title": "x" * 121},
        {"notice_days": -1},
        {"notice_days": 366},
    ],
)
def test_rejects_nonsense(world: World, clock: list[date], changes: dict) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    upload(world, ana, company)
    before = seen(world, ana, company)
    assert review(world, ana, company, before[0]["id"], **changes).status_code == 422
    assert seen(world, ana, company) == before
