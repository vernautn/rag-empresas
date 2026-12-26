"""Pedidos que se cruzan de verdad y siempre en el mismo punto, sin depender de la suerte."""

from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Event, Lock
from time import monotonic, sleep

import httpx
import psycopg

from tests.helpers import FakeAI

SECONDS = 7  # La base corta un pedido que espera más de 8.


def start(pool: ThreadPoolExecutor, calls: list[Callable[[], httpx.Response]]) -> list[Future]:
    barrier = Barrier(len(calls))

    def run(call: Callable[[], httpx.Response]) -> httpx.Response:
        barrier.wait(SECONDS)
        return call()

    return [pool.submit(run, call) for call in calls]


@contextmanager
def held(sql: psycopg.Connection, table: str, count: int) -> Iterator[None]:
    """Nadie escribe en esa tabla hasta que haya `count` pedidos esperando. Ahí siguen todos juntos.

    Leer sí se puede: si la app mirara si hay lugar y anotara después, todos verían el mismo lugar.
    """
    with sql.transaction():
        sql.execute(f"lock table public.{table} in share mode")
        yield
        query = "select count(distinct pid) from pg_locks where not granted"
        assert wait_until(lambda: sql.execute(query).fetchone() == (count,)), (
            f"No llegaron {count} pedidos a la vez a {table}"
        )


def wait_until(condition: Callable[[], bool], seconds: float = SECONDS) -> bool:
    deadline = monotonic() + seconds
    while not condition():
        if monotonic() > deadline:
            return False
        sleep(0.02)
    return True


class Pause:
    """Frena los pedidos en un paso de la IA hasta que el test los suelta. Después puede fallar."""

    def __init__(self, ai: FakeAI, step: str, error: Exception | None = None) -> None:
        self.arrived = 0
        self._lock, self._open = Lock(), Event()
        original = getattr(ai, step)

        def paused(*arguments: object) -> object:
            with self._lock:
                self.arrived += 1
            assert self._open.wait(4 * SECONDS), f"El test nunca soltó {step}"
            if error:
                raise error
            return original(*arguments)

        setattr(ai, step, paused)

    def wait_for(self, count: int) -> None:
        assert wait_until(lambda: self.arrived == count), f"Llegaron {self.arrived} a la IA"

    def release(self) -> None:
        self._open.set()
