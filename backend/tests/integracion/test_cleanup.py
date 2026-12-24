import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.integracion.world import World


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
