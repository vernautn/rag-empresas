"""Lo que comparten `backup.py` y `restore.py`: los datos para conectarse, la base y el depósito.

En el depósito queda:

    archivos/<empresa>/<documento>    Uno por documento, para todas las copias.
    copias/<fecha>/<parte>.sql.gz     La base de ese momento.
    copias/<fecha>/inventario.json    Lo último que se guarda: sin él, la copia no vale.

Lo que escriben estos programas queda en los registros de GitHub: nunca ponen nombres de archivos,
direcciones ni lo que contestó otro programa, que podría incluirlos.
"""

import json
import os
import re
import subprocess
import sys
import traceback
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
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
# En el orden en que se restauran.
DUMPS = {
    "roles": ("--role-only",),
    "estructura": (),
    "datos": DATA,
    "migraciones-estructura": HISTORY,
    "migraciones-datos": (*HISTORY, *DATA),
}
INVENTORY = "inventario.json"
# Qué se muestra según lo que contestó el otro programa. Vale la primera que aparezca.
REASONS = {
    r"docker daemon|docker API": "Docker no está prendido",
    r"AccessDenied|InvalidAccessKeyId|SignatureDoesNotMatch|Forbidden": "no aceptó las claves",
    r"NoSuchBucket|directory not found": "no existe esa carpeta",
    r"QuotaExceeded|no space left": "no queda lugar",
    r"password authentication failed|tenant or user not found": "no aceptó la contraseña",
    r"connection refused|no such host|could not translate|unreachable|time(d )?out": "no responde",
    r"server version mismatch": "la base es de una versión más nueva que el programa",
    r"immutable file modified": "un archivo que no debía cambiar cambió",
    r"authenticate decrypted|bad password|not an encrypted file": "está dañado o fue alterado",
    r"permission denied for|must be owner": "a ese usuario de la base le faltan permisos",
    r"already exists|duplicate key": "ya tenía datos",
}


class BackupError(Exception):
    """El mensaje se puede mostrar en un registro."""


class SafeSettings(BaseSettings):
    # Sin mostrar lo recibido: el error de un dato que falta incluiría los demás.
    model_config = SettingsConfigDict(hide_input_in_errors=True, extra="ignore")


class Supabase(SafeSettings):
    database_url: SecretStr = Field(min_length=1)
    files_endpoint: str = Field(min_length=1)  # Los archivos, por el acceso S3 de Supabase.
    files_region: str = Field(min_length=1)
    files_key_id: SecretStr = Field(min_length=1)
    files_secret: SecretStr = Field(min_length=1)


class Depot(SafeSettings):
    """Dónde se guardan las copias: cualquier servicio que hable S3."""

    store_endpoint: str = Field(min_length=1)
    store_bucket: str = Field(min_length=1)
    store_key_id: SecretStr = Field(min_length=1)
    store_secret: SecretStr = Field(min_length=1)
    # Cifra todo. Sin ella las copias no se pueden abrir, y nadie la puede recuperar.
    password: SecretStr = Field(min_length=32)


def read_settings[T: SafeSettings](kind: type[T], prefix: str, file: Path | None = None) -> T:
    """De las variables de entorno que empiezan así o, si no están, de ese archivo."""
    try:
        # "sig": el Bloc de notas puede agregar una marca invisible al principio.
        return kind(_env_prefix=prefix, _env_file=file, _env_file_encoding="utf-8-sig")
    except ValidationError as error:
        names = ", ".join(sorted(f"{prefix}{e['loc'][0]}".upper() for e in error.errors()))
        raise BackupError(f"Faltan datos, o no sirven: {names}.") from None


def report(failed: str, action: Callable[[], str]) -> None:
    """Muestra el resultado o termina en error, sin nada que no se pueda mostrar."""
    try:
        print(action())
    except BackupError as error:
        sys.exit(f"{failed} {error}")
    except Exception as error:  # Su mensaje sí podría tenerlo.
        place = traceback.extract_tb(error.__traceback__)[-1]
        where = f"{type(error).__name__} en {Path(place.filename).name}:{place.lineno}"
        sys.exit(f"{failed} Error del programa: {where}.")


@dataclass
class Part:
    """Una parte de la base, y lo que se fue viendo al leerla."""

    rows: Counter[str] = field(default_factory=Counter)  # Por tabla.
    files: set[str] = field(default_factory=set)  # Los que nombra: tienen que estar guardados.
    downloaded: int = 0


def read_database[T](
    supabase: Supabase, use: Callable[[str, Iterator[bytes], Part], T]
) -> list[T]:
    """Lee todas las partes a la vez. `use` recibe el nombre, las líneas y lo que se va viendo."""

    def read(name: str) -> T:
        part = Part()
        return use(name, _watch(_dump(supabase, DUMPS[name]), part, DATA[0] in DUMPS[name]), part)

    with ThreadPoolExecutor() as executor:
        return list(executor.map(read, DUMPS))


def _dump(supabase: Supabase, options: tuple[str, ...]) -> Iterator[bytes]:
    remote = f"--remote={supabase.database_url.get_secret_value()}"
    command = (*SUPABASE, "db", "dump", remote, *options, "--workdir", str(ROOT))
    # La CLI de Supabase deja cambiar su configuración con variables: acá vale la del proyecto.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("SUPABASE_", "PG"))}
    with running("No se pudo leer la base", command, env | {"DO_NOT_TRACK": "1"}) as process:
        yield from process.stdout


def _watch(lines: Iterable[bytes], part: Part, has_data: bool) -> Iterator[bytes]:
    """Deja pasar el volcado y anota cuántas filas tiene cada tabla y qué archivos nombra."""
    table, columns, line = None, [], b""
    for line in lines:
        yield line
        part.downloaded += len(line)
        text = line.rstrip(b"\r\n")
        if not has_data:
            continue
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
                part.files |= _needed_files(table, row)
    if has_data and line.strip() != b"RESET ALL;":
        raise BackupError("La base llegó cortada.")


def _needed_files(table: str, row: dict[str, str]) -> set[str]:
    if table == "storage.objects":
        return {row["name"]} if row["bucket_id"] == BUCKET else set()
    # Uno que falló, o que todavía se está subiendo, puede no tenerlo. Si está, figura en la otra.
    return {row["storage_path"]} if row["status"] not in ("failed", "uploading") else set()


class Store:
    """El depósito, a través de rclone: lo que entra se cifra y lo que sale se descifra."""

    def __init__(self, depot: Depot, supabase: Supabase | None = None) -> None:
        """`supabase` hace falta solo para copiar o restaurar archivos."""
        self._bucket = f"deposito:{depot.store_bucket}"
        self._env = _s3(
            "DEPOSITO", depot.store_endpoint, "auto", depot.store_key_id, depot.store_secret
        )
        if supabase:
            self._env |= _s3(
                "SUPABASE",
                supabase.files_endpoint,
                supabase.files_region,
                supabase.files_key_id,
                supabase.files_secret,
            )
        # rclone la pide disimulada. No la protege: es solo el formato en que la lee.
        password = depot.password.get_secret_value().encode()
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
            *("copy", f"supabase:{BUCKET}", "cifrado:archivos"),
            # Un documento no cambia nunca: si el tamaño es otro, algo anda mal.
            *("--immutable", "--size-only"),
            *("--use-json-log", "--stats", "24h", "--stats-log-level", "NOTICE"),
            log=True,
        )
        [*_, stats] = [json.loads(line)["stats"] for line in log.splitlines() if b'"stats"' in line]
        return stats["transfers"], stats["bytes"]

    def require_supabase_files(self) -> None:
        """Que se pueda entrar, aunque todavía no haya nada."""
        self._run("No se pudo entrar a los archivos de Supabase", "lsf", "supabase:")

    def restore_files(self, names: Collection[str]) -> None:
        if not names:  # Con la lista vacía, rclone no filtra: los tomaría todos.
            return
        self._run(
            "No se pudieron subir los archivos",
            *("copy", "cifrado:archivos", f"supabase:{BUCKET}", "--files-from-raw", "-"),
            "--ignore-times",  # La base restaurada ya los nombra, y parecería que están.
            content=_lines(names),
        )

    def inventories(self) -> dict[str, str]:
        """El de cada copia válida, por fecha."""
        found = (re.fullmatch(rf"copias/([^/]+)/{INVENTORY}", name) for name in self.sizes())
        return {match[1]: match[0] for match in found if match}

    def sizes(self) -> dict[str, int]:
        """Todo lo que hay."""
        problem = "No se pudo leer el depósito"
        listed = self._run(problem, "lsjson", "cifrado:", "--recursive", "--files-only")
        return {file["Path"]: file["Size"] for file in json.loads(listed)}

    def older_than(self, days: int) -> set[str]:
        """Lo guardado hace al menos esos días, según el reloj del depósito."""
        age = ("--use-server-modtime", "--min-age", f"{days}d")
        listed = self._run(
            "No se pudo leer el depósito", "lsf", "cifrado:", "--recursive", "--files-only", *age
        )
        return set(listed.decode().splitlines())

    def hashes(self, names: Collection[str], remote: str = "cifrado:") -> dict[str, str]:
        """Las huellas de esos archivos, leyéndolos enteros. Los que no están, no figuran."""
        if not names:  # Como en `restore_files`.
            return {}
        listed = self._run(
            "No se pudo comprobar lo guardado",
            *("hashsum", "sha256", remote, "--download", "--files-from-raw", "-"),
            content=_lines(names),
        )
        return {line[66:]: line[:64] for line in listed.decode().splitlines()}

    def read(self, name: str) -> bytes:
        return self._run("No se pudo leer la copia", "cat", f"cifrado:{name}")

    def read_inventories(self, names: Collection[str]) -> list[dict]:
        """Todos de una vez: cada uno ocupa una línea."""
        if not names:  # Como en `restore_files`.
            return []
        found = self._run(
            "No se pudieron leer las copias",
            *("cat", "cifrado:", "--files-from-raw", "-"),
            content=_lines(names),
        )
        return [json.loads(line) for line in found.splitlines()]

    def delete(self, names: Collection[str]) -> None:
        if not names:  # Como en `restore_files`: acá borraría todo.
            return
        self._run(
            "No se pudo borrar",
            *("delete", "cifrado:", "--files-from-raw", "-", "--max-delete", str(len(names))),
            content=_lines(names),
        )

    def save(self, name: str, content: Iterable[bytes]) -> None:
        self._run("No se pudo guardar en el depósito", "rcat", f"cifrado:{name}", content=content)

    def _run(
        self, problem: str, *arguments: str, content: Iterable[bytes] = (), log: bool = False
    ) -> bytes:
        # Con los que trae rclone, avisar que el depósito está lleno le lleva varios minutos.
        retries = ("--retries", "2", "--low-level-retries", "4")
        return run_container(problem, (RCLONE, *retries, *arguments), self._env, content, log=log)


def _lines(names: Iterable[str]) -> list[bytes]:
    return [f"{name}\n".encode() for name in names]


def _s3(
    remote: str, endpoint: str, region: str, key_id: SecretStr, secret: SecretStr
) -> dict[str, str]:
    options = {
        "TYPE": "s3",
        "PROVIDER": "Other",
        "ENDPOINT": from_container(endpoint),
        "REGION": region,
        "ACCESS_KEY_ID": key_id.get_secret_value(),
        "SECRET_ACCESS_KEY": secret.get_secret_value(),
        "FORCE_PATH_STYLE": "true",
        "NO_CHECK_BUCKET": "true",  # Si no existe es un error: no lo crea.
    }
    return {f"RCLONE_CONFIG_{remote}_{name}": value for name, value in options.items()}


def from_container(address: str) -> str:
    """Adentro de un contenedor, esta computadora se llama de otra forma."""
    return re.sub(r"(?<![\w.-])(127\.0\.0\.1|localhost)(?![\w.-])", "host.docker.internal", address)


def run_container(
    problem: str,
    command: tuple[str, ...],
    env: dict[str, str],
    content: Iterable[bytes] = (),
    *,
    log: bool = False,
) -> bytes:
    """Lo que contestó el programa o, con `log`, lo que fue informando."""
    # Solo los nombres: Docker toma los valores de acá. En el comando los vería cualquiera.
    names = [part for name in env for part in ("--env", name)]
    host = ("--add-host", "host.docker.internal:host-gateway")  # En Linux no viene.
    docker = ("docker", "run", "--rm", "--interactive", *host, *names)
    with running(problem, (*docker, *command), os.environ | env) as process:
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
            answer = log.read().decode(errors="replace")
            found = (reason for text, reason in REASONS.items() if re.search(text, answer, re.I))
            raise BackupError(f"{problem}: {next(found, f'código {code}')}.")
