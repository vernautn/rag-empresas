"""Copia de seguridad: la base y los archivos, cifrados antes de salir de esta computadora.

    python -m scripts.backup

Lee las variables de entorno `BACKUP_SOURCE_*` (qué Supabase) y las del depósito, `BACKUP_STORE_*` y
`BACKUP_PASSWORD`. Qué guarda y dónde: ver `backup_tools.py`.
"""

import json
import time
import zlib
from collections.abc import Iterator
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


def main() -> None:
    report("La copia falló y no vale.", make_backup)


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
        date = f"{datetime.now(UTC):%Y-%m-%dT%H%M%SZ}"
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
    store.save(f"copias/{date}/{INVENTORY}", [json.dumps(inventory, sort_keys=True).encode()])
    return (
        f"Copia {date} lista: {sum(rows.values())} filas de {len(rows)} tablas, y {len(files)}"
        f" archivos ({added} agregados). Se bajaron {downloaded / 1_000_000:.1f} MB de Supabase."
    )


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
    main()
