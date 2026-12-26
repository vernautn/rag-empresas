"""Un depósito S3 de prueba, en la memoria de esta computadora."""

import json
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager

from scripts.backup import RCLONE
from scripts.local_env import supabase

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
def store(size: str = "20m") -> Iterator[Store]:
    options = ("--detach", "--rm", "--tmpfs", f"/data:size={size}")
    serve = ("serve", "s3", "/data", "--addr", ":80", "--auth-key", f"{KEY_ID},{SECRET}")
    container = docker("run", *options, RCLONE, *serve).decode().strip()
    try:
        docker("exec", container, "mkdir", f"/data/{BUCKET}")
        yield Store(container)
    finally:
        docker("rm", "--force", container)


def settings(store: Store) -> dict[str, str]:
    """Las variables de entorno para copiar la base de prueba a ese depósito."""
    status = json.loads(supabase("status", "--output", "json", quiet=True))
    return {
        "BACKUP_DATABASE_URL": status["DB_URL"],
        # rclone corre en un contenedor: para él, esta computadora se llama así.
        "BACKUP_SOURCE_ENDPOINT": status["STORAGE_S3_URL"].replace(
            "127.0.0.1", "host.docker.internal"
        ),
        "BACKUP_SOURCE_REGION": status["S3_PROTOCOL_REGION"],
        "BACKUP_SOURCE_KEY_ID": status["S3_PROTOCOL_ACCESS_KEY_ID"],
        "BACKUP_SOURCE_SECRET": status["S3_PROTOCOL_ACCESS_KEY_SECRET"],
        "BACKUP_STORE_ENDPOINT": store.endpoint,
        "BACKUP_STORE_BUCKET": BUCKET,
        "BACKUP_STORE_KEY_ID": KEY_ID,
        "BACKUP_STORE_SECRET": SECRET,
        "BACKUP_PASSWORD": PASSWORD,
    }


def docker(*arguments: str) -> bytes:
    return subprocess.run(("docker", *arguments), stdout=subprocess.PIPE, check=True).stdout
