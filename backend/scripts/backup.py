"""Copia de seguridad: la base y los archivos, cifrados antes de salir de esta computadora.

    python -m scripts.backup               Hace una y borra las viejas.
    python -m scripts.backup --controlar   Solo mira que la última sea reciente.

Lee las variables de entorno `BACKUP_SOURCE_*` (qué Supabase) y las del depósito, `BACKUP_STORE_*` y
`BACKUP_PASSWORD`. Para controlar alcanzan las del depósito. Qué guarda y dónde: `backup_tools.py`.
"""

import argparse
import json
import sys
import time
import zlib
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from hashlib import sha256
from itertools import chain

from scripts.backup_tools import (
    INVENTORY,
    BackupError,
    Depot,
    Part,
    Store,
    Supabase,
    read_database,
    read_settings,
    report,
)

ATTEMPTS = 3
WAIT_SECONDS = 20
DATE = "%Y-%m-%dT%H%M%SZ"  # En UTC, y ordenadas como texto quedan ordenadas por fecha.
DAYS, MONTHS = 30, 12  # Cuántas se conservan: la última de cada día y la última de cada mes.
# Lo más nuevo no se borra nunca: el depósito puede tener bloqueado borrarlo durante 14 días, para
# que quien robe la clave no se quede con todas las copias.
LOCKED_DAYS = 15
MAX_HOURS = 36


def main(arguments: Sequence[str] = ()) -> None:
    parser = argparse.ArgumentParser(description="Hace una copia de seguridad.")
    parser.add_argument("--controlar", action="store_true", help="solo mira que haya una reciente")
    if parser.parse_args(arguments).controlar:
        report("Las copias no están al día.", check_age)
        return
    report("La copia falló y no vale.", make_backup)
    report("La copia quedó bien, pero no se pudieron borrar las viejas.", prune)


def make_backup() -> str:
    """Devuelve el resumen."""
    supabase = read_settings(Supabase, "BACKUP_SOURCE_")
    store = Store(read_settings(Depot, "BACKUP_"), supabase)
    store.require_same_password()
    previous = store.inventories()
    known = json.loads(store.read(previous[max(previous)]))["files"] if previous else {}

    # Archivos, base y otra vez archivos: así entran los que se subieron mientras tanto.
    added, downloaded = store.add_files()
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(WAIT_SECONDS)
        date = datetime.now(UTC).strftime(DATE)
        database, parts = save_database(supabase, store, date)
        count, size = store.add_files()
        added += count
        downloaded += size + sum(part.downloaded for part in parts)
        sizes = store.sizes()
        needed = {f"archivos/{name}" for part in parts for name in part.files}
        missing = needed - sizes.keys()
        if not missing:
            break
        # Puede ser uno que todavía se estaba subiendo, o que se borró justo en el medio.
    else:
        raise BackupError(f"Documentos de la base sin su archivo: {len(missing)}.")

    files = {name: known[name] for name in needed & known.keys()}
    new = needed - files.keys()
    # Se vuelve a leer lo guardado: comprueba que llegó entero y que se abre con la clave.
    hashes = store.hashes([*database, *new])
    if hashes.keys() != {*database, *new} or not database.items() <= hashes.items():
        raise BackupError("Lo guardado no es igual a lo que se leyó.")
    files |= {name: {"size": sizes[name], "sha256": hashes[name]} for name in new}
    rows = {table: count for part in parts for table, count in part.rows.items()}
    inventory = {"database": database, "rows": rows, "files": files}
    store.save(f"copias/{date}/{INVENTORY}", [json.dumps(inventory).encode() + b"\n"])
    return (
        f"Copia {date} lista: {sum(rows.values())} filas de {len(rows)} tablas, y {len(files)}"
        f" archivos ({added} agregados). Se bajaron {downloaded / 1_000_000:.1f} MB de Supabase."
    )


def prune() -> str:
    """Borra las copias que ya no toca conservar, y los archivos que ninguna otra necesita."""
    store = Store(read_settings(Depot, "BACKUP_"))
    valid = store.inventories()
    by_day, by_month = ({date[:length]: date for date in sorted(valid)} for length in (10, 7))
    kept = {*list(by_day.values())[-DAYS:], *list(by_month.values())[-MONTHS:]}
    removable = store.older_than(LOCKED_DAYS)
    kept |= {date for date, inventory in valid.items() if inventory not in removable}
    needed = {valid[date] for date in kept}
    inventories = store.read_inventories(needed)
    needed |= {name for i in inventories for part in ("database", "files") for name in i[part]}
    stored = store.sizes().keys()
    if len(inventories) != len(kept) or not needed <= stored:
        raise BackupError("A alguna de las que quedan le falta algo. No se borró nada.")
    # Primero los inventarios: si esto se corta en el medio, ninguna a medias parece buena.
    store.delete([valid[date] for date in valid.keys() - kept])
    extra = {n for n in removable - needed if n.startswith(("archivos/", "copias/"))}
    store.delete(extra - set(valid.values()))
    files = sum(name.startswith("archivos/") for name in extra)
    old = len(valid) - len(kept)
    return f"Quedan {len(kept)} copias. Se borraron {old} viejas y {files} archivos sin uso."


def check_age() -> str:
    store = Store(read_settings(Depot, "BACKUP_"))
    store.require_same_password()
    valid = store.inventories()
    if not valid:
        raise BackupError("No hay ninguna que valga.")
    age = datetime.now(UTC) - datetime.strptime(max(valid), DATE).replace(tzinfo=UTC)
    hours = round(age.total_seconds() / 3600)
    if hours > MAX_HOURS:
        raise BackupError(f"La última que vale es de hace {hours} horas.")
    return f"La última copia es de hace {hours} horas. En total hay {len(valid)}."


def save_database(supabase: Supabase, store: Store, date: str) -> tuple[dict[str, str], list[Part]]:
    """Devuelve la huella de cada parte y lo que tenía."""

    def save(name: str, lines: Iterator[bytes], part: Part) -> tuple[str, str, Part]:
        digest = sha256()

        def packed() -> Iterator[bytes]:
            packer = zlib.compressobj(wbits=31)  # En formato gzip.
            for line in chain(lines, [None]):
                block = packer.flush() if line is None else packer.compress(line)
                digest.update(block)
                yield block

        path = f"copias/{date}/{name}.sql.gz"
        store.save(path, packed())  # Del volcado al depósito, sin tocar el disco.
        return path, digest.hexdigest(), part

    saved = read_database(supabase, save)
    return {path: digest for path, digest, _ in saved}, [part for *_, part in saved]


if __name__ == "__main__":
    main(sys.argv[1:])
