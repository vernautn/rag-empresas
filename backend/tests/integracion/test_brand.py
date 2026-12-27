"""La imagen de cada empresa en sus archivos, con la base y el depósito de verdad."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
from io import BytesIO

from docx import Document
from pypdf import PdfReader

from tests.helpers import FakeAI, make_image
from tests.integracion.race import held, start
from tests.integracion.world import WORD, Company, Person, World


def logos(world: World, company: Company) -> list[str]:
    query = "select name from storage.objects where name like %s"
    return [name for (name,) in world.sql.execute(query, (f"{company.id}/logo-%",))]


def download(world: World, person: Person, url: str) -> tuple[str, int]:
    """El encabezado del Word, y cuántas imágenes tiene la primera hoja del PDF."""
    files = {}
    for format in ("docx", "pdf"):
        response = world.client.get(f"{url}?format={format}", headers=person.headers)
        assert response.status_code == 200, response.text
        files[format] = BytesIO(response.content)
    header = Document(files["docx"]).sections[0].header
    text = "\n".join(cell.text for table in header.tables for cell in table._cells)
    return text.strip(), len(PdfReader(files["pdf"]).pages[0].images)


def test_files_follow_the_brand_of_their_company(world: World, ai: FakeAI) -> None:
    ana, caro, eva = (world.person(name) for name in ("ana", "caro", "eva"))
    company, foreign = world.company(ana, caro), world.company(eva)
    ai.file = WORD
    urls = {}
    for person, place in ((caro, company), (eva, foreign)):
        world.upload(person, place, "precios.txt")
        urls[person.id] = world.ask(person, place).json()["file"]["path"]
    assert download(world, caro, urls[caro.id]) == ("", 0)

    world.brand(ana, company, "Papelera Norte S.A.")
    # Uno que ya estaba armado la lleva, y también para quien no administra.
    assert download(world, caro, urls[caro.id]) == ("Papelera Norte S.A.", 1)
    assert download(world, eva, urls[eva.id]) == ("", 0)

    world.brand(ana, company, "Papelera Sur S.A.", logo="ninguno")
    assert download(world, caro, urls[caro.id]) == ("Papelera Sur S.A.", 0)
    world.brand(ana, company, "")
    [logo] = logos(world, company)
    world.db.storage.from_("documents").remove([logo])  # Se perdió: el archivo sale igual.
    assert download(world, caro, urls[caro.id]) == ("", 0)


def test_only_the_current_logo_is_kept(world: World) -> None:
    ana, beto = world.person("ana"), world.person("beto")
    company = world.company(ana)
    world.join(company, beto, "admin")
    world.brand(ana, company, "Primera")
    [first] = logos(world, company)
    world.brand(beto, company, "Segunda")
    [second] = logos(world, company)
    assert first != second

    # Los dos a la vez: queda uno, y es el que figura.
    with ThreadPoolExecutor() as pool, held(world.sql, "company_brand", 2):
        calls = [partial(world.brand, person, company, "A la vez") for person in (ana, beto)]
        saved = start(pool, calls)
    for future in saved:
        future.result()
    world.brand(ana, company, "Al final", logo="el que está")
    current = "select logo_path from public.company_brand where company_id = %s"
    assert logos(world, company) == [world.one(current, company.id)]


def test_the_logo_is_private(world: World) -> None:
    ana, caro, eva = (world.person(name) for name in ("ana", "caro", "eva"))
    company = world.company(ana, caro)
    world.company(eva)
    world.brand(ana, company, "Papelera Norte S.A.")
    before = world.stored(company)

    changes = {"data": {"legal_name": "Otra"}, "files": {"logo": ("logo.png", make_image())}}
    for person, status in ((caro, 403), (eva, 404)):
        for method, path, options in (
            ("GET", "", {}),
            ("GET", "/logo", {}),
            ("PUT", "", changes),
            ("POST", "/sample", changes),
        ):
            url = f"{company.url}/brand{path}"
            response = world.client.request(method, url, headers=person.headers, **options)
            assert response.status_code == status, (method, path)
            assert "Papelera" not in response.text
    assert world.stored(company) == before
