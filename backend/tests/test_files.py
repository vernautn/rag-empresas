from datetime import datetime
from io import BytesIO

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader

from app import file_requests
from app.chunking import split_text, without_overlap
from app.files import (
    Block,
    Column,
    ExcelContent,
    GeneratedFile,
    Row,
    Sheet,
    WordContent,
)
from app.pdf import render_pdf
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A
from tests.helpers import FakeAI, FakeSupabase

LABELS = {1: "Facturas.pdf, pág. 1", 2: "Facturas.pdf, pág. 2"}


def excel(rows: list[Row], total: bool = True, title: str = "Facturas") -> ExcelContent:
    columns = [
        Column(name="Número", type="text", total=False),
        Column(name="Fecha", type="date", total=False),
        Column(name="Importe", type="money", total=total),
    ]
    sheet = Sheet(name="Facturas", columns=columns, rows=rows)
    return ExcelContent(title=title, summary="Listo.", sheets=[sheet])


def open_excel(content: ExcelContent):
    data = GeneratedFile(content=content, labels=LABELS).render()
    return load_workbook(BytesIO(data)).active


def test_excel_has_typed_cells_sources_and_a_formula_total() -> None:
    sheet = open_excel(
        excel(
            [
                Row(cells=["0001-07", "2026-03-05", "1200.50"], sources=[1]),
                Row(cells=["0001-08", "marzo", "300"], sources=[2, 1, 99]),
            ]
        )
    )
    assert [c.value for c in sheet[1]] == ["Número", "Fecha", "Importe", "Fuente"]
    assert [c.value for c in sheet[2]] == [
        "0001-07",
        datetime(2026, 3, 5),
        1200.5,
        "Facturas.pdf, pág. 1",
    ]
    assert sheet["B3"].value == "marzo"
    assert sheet["D3"].value == "Facturas.pdf, pág. 2\nFacturas.pdf, pág. 1"
    assert (sheet["A4"].value, sheet["C4"].value) == ("Total", "=SUM(C2:C3)")


def test_excel_preview_shows_what_the_file_has() -> None:
    content = excel(
        [
            Row(cells=["0001-07", "2026-03-05", "1200.50"], sources=[1]),
            Row(cells=["0001-08", "marzo", "1000300"], sources=[2, 1]),
            Row(cells=["0001-09"], sources=[]),
        ]
    )
    [sheet] = GeneratedFile(content=content, labels=LABELS).preview().sheets
    assert sheet.headers == ["Número", "Fecha", "Importe", "Fuente"]
    assert sheet.numeric == [False, False, True, False]
    assert sheet.rows == [
        ["0001-07", "05/03/2026", "1.200,50", "Facturas.pdf, pág. 1"],
        ["0001-08", "marzo", "1.000.300,00", "Facturas.pdf, pág. 2\nFacturas.pdf, pág. 1"],
        ["0001-09", "", "", ""],
    ]
    assert sheet.total == ["Total", "", "1.001.500,50", ""]


def test_excel_never_runs_formulas_from_documents() -> None:
    attack = '=HYPERLINK("http://malo.test","ver")'
    sheet = open_excel(excel([Row(cells=[attack, "=1+1", "#N/A"], sources=[1])]))
    assert [(c.value, c.data_type) for c in sheet[2][:3]] == [
        (attack, "s"),
        ("=1+1", "s"),
        ("#N/A", "s"),
    ]


def test_excel_skips_the_total_when_some_amount_is_not_a_number() -> None:
    rows = [
        Row(cells=["1", "", "10"], sources=[1]),
        Row(cells=["2", "", "diez"], sources=[1]),
    ]
    assert open_excel(excel(rows)).max_row == 3


def test_excel_survives_odd_names_and_uneven_rows() -> None:
    content = ExcelContent(
        title="a/b",
        summary="",
        sheets=[
            Sheet(
                name="Enero: [2026] / muy largo, más de treinta caracteres",
                columns=[Column(name="A", type="text", total=False)],
                rows=[Row(cells=["x\x00\x0b", "de más"], sources=[])],
            )
        ]
        * 2,
    )
    data = GeneratedFile(content=content, labels={}).render()
    book = load_workbook(BytesIO(data))
    assert len(book.sheetnames) == 2
    assert [c.value for c in book.worksheets[0][2]] == ["x", "de más", None]


def test_word_has_blocks_and_numbered_sources() -> None:
    blocks = [
        Block(type="heading", text="Plazos", table=[], sources=[]),
        Block(type="paragraph", text="Vence en marzo.", table=[], sources=[2]),
        Block(type="bullet", text="Sin renovación.", table=[], sources=[2, 1]),
        Block(type="table", text="", table=[["Mes", "Monto"], ["Enero"]], sources=[1]),
    ]
    content = WordContent(title="Resumen", summary="", blocks=blocks)
    data = GeneratedFile(content=content, labels=LABELS).render()
    document = Document(BytesIO(data))

    assert [p.text for p in document.paragraphs if p.text] == [
        "Resumen",
        "Plazos",
        "Vence en marzo. [1]",
        "Sin renovación. [1, 2]",
        " [2]",
        "Fuentes",
        "[1] Facturas.pdf, pág. 2",
        "[2] Facturas.pdf, pág. 1",
    ]
    preview = GeneratedFile(content=content, labels=LABELS).preview()
    assert [b.references for b in preview.blocks] == [[], [1], [1, 2], [2]]
    assert preview.sources == [LABELS[2], LABELS[1]]
    cells = [[c.text for c in row.cells] for row in document.tables[0].rows]
    assert cells == [["Mes", "Monto"], ["Enero", ""]]


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Ventas 2026", "Ventas 2026.xlsx"),
        ("Ventas_de_marzo", "Ventas de marzo.xlsx"),
        ('a/b:"c"\n', "a b c.xlsx"),
        ("..", "Archivo.xlsx"),
    ],
)
def test_filename_is_valid(title: str, expected: str) -> None:
    file = GeneratedFile(content=excel([], title=title), labels={})
    assert file.filename == expected


def pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)


def test_pdf_has_the_same_data_and_never_reads_markup() -> None:
    attack = '<font color="red">Sur</font> & Cía 日'
    rows = [Row(cells=[f"{attack} {n}", "2026-03-05", "10.5"], sources=[1]) for n in range(80)]
    file = GeneratedFile(content=excel(rows, title="Ventas <b>"), labels=LABELS)
    text = pdf_text(render_pdf(file.content.title, file.preview()))
    assert "Ventas <b>" in text
    assert text.count('<font color="red">Sur</font> & Cía ?') == 80
    assert text.count("Número") > 1  # El encabezado se repite en cada página.
    assert "840,00" in text


def test_pdf_splits_a_cell_taller_than_the_page() -> None:
    long = " ".join(f"palabra{n}" for n in range(3000))
    blocks = [
        Block(type="heading", text="Plazos", table=[], sources=[]),
        Block(type="table", text="Datos", table=[["Dato", "Detalle"], ["A", long]], sources=[1]),
    ]
    file = GeneratedFile(content=WordContent(title="T", summary="", blocks=blocks), labels=LABELS)
    text = pdf_text(render_pdf("T", file.preview()))
    assert all(f"palabra{n}" in text for n in range(3000))
    assert "[1] Facturas.pdf, pág. 1" in text


def test_overlap_between_chunks_is_removed() -> None:
    text = "\n".join(f"Factura {n} | cliente {n * 7} | {n * 13}.50" for n in range(200))
    chunks = split_text(text)
    joined = [chunks[0]]
    for previous, chunk in zip(chunks, chunks[1:]):
        joined.append(without_overlap(previous, chunk))
    assert " ".join(joined).split() == text.split()


def upload(client: TestClient, name: str, text: str) -> None:
    url = f"/companies/{COMPANY_A}/documents"
    client.post(url, files={"file": (name, text.encode())}, headers=AUTH_A)


def ask_for_file(client: TestClient) -> dict:
    url = f"/companies/{COMPANY_A}/questions"
    body = {"question": "Armame un Excel con las facturas"}
    return client.post(url, json=body, headers=AUTH_A).json()


def test_creates_saves_and_downloads_a_file(client: TestClient, ai: FakeAI) -> None:
    upload(client, "a.txt", "Factura 1")
    upload(client, "b.txt", "Factura 2")
    ai.file = excel([Row(cells=["1", "", "10"], sources=[1, 2, 2])])

    body = ask_for_file(client)
    assert body["answer"] == "Listo."
    assert body["file"]["name"] == "Facturas.xlsx"
    assert [s["filename"] for s in body["sources"]] == ["a.txt", "b.txt"]

    url = f"/companies/{COMPANY_A}/conversations/{body['conversation_id']}"
    assert client.get(url, headers=AUTH_A).json()[0]["file"] == body["file"]

    response = client.get(body["file"]["path"], headers=AUTH_A)
    assert response.status_code == 200
    assert "Facturas.xlsx" in response.headers["content-disposition"]
    assert load_workbook(BytesIO(response.content)).active["D2"].value == "a.txt\nb.txt"

    preview_path = f"{body['file']['path']}/preview"
    preview = client.get(preview_path, headers=AUTH_A).json()
    assert (preview["format"], preview["sheets"][0]["rows"][0][2]) == ("xlsx", "10,00")

    assert client.get(body["file"]["path"], headers=AUTH_B).status_code == 404
    assert client.get(preview_path, headers=AUTH_B).status_code == 404
    assert client.get(f"{url}/files/99", headers=AUTH_A).status_code == 404


def test_downloads_in_pdf(client: TestClient, ai: FakeAI) -> None:
    upload(client, "a.txt", "Factura 1")
    ai.file = excel([Row(cells=["1", "", "10"], sources=[1])])
    file = ask_for_file(client)["file"]
    assert file["formats"] == ["xlsx", "pdf"]
    response = client.get(f"{file['path']}?format=pdf", headers=AUTH_A)
    assert response.headers["content-type"] == "application/pdf"
    assert "Facturas.pdf" in response.headers["content-disposition"]
    assert "10,00" in pdf_text(response.content)
    assert client.get(f"{file['path']}?format=docx", headers=AUTH_A).status_code == 422


def test_creates_a_pdf_when_asked(client: TestClient, ai: FakeAI) -> None:
    upload(client, "a.txt", "Vence en marzo")
    block = Block(type="paragraph", text="Vence en marzo", table=[], sources=[1])
    ai.file = WordContent(title="Resumen", summary="Listo.", blocks=[block])
    ai.wants_pdf = True
    file = ask_for_file(client)["file"]
    assert (file["name"], file["formats"]) == ("Resumen.pdf", ["pdf", "docx"])
    assert "Vence en marzo" in pdf_text(client.get(file["path"], headers=AUTH_A).content)
    word = client.get(f"{file['path']}?format=docx", headers=AUTH_A).content
    assert "Vence en marzo [1]" in [p.text for p in Document(BytesIO(word)).paragraphs]


def test_receives_the_confirmed_dates_and_where_they_are(
    client: TestClient, ai: FakeAI, db: FakeSupabase
) -> None:
    upload(client, "a.txt", "Factura 1")
    upload(client, "b.txt", "El seguro vence\nel 01/03/2028. Se avisa 60 días antes.")
    a, b = (document["id"] for document in db.tables["documents"])
    dates = [
        (b, "2028-03-01", "Vence el seguro", "El seguro vence el 01/03/2028.", "confirmed"),
        (b, "2028-01-01", "Aviso", "Se avisa 60 días antes.", "confirmed"),
        (b, "2028-04-01", "Sin confirmar", "Se avisa 60 días antes.", "proposed"),
        (b, "2028-05-01", "Para revisar", "Se avisa 60 días antes.", "review"),
        (a, "2028-06-01", "Ya no lo dice", "Vence el 01/06/2028.", "confirmed"),
    ]
    keys = ("document_id", "due_on", "title", "quote", "status")
    db.tables["document_dates"] = [
        {"company_id": COMPANY_A} | dict(zip(keys, row, strict=True)) for row in dates
    ]
    ai.file = excel([Row(cells=["1", "", "10"], sources=[2])])

    ask_for_file(client)
    assert ai.due_dates == [
        {"date": "2028-01-01", "title": "Aviso", "document": "b.txt", "fragment": 2},
        {"date": "2028-03-01", "title": "Vence el seguro", "document": "b.txt", "fragment": 2},
    ]


def test_no_file_when_nothing_is_cited(client: TestClient, ai: FakeAI) -> None:
    upload(client, "a.txt", "Nada que ver")
    ai.file = excel([Row(cells=["inventado", "", ""], sources=[99])])
    body = ask_for_file(client)
    assert (body["file"], body["sources"]) == (None, [])


def test_warns_about_documents_that_do_not_fit(
    client: TestClient, ai: FakeAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(file_requests, "MAX_CHARS", 12)
    upload(client, "chico.txt", "Factura 1")
    upload(client, "grande.txt", "Factura 2 con mucho más texto")
    ai.file = excel([Row(cells=["1", "", "10"], sources=[1])])
    body = ask_for_file(client)
    assert "grande.txt" in body["answer"]
    assert "chico.txt" not in body["answer"]
    assert [f["filename"] for f in ai.seen] == ["chico.txt", "grande.txt"]
