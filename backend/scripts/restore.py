"""Restaura una copia de seguridad en un Supabase vacío, y comprueba que haya quedado igual.

    python -m scripts.restore                      La última copia.
    python -m scripts.restore 2026-12-26T210318Z   La de esa fecha.
    python -m scripts.restore --probar             En uno descartable de esta computadora, que se
                                                   borra al terminar.

Lee del archivo `backend/.env.restaurar`, o de variables de entorno, los datos del depósito,
`BACKUP_STORE_*` y `BACKUP_PASSWORD`, y los `RESTORE_*`, que dicen en qué Supabase restaurar. Con
`--probar`, esos no hacen falta. Para una emergencia, ver `docs/restaurar.md`.
"""

import argparse
import json
import re
import zlib
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from hashlib import sha256
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

from app.config import BACKEND, PRODUCTION_PROJECT
from app.documents import BUCKET
from scripts.backup_tools import (
    DUMPS,
    BackupError,
    Depot,
    Part,
    Store,
    Supabase,
    from_container,
    read_database,
    read_settings,
    report,
    run_container,
)
from scripts.local_env import throwaway_supabase

POSTGRES = (
    "postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325"
)
SETTINGS = BACKEND / ".env.restaurar"
# Un Supabase nuevo le da a la clave pública acceso a todo lo que se cree, y la copia no se lo saca:
# solo dice a quién dárselo. Sin esto, después de restaurar cualquiera podría leer las tablas.
CLOSE = "".join(
    f"alter default privileges for role postgres in schema public revoke all on {kind}"
    " from anon, authenticated, service_role;\n"
    for kind in ("tables", "sequences", "functions")
).encode()
COUNT_WHAT_IS_THERE = """
select (select count(*) from pg_catalog.pg_tables where schemaname in ('public', 'private'))
     + (select count(*) from auth.users) + (select count(*) from storage.buckets)
"""
PERMISSIONS = re.compile(
    rb"^(GRANT|REVOKE|ALTER DEFAULT PRIVILEGES|CREATE POLICY|ALTER TABLE .* ROW LEVEL SECURITY).*",
    re.MULTILINE,
)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Restaura una copia de seguridad.")
    parser.add_argument("date", nargs="?", metavar="fecha", help="si falta, la última")
    parser.add_argument("--probar", action="store_true", help="en un Supabase descartable")
    chosen = parser.parse_args(arguments)

    def run() -> str:
        depot = read_settings(Depot, "BACKUP_", SETTINGS)
        if chosen.probar:
            place = throwaway_supabase()
        else:
            place = nullcontext(read_destination())
        # Hasta comprobar la copia entera, no se crea ni se toca nada.
        copy = open_copy(Store(depot), chosen.date)
        with place as supabase:
            return restore(copy, supabase, Store(depot, supabase))

    report("La restauración falló.", run)


def read_destination() -> Supabase:
    supabase = read_settings(Supabase, "RESTORE_", SETTINGS)
    addresses = supabase.database_url.get_secret_value() + supabase.files_endpoint
    if PRODUCTION_PROJECT in unquote(addresses).lower():
        raise BackupError("Eso es producción: ahí no se restaura. Usá un proyecto nuevo.")
    return supabase


class Copy(NamedTuple):
    date: str
    inventory: dict
    parts: dict[str, bytes]  # De la base, por nombre.


def restore(copy: Copy, supabase: Supabase, store: Store) -> str:
    """Devuelve el resumen."""
    require_empty(supabase)
    store.require_supabase_files()  # Después de cargar la base, habría que empezar con otra.
    load = b"".join([CLOSE, *copy.parts.values()])
    psql(supabase, "No se pudo cargar la base, y quedó vacía", "--single-transaction", sql=load)
    saved = copy.inventory["files"].items()
    files = {name.removeprefix("archivos/"): file["sha256"] for name, file in saved}
    store.restore_files(files)

    rows = copy.inventory["rows"]
    different = differences(supabase, store, rows, files, copy.parts["estructura"])
    if different:
        raise BackupError(f"No quedó igual a la copia: {', '.join(different)}. No uses esa base.")
    return (
        f"Copia {copy.date} restaurada y comprobada: {sum(rows.values())} filas de {len(rows)}"
        f" tablas, y {len(files)} archivos."
    )


def open_copy(store: Store, date: str | None) -> Copy:
    """La de esa fecha o la última, si está todo y nadie lo cambió."""
    store.require_same_password()
    valid = store.inventories()
    if not valid:
        raise BackupError("En el depósito no hay ninguna copia que valga.")
    date = date or max(valid)
    if date not in valid:
        last = ", ".join(sorted(valid, reverse=True)[:5])
        raise BackupError(f"No hay una copia de esa fecha. Las últimas: {last}.")
    inventory = json.loads(store.read(valid[date]))
    with ThreadPoolExecutor() as pool:
        contents = pool.map(store.read, [f"copias/{date}/{name}.sql.gz" for name in DUMPS])
        packed = dict(zip(DUMPS, contents, strict=True))
    found = {f"copias/{date}/{n}.sql.gz": sha256(part).hexdigest() for n, part in packed.items()}
    hashes = {name: file["sha256"] for name, file in inventory["files"].items()}
    if found != inventory["database"] or store.hashes(hashes) != hashes:
        raise BackupError("La copia está incompleta o alterada. No se restauró nada.")
    parts = {name: zlib.decompress(part, wbits=31) for name, part in packed.items()}
    return Copy(date, inventory, parts)


def require_empty(supabase: Supabase) -> None:
    options = ("--tuples-only", "--no-align")
    found = psql(supabase, "No se pudo abrir la base", *options, sql=COUNT_WHAT_IS_THERE.encode())
    if int(found):
        raise BackupError("Esa base ya tiene datos. Solo se restaura en un Supabase recién creado.")


def psql(supabase: Supabase, problem: str, *options: str, sql: bytes) -> bytes:
    url = urlsplit(supabase.database_url.get_secret_value())
    env = {
        "PGHOST": from_container(url.hostname or ""),
        "PGPORT": str(url.port or 5432),
        "PGUSER": unquote(url.username or ""),
        "PGPASSWORD": unquote(url.password or ""),
        "PGDATABASE": url.path.removeprefix("/") or "postgres",
        "PGCONNECT_TIMEOUT": "20",
    }
    stop = ("--variable", "ON_ERROR_STOP=1")
    command = (POSTGRES, "psql", "--no-psqlrc", "--quiet", *stop, *options, "--file", "-")
    return run_container(problem, command, env, [sql])


def differences(
    supabase: Supabase, store: Store, rows: dict[str, int], files: dict[str, str], structure: bytes
) -> list[str]:
    """En qué no coincide lo restaurado con la copia. Se vuelve a leer todo del destino."""

    def read(name: str, lines: Iterator[bytes], part: Part) -> tuple[str, bytes, Part]:
        return name, b"".join(lines), part

    restored = read_database(supabase, read)
    found = {table: count for *_, part in restored for table, count in part.rows.items()}
    [now] = [content for name, content, _ in restored if name == "estructura"]
    equal = {
        # Un Supabase más nuevo puede traer tablas propias que no estaban: vacías, no cuentan.
        "las filas": Counter(found) == Counter(rows),
        "los permisos": permissions(now) == permissions(structure),
        "los archivos": store.hashes(files, f"supabase:{BUCKET}") == files,
    }
    return [what for what, is_equal in equal.items() if not is_equal]


def permissions(structure: bytes) -> list[bytes]:
    return sorted(match[0] for match in PERMISSIONS.finditer(structure))


if __name__ == "__main__":
    main()
