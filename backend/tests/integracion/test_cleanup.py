import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.integracion.world import World, connect


def test_deletes_everything_even_if_the_test_fails(
    client: TestClient, sql: psycopg.Connection
) -> None:
    world = World(client, sql)

    def left() -> tuple:
        mine = f"%{world.tag}%"
        return sql.execute(
            "select (select count(*) from auth.users where email like %s),"
            " (select count(*) from public.companies where name like %s),"
            " (select count(*) from public.plans where id like %s),"
            " (select count(*) from storage.objects where split_part(name, '/', 1) = %s)",
            (mine, mine, mine, company.id),
        ).fetchone()

    with pytest.raises(ZeroDivisionError), world:
        ana = world.person("ana")
        company = world.company(ana)
        world.upload(ana, company, "contrato.txt", world.folder(ana, company, "Privada"))
        world.limit(company, "questions", quota=3, used=1)
        assert left() == (1, 1, 1, 1)
        raise ZeroDivisionError

    assert left() == (0, 0, 0, 0)


def test_does_not_delete_what_others_created(client: TestClient, sql: psycopg.Connection) -> None:
    with World(client, sql) as other:
        eva = other.person("eva")
        company = other.company(eva)
        other.upload(eva, company, "contrato.txt")
        before = other.stored(company)

        with World(client, sql) as world:
            world.join(company, world.person("ana"))

        assert other.stored(company) == before


def test_the_connection_cannot_be_diverted(monkeypatch: pytest.MonkeyPatch) -> None:
    """libpq completa con variables PG* lo que no se le dice, y alguna gana aunque se le diga."""
    for name, value in {
        "PGHOSTADDR": "192.0.2.1",  # Una dirección reservada, que no es de nadie.
        "PGHOST": "192.0.2.1",
        "PGPORT": "1",
        "PGSERVICE": "otra",
        "PGOPTIONS": "-c search_path=otro",
        "PGSSLMODE": "verify-full",
    }.items():
        monkeypatch.setenv(name, value)

    with connect() as connection:
        assert connection.info.hostaddr in ("127.0.0.1", "::1")
        assert connection.execute("show search_path").fetchone() != ("otro",)
