"""Copia de seguridad: la base y los archivos, cifrados antes de salir de esta computadora.

    python -m scripts.backup

Los datos para conectarse salen de variables de entorno: ver `Settings`. En el depósito queda:

    archivos/<empresa>/<documento>    Uno por documento, para todas las copias.
    copias/<fecha>/<parte>.sql.gz     La base de ese momento.
    copias/<fecha>/inventario.json    Lo último que se guarda: sin él, la copia no vale.

Lo que escribe queda en los registros de GitHub: nunca pone nombres de archivos, direcciones ni lo
que contestó otro programa, que podría incluirlos.
"""

import json
import os
import re
import subprocess
import sys
import time
import traceback
import zlib
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from itertools import chain
from pathlib import Path
from tempfile import TemporaryFile

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import BACKEND
from app.documents import BUCKET

ROOT = BACKEND.parent
SUPABASE = ("node", str(ROOT / "node_modules" / "supabase" / "dist" / "supabase.js"))
RCLONE = (
    "rclone/rclone:1.76.1"
    "@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134"
)
HISTORY = ("--schema", "supabase_migrations")  # Qué migraciones tiene: aparte, no viene.
DATA = ("--data-only", "--use-copy")
DUMPS = {
    "roles": ("--role-only",),
    "estructura": (),
    "datos": DATA,
    "migraciones-estructura": HISTORY,
    "migraciones-datos": (*HISTORY, *DATA),
}
INVENTORY = "inventario.json"
ATTEMPTS = 3
WAIT_SECONDS = 20
# Lo único que se muestra de lo que contestan los otros programas.
KNOWN_ERRORS = re.compile(
    r"AccessDenied|InvalidAccessKeyId|SignatureDoesNotMatch|NoSuchBucket|QuotaExceeded"
    r"|no space left on device|connection refused|no such host|i/o timeout"
    r"|password authentication failed|could not translate host name|tenant or user not found"
    r"|server version mismatch|immutable file modified"
    r"|cannot connect to the docker daemon|failed to connect to the docker API",
    re.IGNORECASE,
)


class BackupError(Exception):
    """Falló la copia. El mensaje se puede mostrar en un registro."""


class Settings(BaseSettings):
    # Sin mostrar lo recibido: el error de un dato que falta incluiría los demás.
    model_config = SettingsConfigDict(env_prefix="BACKUP_", hide_input_in_errors=True)

    database_url: SecretStr = Field(min_length=1)
    source_endpoint: str = Field(min_length=1)  # Los archivos, por el acceso S3 de Supabase.
    source_region: str = Field(min_length=1)
    source_key_id: SecretStr = Field(min_length=1)
    source_secret: SecretStr = Field(min_length=1)
    store_endpoint: str = Field(min_length=1)  # El depósito, que también habla S3.
    store_bucket: str = Field(min_length=1)
    store_key_id: SecretStr = Field(min_length=1)
    store_secret: SecretStr = Field(min_length=1)
    # Cifra todo. Sin ella las copias no se pueden abrir, y nadie la puede recuperar.
    password: SecretStr = Field(min_length=32)


@dataclass
class Part:
    """Una parte de la base, y lo que se fue viendo al guardarla."""

    rows: Counter[str] = field(default_factory=Counter)  # Por tabla.
    files: set[str] = field(default_factory=set)  # Los que nombra: tienen que estar guardados.
    downloaded: int = 0
    size: int = 0  # Ya comprimida.
    sha256: str = ""


def main() -> None:
    try:
        settings = Settings()
    except ValidationError as error:
        names = ", ".join(sorted(f"BACKUP_{e['loc'][0]}".upper() for e in error.errors()))
        sys.exit(f"Faltan datos para la copia, o no sirven: {names}.")
    try:
        print(make_backup(settings))
    except BackupError as error:
        sys.exit(f"La copia falló y no vale. {error}")
    except Exception as error:  # El mensaje podría tener algo que no se puede mostrar.
        place = traceback.extract_tb(error.__traceback__)[-1]
        where = f"{type(error).__name__} en {Path(place.filename).name}:{place.lineno}"
        sys.exit(f"La copia falló y no vale. Error del programa: {where}.")


def make_backup(settings: Settings) -> str:
    """Devuelve el resumen."""
    store = Store(settings)
    store.require_same_password()
    known = last_inventory(store).get("files", {})

    # Archivos, base y otra vez archivos: así entran los que se subieron mientras tanto.
    added, downloaded = store.add_files()
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(WAIT_SECONDS)
        folder = f"copias/{datetime.now(UTC):%Y-%m-%dT%H%M%SZ}"
        database = save_database(settings, store, folder)
        count, size = store.add_files()
        added += count
        downloaded += size + sum(part.downloaded for part in database.values())
        sizes = store.sizes()
        needed = {f"archivos/{name}" for part in database.values() for name in part.files}
        missing = needed - sizes.keys()
        if not missing:
            break
        # Puede ser uno que todavía se estaba subiendo, o que se borró justo en el medio.
    else:
        raise BackupError(f"Documentos de la base sin su archivo: {len(missing)}.")

    files = {name: known[name] for name in needed & known.keys()}
    # Se vuelve a leer lo guardado: comprueba que llegó entero y que se abre con la clave.
    hashes = store.hashes([*database, *(needed - files.keys())])
    if any(hashes[name] != part.sha256 for name, part in database.items()):
        raise BackupError("Lo guardado no es igual a la base.")
    files |= {
        name: {"size": sizes[name], "sha256": hashes[name]} for name in needed - files.keys()
    }
    rows = {table: n for part in database.values() for table, n in part.rows.items()}
    inventory = {
        "database": {n: {"size": p.size, "sha256": p.sha256} for n, p in database.items()},
        "rows": rows,
        "files": files,
    }
    store.save(f"{folder}/{INVENTORY}", [json.dumps(inventory, sort_keys=True).encode()])
    return (
        f"Copia {folder.removeprefix('copias/')} lista: {sum(rows.values())} filas de {len(rows)}"
        f" tablas, y {len(files)} archivos ({added} agregados)."
        f" Se bajaron {downloaded / 1_000_000:.1f} MB de Supabase."
    )


def last_inventory(store: "Store") -> dict:
    """El de la última copia válida. Vacío si todavía no hay ninguna."""
    valid = [name for name in store.sizes() if re.fullmatch(rf"copias/[^/]+/{INVENTORY}", name)]
    return json.loads(store.read(max(valid))) if valid else {}


def save_database(settings: Settings, store: "Store", folder: str) -> dict[str, Part]:
    """Cada parte, con el nombre con que quedó."""

    def save(name: str) -> tuple[str, Part]:
        part, path = Part(), f"{folder}/{name}.sql.gz"
        lines = dump(settings, DUMPS[name])
        if "--data-only" in DUMPS[name]:
            lines = read_rows(lines, part)
        store.save(path, compress(lines, part))  # Del volcado al depósito, sin tocar el disco.
        return path, part

    with ThreadPoolExecutor() as executor:
        return dict(executor.map(save, DUMPS))


def dump(settings: Settings, options: tuple[str, ...]) -> Iterator[bytes]:
    """Las líneas de una parte de la base."""
    remote = f"--remote={settings.database_url.get_secret_value()}"
    command = (*SUPABASE, "db", "dump", remote, *options, "--workdir", str(ROOT))
    # La CLI de Supabase deja cambiar su configuración con variables: acá vale la del proyecto.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("SUPABASE_", "PG"))}
    with running("No se pudo leer la base", command, env | {"DO_NOT_TRACK": "1"}) as process:
        yield from process.stdout


def read_rows(lines: Iterable[bytes], part: Part) -> Iterator[bytes]:
    """Deja pasar el volcado y anota cuántas filas tiene cada tabla y qué archivos nombra."""
    table, columns, line = None, [], b""
    for line in lines:
        yield line
        text = line.rstrip(b"\r\n")
        if table is None:
            if header := re.fullmatch(rb'COPY "(\w+)"\."(\w+)" \((.+)\) FROM stdin;', text):
                table = f"{header[1].decode()}.{header[2].decode()}"
                columns = re.findall(r'"([^"]+)"', header[3].decode())
                part.rows[table] += 0  # También las vacías.
        elif text == rb"\.":
            table = None
        else:
            part.rows[table] += 1
            if table in ("storage.objects", "public.documents"):
                row = dict(zip(columns, text.decode().split("\t"), strict=True))
                part.files |= needed_files(table, row)
    if line.strip() != b"RESET ALL;":
        raise BackupError("La base llegó cortada.")


def needed_files(table: str, row: dict[str, str]) -> set[str]:
    if table == "storage.objects":
        return {row["name"]} if row["bucket_id"] == BUCKET else set()
    # Uno que falló pudo no llegar a subirse. Si está, figura en la otra tabla.
    return {row["storage_path"]} if row["status"] != "failed" else set()


def compress(lines: Iterable[bytes], part: Part) -> Iterator[bytes]:
    packer, digest = zlib.compressobj(wbits=31), sha256()  # 31: en formato gzip.
    for line in chain(lines, [None]):
        block = packer.flush() if line is None else packer.compress(line)
        part.downloaded += len(line or b"")
        digest.update(block)
        part.size += len(block)
        yield block
    part.sha256 = digest.hexdigest()


class Store:
    """El depósito, a través de rclone: lo que entra se cifra y lo que sale se descifra."""

    def __init__(self, settings: Settings) -> None:
        self._bucket = f"deposito:{settings.store_bucket}"
        self._env = _s3(
            "ORIGEN",
            settings.source_endpoint,
            settings.source_region,
            settings.source_key_id,
            settings.source_secret,
        ) | _s3(
            "DEPOSITO",
            settings.store_endpoint,
            "auto",
            settings.store_key_id,
            settings.store_secret,
        )
        # rclone la pide disimulada. No la protege: es solo el formato en que la lee.
        password = settings.password.get_secret_value().encode()
        obscured = self._run("No se pudo preparar la clave", "obscure", "-", content=[password])
        self._env |= {
            "RCLONE_CONFIG_CIFRADO_TYPE": "crypt",
            "RCLONE_CONFIG_CIFRADO_REMOTE": self._bucket,
            "RCLONE_CONFIG_CIFRADO_PASSWORD": obscured.decode().strip(),
        }

    def require_same_password(self) -> None:
        """Lo cifrado con otra clave, rclone lo saltea: el depósito parecería vacío."""
        listed = [
            self._run("No se pudo abrir el depósito", "lsf", remote).splitlines()
            for remote in (self._bucket, "cifrado:")
        ]
        if len(listed[0]) != len(listed[1]):
            raise BackupError("En el depósito hay algo que no se abre con esta clave.")

    def add_files(self) -> tuple[int, int]:
        """Agrega los que faltan. Devuelve cuántos eran y cuánto se bajó de Supabase."""
        log = self._run(
            "No se pudieron copiar los archivos",
            *("copy", f"origen:{BUCKET}", "cifrado:archivos"),
            # Un documento no cambia nunca: si el tamaño es otro, algo anda mal.
            *("--immutable", "--size-only"),
            *("--use-json-log", "--stats", "24h", "--stats-log-level", "NOTICE"),
            log=True,
        )
        [*_, stats] = [json.loads(line)["stats"] for line in log.splitlines() if b'"stats"' in line]
        return stats["transfers"], stats["bytes"]

    def sizes(self) -> dict[str, int]:
        """Todo lo que hay."""
        listed = self._run(
            "No se pudo leer el depósito", "lsjson", "cifrado:", "--recursive", "--files-only"
        )
        return {file["Path"]: file["Size"] for file in json.loads(listed)}

    def hashes(self, names: list[str]) -> dict[str, str]:
        listed = self._run(
            "No se pudo comprobar lo guardado",
            *("hashsum", "sha256", "cifrado:", "--download", "--files-from-raw", "-"),
            content=[f"{name}\n".encode() for name in names],
        )
        found = {line[66:]: line[:64] for line in listed.decode().splitlines()}
        # Lo que no está, rclone lo saltea sin dar error.
        if found.keys() != set(names):
            raise BackupError("No se pudo comprobar todo lo guardado.")
        return found

    def read(self, name: str) -> bytes:
        return self._run("No se pudo leer el depósito", "cat", f"cifrado:{name}")

    def save(self, name: str, content: Iterable[bytes]) -> None:
        self._run("No se pudo guardar en el depósito", "rcat", f"cifrado:{name}", content=content)

    def _run(
        self, problem: str, *arguments: str, content: Iterable[bytes] = (), log: bool = False
    ) -> bytes:
        """Lo que contestó rclone o, con `log`, lo que fue informando."""
        # Solo los nombres: Docker toma los valores de acá. En el comando los vería cualquiera.
        env = [part for name in self._env for part in ("--env", name)]
        host = ("--add-host", "host.docker.internal:host-gateway")  # En Linux no viene.
        # Con los que trae rclone, avisar que el depósito está lleno le lleva varios minutos.
        retries = ("--retries", "2", "--low-level-retries", "4")
        docker = ("docker", "run", "--rm", "--interactive", *host, *env, RCLONE)
        with running(problem, (*docker, *retries, *arguments), os.environ | self._env) as process:
            for block in content:
                try:
                    process.stdin.write(block)
                except OSError:  # Se cortó antes de recibir todo. El motivo sale al terminar.
                    break
            with suppress(OSError):
                process.stdin.close()
            output = process.stdout.read()
            process.wait()
            process.log.seek(0)
            return process.log.read() if log else output


def _s3(
    remote: str, endpoint: str, region: str, key_id: SecretStr, secret: SecretStr
) -> dict[str, str]:
    options = {
        "TYPE": "s3",
        "PROVIDER": "Other",
        "ENDPOINT": endpoint,
        "REGION": region,
        "ACCESS_KEY_ID": key_id.get_secret_value(),
        "SECRET_ACCESS_KEY": secret.get_secret_value(),
        "FORCE_PATH_STYLE": "true",
        "NO_CHECK_BUCKET": "true",  # Si no existe es un error: no lo crea.
    }
    return {f"RCLONE_CONFIG_{remote}_{name}": value for name, value in options.items()}


@contextmanager
def running(
    problem: str, command: tuple[str, ...], env: dict[str, str]
) -> Iterator[subprocess.Popen]:
    """Corre un programa. Si falló, al salir da un error que dice qué pasó, sin lo que contestó."""
    with TemporaryFile() as log:  # Y no una tubería: si se llena sin que nadie la lea, se traba.
        try:
            process = subprocess.Popen(
                command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log
            )
        except FileNotFoundError as error:
            raise BackupError(f"{problem}: no se encontró {command[0]}.") from error
        process.log = log
        with process:
            try:
                yield process
                code = process.wait()
            finally:
                process.kill()  # Si ya terminó, no hace nada.
                with suppress(OSError):  # Taparía el error verdadero.
                    process.stdin.close()
        if code:
            log.seek(0)
            found = KNOWN_ERRORS.search(log.read().decode(errors="replace"))
            raise BackupError(f"{problem}: {found[0] if found else f'código {code}'}.")


if __name__ == "__main__":
    main()
