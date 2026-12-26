"""Las pruebas que corren en GitHub: que nada falle en silencio y que no lleguen claves verdaderas."""

import re
import subprocess
from pathlib import Path

import yaml

from app.config import PRODUCTION_PROJECT

ROOT = Path(__file__).resolve().parent.parent.parent
TEXT = (ROOT / ".github" / "workflows" / "pruebas.yml").read_text(encoding="utf-8")
WORKFLOW = yaml.load(TEXT, yaml.BaseLoader)  # Deja todo como texto: si no, "on" sería True.
JOBS = WORKFLOW["jobs"].values()
STEPS = [step for job in JOBS for step in job["steps"]]
COMMANDS = [line for step in STEPS for line in step.get("run", "").splitlines()]

REAL_KEYS = re.compile(
    r"AIza[\w-]{35}|AQ\.[\w-]{20}|sb_secret_[\w-]{20}|eyJ[\w-]+\.eyJ[\w-]+\.|-BEGIN [A-Z ]*PRIVATE KEY-"
)


def test_every_push_runs_everything() -> None:
    push = {"branches": ["**"], "paths-ignore": ["**/*.md"]}
    assert WORKFLOW["on"] == {"push": push}
    # El renglón entero: con algo agregado, como "|| true", ya no es el mismo.
    for command in (
        ".venv/bin/python -m pytest",
        "npm test",
        "npx tsc --noEmit",
        "npm run lint",
        ".venv/bin/python -m scripts.local_env crear",
        ".venv/bin/python -m pytest tests/integracion",
        "npm run build:pruebas",
        "npm run e2e",
    ):
        assert command in COMMANDS


def test_a_failure_is_never_hidden() -> None:
    assert "continue-on-error" not in TEXT
    assert not [line for line in COMMANDS if re.search(r"\|\||;|&|set \+", line)]
    assert WORKFLOW["defaults"]["run"] == {"shell": "bash"}
    assert not [step for step in STEPS if "shell" in step]
    assert not [job for job in JOBS if "if" in job]
    # Lo único con condición es guardar lo que ayuda a entender la falla.
    [evidence] = [step for step in STEPS if "if" in step]
    assert evidence["if"] == "failure()"
    assert evidence["with"]["path"] == "frontend/test-results"
    assert evidence["with"]["retention-days"] == "3"


def test_a_new_push_cancels_the_previous_run() -> None:
    assert WORKFLOW["concurrency"] == {
        "group": "pruebas-${{ github.ref }}",
        "cancel-in-progress": "true",
    }
    assert all(int(job["timeout-minutes"]) <= 20 for job in JOBS)


def test_outside_tools_have_an_exact_version() -> None:
    uses = re.findall(r"uses: (.+)", TEXT)
    assert len(uses) == len([step for step in STEPS if "uses" in step])
    for action in uses:
        assert re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", action)
    assert all(re.fullmatch(r"ubuntu-\d\d\.\d\d", job["runs-on"]) for job in JOBS)
    versions = [v for s in STEPS for k, v in s.get("with", {}).items() if k.endswith("-version")]
    assert len(versions) == 2
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", version) for version in versions)
    assert not [line for line in COMMANDS if re.search(r"npm .*\b(install|i|add)\b", line)]


def test_it_has_no_keys_nor_extra_permissions() -> None:
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert not [job for job in JOBS if "permissions" in job]
    [checkout] = [step for step in STEPS if "actions/checkout" in step.get("uses", "")]
    assert checkout["with"] == {"persist-credentials": "false"}
    assert not re.search(r"secrets|\benv:", TEXT)
    assert PRODUCTION_PROJECT not in TEXT
    # El nombre de una rama lo elige quien sube: dentro de un comando, se ejecutaría.
    assert not [line for line in COMMANDS if "${{" in line]


def test_the_repository_has_no_real_keys() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout
    files = [ROOT / name for name in listed.split("\0") if name]
    assert ROOT / "README.md" in files

    assert not [f for f in files if f.name.startswith(".env") and f.name != ".env.example"]
    # Solo el nombre del archivo: el error de un test queda escrito en GitHub.
    found = [f.name for f in files if f.is_file() and REAL_KEYS.search(f.read_text("utf-8", "ignore"))]
    assert found == []
