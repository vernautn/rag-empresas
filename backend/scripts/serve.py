"""Prende la API en un entorno, cada uno en su puerto: python scripts/serve.py pruebas"""

import argparse
import os
import socket
import sys
from pathlib import Path

import uvicorn

BACKEND = Path(__file__).resolve().parent.parent
PORTS = {"pruebas": 8010, "produccion": 8000}


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Prende la API.")
    parser.add_argument("environment", choices=PORTS, metavar="pruebas|produccion")
    environment = parser.parse_args(arguments).environment
    # Si quien lo corre ya eligió un entorno, no se lo cambia por otro sin avisar.
    chosen = os.environ.setdefault("APP_ENV", environment)
    if chosen != environment:
        sys.exit(f'Este comando es para "{environment}", pero APP_ENV dice "{chosen}".')
    port = PORTS[environment]
    # Uvicorn se fija recién después de arrancar la app, que da por perdido lo que se está leyendo.
    if is_taken(port):
        sys.exit(f"Ya hay algo prendido en el puerto {port}. Si es la API, ya la podés usar.")
    uvicorn.run("app.main:app", app_dir=str(BACKEND), port=port)


def is_taken(port: int) -> bool:
    """Prueba conectarse, y no tomar el puerto: en Windows, dos programas pueden tomar el mismo."""
    with socket.socket() as probe:
        probe.settimeout(1)  # Windows tarda en decir que no hay nadie.
        return probe.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    main()
