"""Encontrar los vencimientos de un documento y comprobar que las fechas sean ciertas."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import date_finder
from app.ai import AIError, FoundDate
from app.date_text import calculated_dates, dates_in
from tests.conftest import AUTH_A, COMPANY_A
from tests.helpers import FakeAI, FakeSupabase, make_pdf

URL = f"/companies/{COMPANY_A}/documents"
END = "El contrato vence el 01/03/2028."


@pytest.fixture(autouse=True)
def today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(date_finder, "today", lambda: date(2027, 1, 15))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("vence el 03/04/2027", ["2027-04-03"]),  # El día va primero.
        ("vence el 3-4-27", ["2027-04-03"]),
        ("hasta el 1° de marzo de 2028.", ["2028-03-01"]),
        ("primero de enero de 2030", ["2030-01-01"]),
        ("a los 15 días del mes de setiembre del año 2027", ["2027-09-15"]),
        ("15 de MARZO,\n2028 o 12-dic-2027", ["2027-12-12", "2028-03-15"]),
        ("2027-06-30", ["2027-06-30"]),
        ("31/02/2027, 31 de junio de 2027 y 05/13/2027", []),
        ("CUIT 30-12345678-9, $ 1.450.000, 10.12.13.14, exp. 12/05/20271", []),
        ("vence el 31 de diciembre", []),  # Falta el año.
    ],
)
def test_reads_written_dates(text: str, expected: list[str]) -> None:
    assert sorted(map(str, dates_in(text))) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("24 meses desde el 01/03/2026", "2028-03-01"),
        ("veinticuatro (24) meses a partir del 1 de marzo de 2026", "2028-03-01"),
        ("treinta y seis meses desde el 1/1/2027", "2030-01-01"),
        ("avisar 60 días antes del 01/03/2028", "2028-01-01"),
        ("un mes desde el 31/01/2027", "2027-02-28"),
        ("un año desde el 29/02/2028", "2029-02-28"),
        ("24 meses desde el 01/03/2026, con aviso 60 días antes", "2028-01-01"),
        ("10 días hábiles desde el 01/03/2027", None),
        ("24 meses desde la firma", None),
    ],
)
def test_calculates_the_others(text: str, expected: str | None) -> None:
    found = set(map(str, calculated_dates(text)))
    assert expected in found if expected else not found


def upload(client: TestClient, content: str | bytes, name: str = "a.txt", **data: str) -> str:
    content = content.encode() if isinstance(content, str) else content
    response = client.post(URL, files={"file": (name, content)}, data=data, headers=AUTH_A)
    assert response.status_code == 202, response.text
    return response.json()["id"]


def proposal(quote: str, day: str, start_quote: str = "", title: str = "Vence") -> FoundDate:
    return FoundDate(title=title, quote=quote, start_quote=start_quote, date=day)


def test_keeps_only_what_the_document_says(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    term = "El plazo es de 24 meses."
    start = "Empieza el 01/06/2026."
    past = "El anterior venció el 01/03/2025."
    same = "La garantía dura 24 meses desde el 01/05/2027."
    working = "Hay 10 días hábiles desde el 01/03/2027."
    text = f"{END}\nEl aviso va 60 días antes del 01/03/2028.\n{term}\n{same}\n{past}\n{working}"
    ai.dates = [
        proposal(f"«{END}»", "2028-03-01", title="  Vence\nel contrato  "),
        proposal("El aviso va 60 días antes del 01/03/2028.", "2027-12-31"),  # Contó un día menos.
        proposal(term, "2028-06-01", start),
        proposal(same, "2029-05-01", same),
        # De acá para abajo, ninguna sirve.
        proposal("El contrato vence el 01/03/2029.", "2029-03-01"),  # No lo dice.
        proposal(END, "2028-01-03"),  # Dio vuelta el día y el mes.
        proposal(END, "2028-04-01"),
        proposal(term, "2028-06-01", "Empieza el 01/06/2027."),
        proposal(term, "2028-06-01"),  # Falta de dónde se cuenta.
        proposal(past, "2025-03-01"),
        proposal(working, "2027-03-11"),
        proposal(END, "pronto"),
        proposal("vence el 01/03/2028", "2028-03-01"),  # La misma otra vez.
        proposal("", "2028-03-01"),
    ]
    upload(client, make_pdf(start, text.replace("\n", " ")), "a.pdf")
    rows = db.tables["document_dates"]
    keys = ("due_on", "title", "quote", "start_quote", "calculated", "page_number", "status")
    assert [tuple(row[key] for key in keys) for row in rows] == [
        ("2028-03-01", "Vence el contrato", END, None, False, 2, "proposed"),
        (
            "2028-01-01",
            "Vence",
            "El aviso va 60 días antes del 01/03/2028.",
            None,
            True,
            2,
            "proposed",
        ),
        ("2028-06-01", "Vence", term, start, True, 2, "proposed"),
        ("2029-05-01", "Vence", same, None, True, 2, "proposed"),
    ]
    [document] = client.get(URL, headers=AUTH_A).json()
    assert (document["dates_status"], document["more_dates"]) == ("ready", False)


def test_stops_at_twenty_and_says_so(client: TestClient, ai: FakeAI, db: FakeSupabase) -> None:
    lines = [f"La cuota {n} vence el {n}/03/2027." for n in range(1, 26)]
    ai.dates = [proposal(line, f"2027-03-{n:02}") for n, line in enumerate(lines, 1)]
    upload(client, "\n".join(lines))
    assert len(db.tables["document_dates"]) == 20
    assert client.get(URL, headers=AUTH_A).json()[0]["more_dates"]


def test_sends_only_the_parts_with_dates(
    client: TestClient, ai: FakeAI, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload(client, "No dice cuándo. Tiene 3 baños y sale $ 100.")
    assert ai.seen_for_dates is None  # Ni se le pregunta.
    assert db.tables["documents"][0]["dates_status"] == "ready"

    # Una planilla con mil fechas: primero, lo que habla de un vencimiento.
    monkeypatch.setattr(date_finder, "MAX_CHARS", 3_000)
    sales = [f"0{n % 9 + 1}/02/2027;Venta de tornillos {n}" for n in range(300)]
    upload(client, "\n".join(["Fecha;Detalle", *sales, f"01/03/2027;{END}"]), "ventas.csv")
    sent = [fragment["content"] for fragment in ai.seen_for_dates]
    assert sum(map(len, sent)) <= 3_000
    assert END in sent[-1] and "tornillos 0" in sent[0]
    assert db.tables["documents"][1]["more_dates"]


def test_if_it_fails_the_document_is_ready_anyway(
    client: TestClient, ai: FakeAI, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise AIError("IA saturada", temporary=True)

    working = ai.find_dates
    monkeypatch.setattr(ai, "find_dates", fail)
    document = upload(client, END)
    [seen] = client.get(URL, headers=AUTH_A).json()
    assert (seen["status"], seen["dates_status"]) == ("ready", "failed")
    assert db.used["documents"] == 1

    monkeypatch.setattr(ai, "find_dates", working)
    ai.dates = [proposal(END, "2028-03-01")]
    for _ in range(2):  # La segunda no hace nada: ya las buscó.
        assert client.post(f"{URL}/{document}/dates", headers=AUTH_A).status_code == 202
        assert len(db.tables["document_dates"]) == 1
    assert client.get(URL, headers=AUTH_A).json()[0]["dates_status"] == "ready"


def test_a_new_version_keeps_what_did_not_change(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    insurance = "El seguro vence el 10/05/2027."
    notice = "Hay que avisar antes del 01/02/2028."
    fee = "La oferta vence el 02/02/2027."
    old = upload(client, "\n".join([END, insurance, notice, fee]))
    states = {
        "contrato": (END, "2028-03-01", "confirmed"),
        "seguro": (insurance, "2027-05-10", "confirmed"),
        "aviso": (notice, "2028-02-01", "confirmed"),
        "oferta": (fee, "2027-02-02", "dismissed"),
        "sin ver": (fee, "2027-02-02", "proposed"),
    }
    base = {"company_id": COMPANY_A, "document_id": old, "start_quote": None, "calculated": False}
    db.tables["document_dates"] = [
        base
        | {"id": n, "title": title, "quote": quote, "due_on": day, "found_on": day}
        | {"status": status, "page_number": None, "review_by": None}
        for n, (title, (quote, day, status)) in enumerate(states.items(), 1)
    ]
    # Una persona la había corregido: tiene que seguir corregida.
    db.tables["document_dates"][0]["due_on"] = "2028-03-05"

    insurance_now = "El seguro vence el 10/05/2028."
    notice_now = "Se avisa por correo antes del 1 de febrero de 2028."
    ai.dates = [
        proposal(END, "2028-03-01"),
        proposal(insurance_now, "2028-05-10"),
        proposal(notice_now, "2028-02-01"),
        proposal(fee, "2027-02-02"),
    ]
    upload(client, make_pdf(fee, END, insurance_now, notice_now), "a.pdf", replaces=old)
    [new] = [document["id"] for document in db.tables["documents"]]
    assert new != old
    rows = {row["title"]: row for row in db.tables["document_dates"] if row["title"] != "Vence"}
    assert {row["document_id"] for row in db.tables["document_dates"]} == {new}
    assert {
        title: (row["due_on"], row["status"], row["page_number"]) for title, row in rows.items()
    } == {
        "contrato": ("2028-03-05", "confirmed", 2),
        "seguro": ("2027-05-10", "review", None),
        "aviso": ("2028-02-01", "confirmed", 4),  # Dicha con otras palabras.
        "oferta": ("2027-02-02", "dismissed", 1),
    }
    assert rows["aviso"]["quote"] == notice_now
    [proposed] = [row for row in db.tables["document_dates"] if row["title"] == "Vence"]
    assert (proposed["due_on"], proposed["status"]) == ("2028-05-10", "proposed")
