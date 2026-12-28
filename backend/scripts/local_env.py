"""Entorno de pruebas: una copia de Supabase en esta computadora, con datos inventados.

    python -m scripts.local_env crear    Lo crea desde cero. Si ya existía, lo borra antes.
    python -m scripts.local_env borrar   Lo borra, con todos sus datos.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import dotenv_values

from app import config
from app.config import NO_GEMINI_KEY
from app.db import get_supabase
from scripts import demo
from scripts.backup_tools import Supabase
from scripts.sample_data import load

ROOT = config.BACKEND.parent


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Entorno de pruebas en esta computadora.")
    parser.add_argument("command", choices=("crear", "borrar"), metavar="crear|borrar")
    command = parser.parse_args(arguments).command
    require_this_computer()
    supabase("stop", "--no-backup")
    if command == "crear":
        create()


def create() -> None:
    supabase("start", quiet=True)  # Al terminar muestra las claves.
    status = json.loads(supabase("status", "--output", "json", quiet=True))
    if not config.is_local(status["API_URL"]):
        sys.exit("Supabase quedó en otra computadora: no se cargó nada.")
    write_keys(status)
    config.get_settings.cache_clear()
    get_supabase.cache_clear()
    load(get_supabase(), status["DB_URL"])
    load_demo()
    print("\nListo. Cómo prender la app de pruebas: ver docs/desarrollo.md.")
    if config.get_settings().gemini_api_key.get_secret_value() == NO_GEMINI_KEY:
        print("Falta GEMINI_API_KEY en backend/.env.pruebas: sin ella no se puede preguntar.")


def load_demo() -> None:
    """Con la IA simulada, para no gastar cupo. Con la verdadera la carga scripts/demo.py."""
    os.environ["SIMULATED_AI"] = "true"
    config.get_settings.cache_clear()
    try:
        if failed := demo.load():
            sys.exit(f"No se pudieron leer los documentos de la demo: {', '.join(failed)}")
    finally:
        del os.environ["SIMULATED_AI"]
        config.get_settings.cache_clear()


def require_this_computer() -> None:
    chosen = os.environ.setdefault("APP_ENV", "pruebas")
    if chosen != "pruebas":
        sys.exit(f'Este comando es solo para pruebas, pero APP_ENV dice "{chosen}".')
    url = dotenv_values(ROOT / "backend" / ".env.pruebas").get("SUPABASE_URL")
    if url and not config.is_local(url):
        sys.exit("En backend/.env.pruebas, SUPABASE_URL es de otra computadora. No se tocó nada.")
    require_local_docker()


def require_local_docker() -> None:
    host = run("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}", quiet=True)
    # El punto es esta computadora: en su lugar puede ir la dirección de otra. Y con barras en el
    # nombre, Windows también puede terminar en otra.
    if not re.fullmatch(r"npipe:////\./pipe/[\w.-]+|unix://.+", host):
        sys.exit("Docker está usando otra computadora. No se tocó nada.")


def write_keys(status: dict[str, str]) -> None:
    url = status["API_URL"]
    backend = ROOT / "backend" / ".env.pruebas"
    # Lo que haya agregado el usuario se conserva.
    kept = {"GEMINI_API_KEY": NO_GEMINI_KEY} | {k: v for k, v in dotenv_values(backend).items() if v}
    backend_keys = kept | {
        "SUPABASE_URL": url,
        "SUPABASE_SECRET_KEY": status["SECRET_KEY"],
        "FRONTEND_ORIGIN": "http://localhost:3010",
    }
    frontend_keys = {
        "NEXT_PUBLIC_SUPABASE_URL": url,
        "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY": status["PUBLISHABLE_KEY"],
        "NEXT_PUBLIC_API_URL": "http://localhost:8010",
        "NEXT_PUBLIC_DEMO": "true",
    }
    for file, keys in (
        (backend, backend_keys),
        (ROOT / "frontend" / ".env.pruebas", frontend_keys),
    ):
        lines = ["# Entorno de pruebas. Lo escribe backend/scripts/local_env.py."]
        lines += [f"{name}={value}" for name, value in keys.items()]
        file.write_text("\n".join(lines) + "\n", encoding="utf-8")


@contextmanager
def throwaway_supabase() -> Iterator[Supabase]:
    """Otro Supabase vacío en esta computadora, al lado del de pruebas. Al salir se borra."""
    require_local_docker()
    config = (ROOT / "supabase" / "config.toml").read_text(encoding="utf-8")
    with TemporaryDirectory() as folder:
        file = Path(folder) / "supabase" / "config.toml"
        file.parent.mkdir()
        # Con otro nombre y otros puertos, y sin las migraciones: empieza sin ninguna tabla.
        config = config.replace("rag-empresas-pruebas", "rag-empresas-descartable")
        file.write_text(config.replace("port = 543", "port = 553"), encoding="utf-8")
        supabase("stop", "--no-backup", quiet=True, folder=file.parent.parent)
        try:
            supabase("start", quiet=True, folder=file.parent.parent)
            yield connection(file.parent.parent)
        finally:
            supabase("stop", "--no-backup", quiet=True, folder=file.parent.parent)


def connection(folder: Path = ROOT) -> Supabase:
    """Cómo leer la base y los archivos de un Supabase de esta computadora."""
    status = json.loads(supabase("status", "--output", "json", quiet=True, folder=folder))
    return Supabase(
        database_url=status["DB_URL"],
        files_endpoint=status["STORAGE_S3_URL"],
        files_region=status["S3_PROTOCOL_REGION"],
        files_key_id=status["S3_PROTOCOL_ACCESS_KEY_ID"],
        files_secret=status["S3_PROTOCOL_ACCESS_KEY_SECRET"],
    )


def supabase(*arguments: str, quiet: bool = False, folder: Path = ROOT) -> str:
    cli = ROOT / "node_modules" / ".bin" / ("supabase.cmd" if os.name == "nt" else "supabase")
    return run(str(cli), *arguments, "--workdir", str(folder), quiet=quiet)


def run(*command: str, quiet: bool = False) -> str:
    """Corre un programa y devuelve lo que escribió. Si falla, corta todo."""
    # La CLI de Supabase deja cambiar su configuración con variables: acá vale la del proyecto.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("SUPABASE_")}
    try:
        result = subprocess.run(
            command,
            env=env | {"DO_NOT_TRACK": "1"},
            stdout=subprocess.PIPE if quiet else None,
            encoding="utf-8",
            check=True,
        )
    except FileNotFoundError:
        sys.exit(f"No se encontró {command[0]}. Ver qué hay que instalar en docs/desarrollo.md.")
    except subprocess.CalledProcessError as error:
        sys.exit(f"Falló «{' '.join(command)}» (código {error.returncode}).")
    return (result.stdout or "").strip()


if __name__ == "__main__":
    main()
