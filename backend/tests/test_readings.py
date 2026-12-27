"""Resumir un documento entero y comparar dos."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import readings
from app.ai import AIError, Change, Point
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, USER_B
from tests.helpers import FakeAI, FakeSupabase, make_member, make_pdf

URL = f"/companies/{COMPANY_A}"
OLD = "El alquiler es de 100 pesos. El plazo es de 24 meses. Se admiten mascotas."
NEW = "El alquiler es de 150 pesos. El plazo es de 24 meses. Hay una multa del 10%."


def upload(client: TestClient, name: str, content: bytes | str) -> str:
    content = content.encode() if isinstance(content, str) else content
    files = {"file": (name, content)}
    response = client.post(f"{URL}/documents", files=files, headers=AUTH_A)
    assert response.status_code == 202, response.text
    return response.json()["id"]


def read(client: TestClient, *documents: str | dict, **body: object) -> httpx.Response:
    chosen = [d if isinstance(d, dict) else {"document_id": d} for d in documents]
    body = {"documents": chosen} | body
    return client.post(f"{URL}/readings/stream", json=body, headers=AUTH_A)


def last(response: httpx.Response) -> dict:
    assert response.status_code == 200, response.text
    return json.loads(response.text.splitlines()[-1])


def left(client: TestClient) -> int:
    return client.get(f"{URL}/readings", headers=AUTH_A).json()["left"]


def test_summarizes_every_page_and_says_where(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    contract = upload(client, "contrato.pdf", make_pdf("El alquiler es de 100", "Hay una multa"))
    ai.points = [
        Point(text="El alquiler es de 100.", fragment=1),
        Point(text="Esto no se sabe de dónde salió.", fragment=9),
        Point(text="Hay una multa.", fragment=2),
    ]
    response = read(client, contract)
    exchange = last(response)["exchange"]
    assert [f["content"] for f in ai.seen] == ["El alquiler es de 100", "Hay una multa"]
    assert exchange["question"] == "Resumí contrato.pdf"
    assert exchange["answer"] == "- El alquiler es de 100. (pág. 1)\n- Hay una multa. (pág. 2)"
    texts = [json.loads(line)["text"] for line in response.text.splitlines()[:-1]]
    assert "".join(texts) == exchange["answer"]
    assert [source["page_number"] for source in exchange["sources"]] == [1, 2]
    assert (left(client), db.used["questions"]) == (29, 0)

    # Al volver a abrirlo está igual, y el chat sigue con ese documento.
    [chat] = client.get(f"{URL}/conversations", headers=AUTH_A).json()
    assert (chat["title"], chat["document_ids"]) == ("Resumí contrato.pdf", [contract])
    [saved] = client.get(f"{URL}/conversations/{chat['id']}", headers=AUTH_A).json()
    assert saved["answer"] == exchange["answer"]


def test_reads_only_the_chosen_pages(client: TestClient, ai: FakeAI, db: FakeSupabase) -> None:
    contract = upload(client, "contrato.pdf", make_pdf("uno", "dos", "tres"))

    def pages(first: object, last: object) -> httpx.Response:
        return read(client, {"document_id": contract, "first_page": first, "last_page": last})

    exchange = last(pages(2, 3))["exchange"]
    assert [f["content"] for f in ai.seen] == ["dos", "tres"]
    assert exchange["question"] == "Resumí contrato.pdf (páginas 2 a 3)"
    ai.seen = []
    for first, final in ((3, 2), (0, 1), (1, None), (None, 1), (8, 9)):
        assert pages(first, final).status_code == 422
    note = upload(client, "nota.txt", "Sin páginas")
    whole = {"document_id": note, "first_page": 1, "last_page": 1}
    assert read(client, whole).status_code == 422
    assert (ai.seen, db.used["readings"]) == ([], 1)


def test_a_long_one_says_so_before_spending(
    client: TestClient, ai: FakeAI, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(readings, "MAX_CHARS", 50)
    contract = upload(client, "contrato.pdf", make_pdf(*["diez letra"] * 8))
    response = read(client, contract)
    assert response.status_code == 413
    assert response.json() == {
        "detail": "Tiene unas 8 páginas y puedo leer hasta 5 por pedido. Elegí un rango de páginas.",
        "too_long": {
            "readable": 5,
            "documents": [{"document_id": contract, "filename": "contrato.pdf", "pages": 8}],
        },
    }
    assert "unas 7 páginas" in read(
        client, {"document_id": contract, "first_page": 2, "last_page": 99}
    ).json()["detail"]
    note = upload(client, "nota.txt", "palabra " * 10)
    alone = read(client, note).json()
    assert alone["detail"].endswith("Dividilo en archivos más chicos.")
    assert alone["too_long"]["documents"][0]["pages"] is None
    small = upload(client, "chico.pdf", make_pdf("uno", "dos"))
    both = read(client, small, contract).json()["detail"]
    assert both.startswith("Entre los dos tienen unas 10 páginas")
    assert (ai.seen, db.used["readings"]) == ([], 0)
    assert db.tables["conversation_exchanges"] == []

    last(read(client, {"document_id": contract, "first_page": 1, "last_page": 5}))
    assert (len(ai.seen), db.used["readings"]) == (5, 1)


@pytest.mark.parametrize("lost", ["un fragmento", "una parte"])
def test_never_reads_half_a_document(
    client: TestClient, ai: FakeAI, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch, lost: str
) -> None:
    contract = upload(client, "contrato.txt", " ".join(f"palabra{n}" for n in range(600)))
    complete = db._rpc_read_whole_document

    def incomplete(**params: object) -> list[dict]:
        [row] = complete(**params)
        if lost == "un fragmento":
            row["chunks"].pop(1)
        else:
            row["chunks"][1]["content"] = row["chunks"][1]["content"][:-3]
        return [row]

    monkeypatch.setattr(db, "_rpc_read_whole_document", incomplete)
    response = read(client, contract)
    assert (response.status_code, "leer completo" in response.json()["detail"]) == (500, True)
    assert (ai.seen, db.used["readings"]) == ([], 0)


def test_what_the_ai_gets_is_all_the_text_once(client: TestClient, ai: FakeAI) -> None:
    """Los fragmentos se guardan con una parte repetida: acá va cada palabra una sola vez."""
    words = [f"palabra{n}" for n in range(900)]
    text = upload(client, "largo.txt", " ".join(words))
    last(read(client, text))
    assert " ".join(f["content"] for f in ai.seen).split() == words
    rows = [f"producto{n};{n}" for n in range(400)]
    table = upload(client, "tabla.csv", "\n".join(["Producto;Precio", *rows]))
    last(read(client, table))
    lines = "\n".join(f["content"] for f in ai.seen).splitlines()
    assert lines == ["Columnas: Producto | Precio", *(row.replace(";", " | ") for row in rows)]


def test_compares_with_the_quote_of_each_side(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    old, new = upload(client, "viejo.txt", OLD), upload(client, "nuevo.txt", NEW)
    ai.changes = [
        Change(
            kind="changed",
            text="Sube el alquiler.",
            # Con otros espacios, y con las comillas que a veces agrega la IA.
            first_quote="«El alquiler es  de 100 pesos.»",
            second_quote="El alquiler es de\n150 pesos.",
        ),
        Change(
            kind="removed",
            text="Ya no se admiten mascotas.",
            first_quote="Se admiten mascotas.",
            second_quote="",
        ),
        Change(
            kind="added", text="Hay multa.", first_quote="", second_quote="Hay una multa del 10%."
        ),
    ]
    # El más viejo va primero, sin importar cómo se eligieron.
    exchange = last(read(client, new, old))["exchange"]
    assert exchange["question"] == "Compará viejo.txt con nuevo.txt"
    assert exchange["answer"] == (
        "Son dos contratos.\n\n"
        "Cambió: Sube el alquiler.\n"
        "- viejo.txt: «El alquiler es de 100 pesos.»\n"
        "- nuevo.txt: «El alquiler es de 150 pesos.»\n\n"
        "Se sacó: Ya no se admiten mascotas.\n"
        "- viejo.txt: «Se admiten mascotas.»\n\n"
        "Se agregó: Hay multa.\n"
        "- nuevo.txt: «Hay una multa del 10%.»"
    )
    assert {source["document_id"] for source in exchange["sources"]} == {old, new}
    assert (db.used["readings"], db.used["questions"]) == (2, 0)


def test_what_the_ai_skips_is_shown_anyway(client: TestClient, ai: FakeAI) -> None:
    same = [f"La regla {n} no cambia nunca." for n in range(12)]
    old = upload(
        client,
        "viejo.pdf",
        make_pdf(" ".join([*same[:6], "Pagina 1 de 2", "Sale 100 pesos."]), " ".join(same[6:])),
    )
    new = upload(
        client,
        "nuevo.pdf",
        # Lo mismo en otro orden, con otros renglones y otras mayúsculas no es una diferencia.
        make_pdf(
            same[7].upper(),
            " ".join([*same[:7], "Sale 150 pesos.", *same[8:]]),
            "Pag. 3/3",
            "Hay multa.",
        ),
    )
    exchange = last(read(client, old, new))["exchange"]
    assert ai.only_in_one == (["Pagina 1 de 2 Sale 100 pesos."], ["Sale 150 pesos.", "Hay multa."])
    assert exchange["answer"] == (
        "Son dos contratos.\n\nAdemás, esto está en uno solo de los dos:\n"
        "- viejo.pdf, pág. 1: «Pagina 1 de 2 Sale 100 pesos.»\n"
        "- nuevo.pdf, pág. 2: «Sale 150 pesos.»\n"
        "- nuevo.pdf, pág. 4: «Hay multa.»"
    )
    assert [source["page_number"] for source in exchange["sources"]] == [1, 2, 4]

    # Lo que explicó, aunque cite solo una parte, no se repite.
    ai.changes = [
        Change(kind="changed", text="Sube.", first_quote="100 pesos", second_quote="Sale 150 pesos.")
    ]
    answer = last(read(client, old, new))["exchange"]["answer"]
    assert answer.count("Sale 1") == 1 and answer.count("Hay multa.") == 1
    assert "Cambió: Sube.\n- viejo.pdf, pág. 1: «100 pesos»" in answer


def test_lists_only_some_of_what_was_skipped(client: TestClient, ai: FakeAI) -> None:
    same = " ".join(f"La regla {n} no cambia nunca." for n in range(100))
    old = upload(client, "viejo.txt", same)
    new = upload(client, "nuevo.txt", same + "".join(f" Nueva regla {n}." for n in range(25)))
    answer = last(read(client, old, new))["exchange"]["answer"]
    assert answer.count("\n- nuevo.txt: «Nueva regla") == 20
    assert answer.endswith("\n- Y 5 frases más.")


def test_does_not_show_what_it_cannot_prove(client: TestClient, ai: FakeAI) -> None:
    old, new = upload(client, "viejo.txt", OLD), upload(client, "nuevo.txt", NEW)
    same = "El plazo es de 24 meses."
    ai.changes = [
        Change(kind=kind, text="INVENTADO", first_quote=before, second_quote=after)
        for kind, before, after in (
            ("changed", "El alquiler es de 999 pesos.", "El alquiler es de 150 pesos."),
            ("changed", "El alquiler es de 100 pesos.", ""),
            ("changed", same, same),
            ("added", "", same),
            ("removed", same, ""),
            ("added", "", "10%"),  # Muy corta para probar algo.
        )
    ]
    answer = last(read(client, old, new))["exchange"]["answer"]
    assert "INVENTADO" not in answer
    assert answer.endswith(
        "Dejé afuera 6 diferencias porque no encontré la frase exacta en los documentos."
    )


def test_says_when_they_are_equal_or_unrelated(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    old, new = upload(client, "viejo.txt", OLD), upload(client, "nuevo.txt", NEW)
    copy = upload(client, "copia.txt", OLD.replace(". ", ".\n"))
    assert "exactamente lo mismo" in last(read(client, old, copy))["exchange"]["answer"]
    assert (ai.seen, db.used["readings"]) == ([], 0)  # Para eso no hace falta la IA.

    ai.changes = []
    answer = last(read(client, old, new))["exchange"]["answer"]
    assert answer == "Son dos contratos.\n\nNo encontré diferencias en lo que dicen."
    ai.related, ai.overview = False, "No tienen nada que ver: un contrato y un menú."
    ai.changes = [
        Change(kind="removed", text="X", first_quote="Se admiten mascotas.", second_quote="")
    ]
    answer = last(read(client, old, new))["exchange"]["answer"]
    assert answer == "No tienen nada que ver: un contrato y un menú."
    assert read(client, old, old).status_code == 422
    assert read(client).status_code == read(client, old, new, copy).status_code == 422


def test_warns_about_unread_images(client: TestClient, db: FakeSupabase) -> None:
    contract = upload(client, "contrato.txt", OLD)
    db.tables["documents"][0]["unread_images"] = 3
    answer = last(read(client, contract))["exchange"]["answer"]
    assert "\n\nAtención: contrato.txt tiene 3 imágenes que no pude leer." in answer


def test_the_limit_counts_each_document(client: TestClient, ai: FakeAI, db: FakeSupabase) -> None:
    old, new = upload(client, "viejo.txt", OLD), upload(client, "nuevo.txt", NEW)
    db.quotas["readings"], db.used["readings"] = 10, 9
    response = read(client, old, new)
    assert response.status_code == 429
    detail = response.json()["detail"]
    assert "le queda 1 de 10 documentos leídos enteros por mes, y esto usa 2" in detail
    last(read(client, old))
    assert left(client) == 0
    assert "llegó al límite de 10" in read(client, old).json()["detail"]

    db.used["readings"] = 0
    ai.error = AIError("IA saturada", temporary=True)
    assert read(client, old, new).status_code == 503
    assert db.used["readings"] == 0
    ai.error, ai.broken = None, AIError("Se cortó", counts=True)
    response = read(client, old, new)
    assert last(response) == {"error": "Se cortó"}
    assert "text" in json.loads(response.text.splitlines()[0])
    assert db.used["readings"] == 2


def test_only_what_the_person_can_see(client: TestClient, ai: FakeAI, db: FakeSupabase) -> None:
    contract = upload(client, "contrato.txt", OLD)
    db.tables["company_members"].append(make_member(COMPANY_A, USER_B, "A", "member"))
    folder = {"id": "f", "company_id": COMPANY_A, "name": "P", "restricted": True, "user_ids": []}
    db.tables["folders"].append(folder)
    db.tables["documents"][0]["folder_id"] = "f"
    body = {"documents": [{"document_id": contract}]}
    response = client.post(f"{URL}/readings/stream", json=body, headers=AUTH_B)
    assert (response.status_code, ai.seen, db.used["readings"]) == (404, [], 0)
    # Cuántas quedan sí lo ve: es quien elige si gastarla.
    assert client.get(f"{URL}/readings", headers=AUTH_B).json() == {"left": 30, "quota": 30}


# --- Pedido con palabras, en el chat ---


def ask(client: TestClient, **body: object) -> dict:
    body = {"question": "Resumime el contrato"} | body
    return last(client.post(f"{URL}/questions/stream", json=body, headers=AUTH_A))["exchange"]


def test_asked_in_the_chat_it_reads_the_chosen_one(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    old, new = upload(client, "viejo.txt", OLD), upload(client, "nuevo.txt", NEW)
    ai.wants = "summary"
    exchange = ask(client, document_ids=[new])
    assert (exchange["question"], exchange["offer"]) == ("Resumime el contrato", None)
    assert exchange["answer"] == "- Punto 1."
    assert [source["document_id"] for source in exchange["sources"]] == [new]
    assert (db.used["questions"], db.used["readings"]) == (1, 1)
    ai.wants = "comparison"
    assert "Son dos contratos." in ask(client, document_ids=[old, new])["answer"]
    assert (db.used["questions"], db.used["readings"]) == (2, 3)


def test_without_knowing_which_it_offers_them(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    old = upload(client, "viejo.txt", OLD)
    ai.wants = "comparison"
    assert "hacen falta dos" in ask(client)["answer"]
    new = upload(client, "nuevo.txt", NEW)
    for task, text in (("summary", "¿Cuál querés"), ("comparison", "")):
        ai.wants = task
        exchange = ask(client, document_ids=None if text else [old])
        if text:
            assert text in exchange["answer"]
            assert exchange["offer"] == {
                "task": "summary",
                "documents": [
                    {"document_id": old, "filename": "viejo.txt"},
                    {"document_id": new, "filename": "nuevo.txt"},
                ],
            }
    assert db.used["readings"] == 0


def test_asked_in_the_chat_a_long_one_is_explained(
    client: TestClient, ai: FakeAI, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload(client, "contrato.txt", OLD)
    monkeypatch.setattr(readings, "MAX_CHARS", 20)
    ai.wants = "summary"
    assert "puedo leer hasta" in ask(client)["answer"]
    assert db.used["readings"] == 0
