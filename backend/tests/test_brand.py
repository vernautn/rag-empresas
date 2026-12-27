"""Los Word y los PDF con la imagen de la empresa."""

from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from app import company_brand
from app.brand import WHITE, Brand, BrandData, _contrast, color_over, text_color
from app.company_brand import _SAMPLE
from app.extraction import PNG
from app.pdf import render_file
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, USER_B
from tests.helpers import FakeSupabase, make_member

URL = f"/companies/{COMPANY_A}/brand"
DATA = {
    "legal_name": "Papelera Norte S.A.",
    "tax_number": "30-00000000-0",
    "address": "Av. Imaginaria 1234",
    "phone": "0341 555-0000",
    "email": "ventas@example.com",
    "website": "papelera.example",
    "footer": "Documento interno",
    "color": "#1f4e9c",
    "font": "arial",
}


@pytest.fixture(autouse=True)
def here(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin abrir un proceso por logo: eso se prueba en test_sandbox.py."""
    monkeypatch.setattr(company_brand, "isolated", lambda read, *args: read(*args))


def logo(width: int = 60, height: int = 20, format: str = "PNG", **options: object) -> bytes:
    output = BytesIO()
    Image.new("RGB", (width, height), "red").save(output, format, **options)
    return output.getvalue()


def save(client: TestClient, data: dict = DATA, image: bytes | None = None, name="logo.png"):
    files = {"logo": (name, image)} if image else {"nada": (None, "")}
    return client.put(URL, data=data, files=files, headers=AUTH_A)


def texts(docx: bytes) -> str:
    """El encabezado, el cuerpo y el pie de un Word, sin sus etiquetas."""
    document = Document(BytesIO(docx))
    section = document.sections[0]
    parts = (section.header, document, section.footer)
    paragraphs = (p for part in parts for p in part._element.iter(qn("w:p")))
    return "\n".join("".join(t.text for t in p.iter(qn("w:t"))) for p in paragraphs)


@pytest.mark.parametrize("color", ["#ffffff", "#ffe94d", "#777777", "#1f4e9c", "#000000"])
def test_any_color_can_be_read(color: str) -> None:
    assert _contrast(text_color(color), WHITE) >= 4.5
    assert _contrast(color_over(color), color) >= 4.5
    assert text_color("#1f4e9c") == "#1f4e9c"  # Si ya se lee, no se toca.


@pytest.mark.parametrize("format", ["docx", "pdf"])
def test_without_a_brand_nothing_changes(format: str) -> None:
    before = render_file(_SAMPLE, format)
    assert company_brand.brand_or_none(BrandData(), None) is None
    if format == "docx":
        names = ZipFile(BytesIO(before)).namelist()
        assert not [name for name in names if "header" in name or "footer" in name]
    else:
        assert "Página 1" in PdfReader(BytesIO(before)).pages[0].extract_text()


@pytest.mark.parametrize("format", ["docx", "pdf"])
def test_everything_configured_is_in_the_file(format: str) -> None:
    content = render_file(_SAMPLE, format, Brand(BrandData(**DATA), logo()))
    if format == "docx":
        text = texts(content)
        assert any("media/" in name for name in ZipFile(BytesIO(content)).namelist())
        styles = Document(BytesIO(content)).styles
        assert str(styles["Title"].font.color.rgb) == str(styles["Heading 1"].font.color.rgb)
        assert (str(styles["Title"].font.color.rgb), styles["Normal"].font.name) == ("1F4E9C", "Arial")
    else:
        [page] = PdfReader(BytesIO(content)).pages
        assert len(page.images) == 1
        text = page.extract_text()
    for value in DATA.values():
        if value not in ("#1f4e9c", "arial"):
            assert value in text
    assert "Página 1" in text


@pytest.mark.parametrize(("width", "height"), [(2000, 50), (50, 2000), (300, 300)])
def test_the_logo_keeps_its_shape(width: int, height: int) -> None:
    brand = Brand(BrandData(), logo(width, height))
    document = Document(BytesIO(render_file(_SAMPLE, "docx", brand)))
    [(drawn_width, drawn_height)] = [
        (int(e.get("cx")), int(e.get("cy")))
        for e in document.sections[0].header._element.iter()
        if e.tag.endswith("}extent")
    ]
    assert drawn_width / drawn_height == pytest.approx(width / height, rel=0.01)
    assert drawn_width <= Cm(5) and drawn_height <= Cm(1.6)


def test_what_is_written_is_only_text() -> None:
    code = "<b>=SUMA(1)</b> { PAGE } &amp; <script>"
    brand = Brand(BrandData(legal_name=code, footer=code))
    word, pdf = (render_file(_SAMPLE, format, brand) for format in ("docx", "pdf"))
    assert texts(word).count(code) == 2
    assert PdfReader(BytesIO(pdf)).pages[0].extract_text().count(code) == 2
    assert BrandData(legal_name=" a\n\tb\x00 ").legal_name == "a b"


def test_a_file_uses_todays_brand(client: TestClient, db: FakeSupabase) -> None:
    assert client.get(URL, headers=AUTH_A).json()["has_logo"] is False
    photo = Image.new("RGB", (60, 20), "red")
    camera = photo.getexif()
    camera[0x010F] = "Camara Inventada"
    raw = BytesIO()
    photo.save(raw, "JPEG", exif=camera)
    assert save(client, image=raw.getvalue(), name="foto.jpg").status_code == 204
    saved = client.get(URL, headers=AUTH_A).json()
    assert saved == DATA | {"has_logo": True}
    [path] = db.files
    assert path.startswith(f"{COMPANY_A}/logo-") and path.endswith(".png")
    image = client.get(f"{URL}/logo", headers=AUTH_A)
    assert image.headers["content-type"] == PNG
    assert b"Camara" not in image.content  # Es una imagen nueva, y no la que subieron.

    # Sin mandar otro, queda. Con otro, el anterior se borra.
    assert save(client, DATA | {"legal_name": "Otra S.A."}).status_code == 204
    assert list(db.files) == [path]
    assert save(client, image=logo()).status_code == 204
    [second] = db.files
    assert second != path
    assert save(client, DATA | {"remove_logo": "true"}).status_code == 204
    assert (db.files, client.get(f"{URL}/logo", headers=AUTH_A).status_code) == ({}, 404)


def test_the_sample_does_not_save_anything(client: TestClient, db: FakeSupabase) -> None:
    files = {"logo": ("logo.png", logo())}
    for format in ("docx", "pdf"):
        url = f"{URL}/sample?format={format}"
        response = client.post(url, data=DATA, files=files, headers=AUTH_A)
        assert response.status_code == 200, response.text
        assert len(response.content) > 1000
    assert (db.tables["company_brand"], db.files) == ([], {})

    save(client, image=logo())  # Con uno ya guardado, el ejemplo lo usa.
    pdf = client.post(f"{URL}/sample?format=pdf", files={"nada": (None, "")}, headers=AUTH_A)
    assert len(PdfReader(BytesIO(pdf.content)).pages[0].images) == 1


def test_a_logo_that_cannot_be_read_does_not_stop_the_file(
    client: TestClient, db: FakeSupabase
) -> None:
    save(client, image=logo())
    db.files.clear()
    brand = company_brand.load_brand(db, COMPANY_A)
    assert (brand.logo, brand.data.legal_name) == (None, "Papelera Norte S.A.")
    assert "Papelera Norte" in texts(render_file(_SAMPLE, "docx", brand))


@pytest.mark.parametrize(
    ("name", "content", "status"),
    [
        ("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>", 415),
        ("logo.png", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>", 415),
        ("logo.png", b"%PDF-1.4", 415),
        ("logo.pdf", b"%PDF-1.4", 415),
        ("logo.png", b"\x89PNG\r\n\x1a\nroto", 422),
        ("logo.png", b"\x89PNG\r\n\x1a\n" + bytes(2 * 1024 * 1024), 413),
        ("logo.png", b"\x89PNG\r\n\x1a\n" + bytes(5 * 1024 * 1024), 413),
    ],
    ids=["svg", "svg renombrado", "pdf renombrado", "pdf", "roto", "2 MB", "5 MB"],
)
def test_rejects_what_is_not_an_image(
    client: TestClient, db: FakeSupabase, name: str, content: bytes, status: int
) -> None:
    for response in (
        save(client, image=content, name=name),
        client.post(f"{URL}/sample", files={"logo": (name, content)}, headers=AUTH_A),
    ):
        assert response.status_code == status
        assert "logo" in response.json()["detail"] or status == 422
    assert (db.tables["company_brand"], db.files) == ([], {})


@pytest.mark.parametrize(
    "change", [{"color": "red"}, {"color": "#12345"}, {"font": "comic"}, {"footer": "x" * 201}]
)
def test_rejects_nonsense(client: TestClient, db: FakeSupabase, change: dict) -> None:
    assert save(client, DATA | change).status_code == 422
    assert db.tables["company_brand"] == []


def test_only_admins(client: TestClient, db: FakeSupabase) -> None:
    def statuses() -> set[int]:
        return {
            client.request(method, URL + path, data=DATA, headers=AUTH_B).status_code
            for method, path in (("GET", ""), ("PUT", ""), ("GET", "/logo"), ("POST", "/sample"))
        }

    assert statuses() == {404}  # De otra empresa: ni sabe que existe.
    db.tables["company_members"].append(make_member(COMPANY_A, USER_B, "A", "member"))
    assert statuses() == {403}
    assert db.tables["company_brand"] == []
