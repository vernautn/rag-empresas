"""Un depósito S3 de prueba, en la memoria de esta computadora."""

import json
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager

from pydantic import SecretStr

from scripts.backup_tools import RCLONE, Supabase
from scripts.local_env import connection

BUCKET = "copias"
KEY_ID, SECRET = "deposito", "clave-inventada-del-deposito"
PASSWORD = "clave inventada para cifrar las copias"


class Store:
    def __init__(self, container: str) -> None:
        self._container = container
        details = json.loads(docker("inspect", container))[0]
        self.endpoint = f"http://{details['NetworkSettings']['Networks']['bridge']['IPAddress']}:80"

    def content(self) -> bytes:
        """Todo lo guardado, con sus nombres, como lo vería quien entre al depósito."""
        return docker("exec", self._container, "tar", "-c", "/data")

    @contextmanager
    def altered(self, name: str) -> Iterator[None]:
        """Con el último byte de ese archivo cambiado. `name` es el cifrado, tal como está."""
        path = f"/data/{BUCKET}/{name}"
        saved = docker("exec", self._container, "cat", path)
        write = ("exec", "--interactive", self._container, "sh", "-c", f"cat > {path}")
        docker(*write, content=saved[:-1] + bytes([saved[-1] ^ 1]))
        try:
            yield
        finally:
            docker(*write, content=saved)


@contextmanager
def store(size: str = "20m") -> Iterator[Store]:
    options = ("--detach", "--rm", "--tmpfs", f"/data:size={size}")
    serve = ("serve", "s3", "/data", "--addr", ":80", "--auth-key", f"{KEY_ID},{SECRET}")
    container = docker("run", *options, RCLONE, *serve).decode().strip()
    try:
        docker("exec", container, "mkdir", f"/data/{BUCKET}")
        yield Store(container)
    finally:
        docker("rm", "--force", container)


def variables(prefix: str, supabase: Supabase) -> dict[str, str]:
    """Las variables de entorno para conectarse a ese Supabase."""
    return {
        f"{prefix}{name.upper()}": value.get_secret_value() if type(value) is SecretStr else value
        for name, value in supabase
    }


def settings(store: Store) -> dict[str, str]:
    """Las variables de entorno para copiar la base de prueba a ese depósito."""
    return variables("BACKUP_SOURCE_", connection()) | {
        "BACKUP_STORE_ENDPOINT": store.endpoint,
        "BACKUP_STORE_BUCKET": BUCKET,
        "BACKUP_STORE_KEY_ID": KEY_ID,
        "BACKUP_STORE_SECRET": SECRET,
        "BACKUP_PASSWORD": PASSWORD,
    }


def docker(*arguments: str, content: bytes = b"") -> bytes:
    command = ("docker", *arguments)
    return subprocess.run(command, input=content, stdout=subprocess.PIPE, check=True).stdout
