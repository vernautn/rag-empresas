"""Prende la API en un entorno, cada uno en su puerto: python scripts/serve.py pruebas"""

import argparse
import os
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
    uvicorn.run("app.main:app", app_dir=str(BACKEND), port=PORTS[environment])


if __name__ == "__main__":
    main()
