"""Las pruebas que corren en GitHub: que nada falle en silencio y que no lleguen claves verdaderas."""

import re
import subprocess
from pathlib import Path

import pytest
import yaml

from app.config import PRODUCTION_PROJECT

ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOWS = {
    file.name: file.read_text(encoding="utf-8")
    for file in (ROOT / ".github" / "workflows").iterdir()
    if file.suffix in (".yml", ".yaml")
}
TEXT = WORKFLOWS["pruebas.yml"]
WORKFLOW = yaml.load(TEXT, yaml.BaseLoader)  # Deja todo como texto: si no, "on" sería True.
JOBS = WORKFLOW["jobs"].values()
STEPS = [step for job in JOBS for step in job["steps"]]
COMMANDS = [line for step in STEPS for line in step.get("run", "").splitlines()]

REAL_KEYS = re.compile(
    rb"AIza[\w-]{35}|AQ\.[\w-]{20}"  # Google
    rb"|sb_secret_[\w-]{20}|sbp_\w*[0-9a-f]{40}|postgres(ql)?://[^\s:@/]+:[^\s@]+@"  # Supabase
    rb"|gh[a-z]_\w{36}|github_pat_\w{50}"
    rb"|eyJ[\w-]+\.eyJ[\w-]+\.|-BEGIN [A-Z ]*PRIVATE KEY-"
)


def has_a_key(content: bytes) -> bool:
    # PowerShell guarda en UTF-16 lo que se manda a un archivo con ">": un cero entre letra y letra.
    return bool(REAL_KEYS.search(content.replace(b"\0", b"")))


def test_every_push_runs_everything() -> None:
    push = {"branches": ["**"], "paths-ignore": ["**/*.md"]}
    assert WORKFLOW["on"] == {"push": push}
    # Todos, y nada más: un "exit 0" antes de uno alcanza para que no corra y quede en verde.
    assert COMMANDS == [
        "python -m venv backend/.venv",
        "backend/.venv/bin/python -m pip install -r backend/requirements.txt",
        "npm ci",
        "npm --prefix frontend ci",
        ".venv/bin/python -m pytest",
        "npm test",
        "npm run lint",
        ".venv/bin/python -m scripts.local_env crear",
        "npm run build:pruebas",
        "npx tsc --noEmit",
        ".venv/bin/python -m pytest tests/integracion",
        "npx playwright install --with-deps --only-shell chromium",
        "npm run e2e",
    ]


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
    assert all(step["uses"].startswith("actions/") for step in STEPS if "uses" in step)
    assert all(re.fullmatch(r"ubuntu-\d\d\.\d\d", job["runs-on"]) for job in JOBS)
    versions = [v for s in STEPS for k, v in s.get("with", {}).items() if k.endswith("-version")]
    assert len(versions) == 2
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", version) for version in versions)
    # Lo que no sale de un archivo con versiones fijas, o de lo que ese archivo ya instaló.
    loose = r"npm .*\b(install|i|add)\b|pip install (?!-r )|npx (?!(playwright|tsc) )"
    assert not [line for line in COMMANDS if re.search(loose, line)]


def test_it_has_no_keys_nor_extra_permissions() -> None:
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert not [job for job in JOBS if "permissions" in job]
    [checkout] = [step for step in STEPS if "actions/checkout" in step.get("uses", "")]
    assert checkout["with"] == {"persist-credentials": "false"}
    assert not re.search(r"secrets|\benv:", TEXT)
    assert PRODUCTION_PROJECT not in TEXT


@pytest.mark.parametrize("text", WORKFLOWS.values(), ids=WORKFLOWS)
def test_no_workflow_lets_others_in(text: str) -> None:
    """Vale también para los que sí usan claves."""
    workflow = yaml.load(text, yaml.BaseLoader)
    jobs = workflow["jobs"].values()
    steps = [step for job in jobs for step in job.get("steps", [])]

    # Corre con las claves del repositorio lo que propone alguien de afuera.
    assert "pull_request_target" not in workflow["on"]
    # Cada permiso, escrito y solo para leer.
    assert "permissions" in workflow
    for permissions in [part["permissions"] for part in (workflow, *jobs) if "permissions" in part]:
        assert isinstance(permissions, dict) and set(permissions.values()) <= {"read", "none"}
    # Una versión se puede cambiar por otra con el mismo nombre; un commit, no.
    uses = re.findall(r"uses: (.+)", text)
    assert len(uses) == len([part for part in (*jobs, *steps) if "uses" in part])
    for action in uses:
        assert re.fullmatch(r"[\w.-]+(/[\w.-]+)+@[0-9a-f]{40} # v\d+\.\d+\.\d+", action)
    for step in steps:
        if step.get("uses", "").lower().startswith("actions/checkout@"):
            assert step["with"]["persist-credentials"] == "false"
        # El nombre de una rama lo elige quien sube: dentro de un comando, se ejecutaría.
        assert "${{" not in step.get("run", "")


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
@pytest.mark.parametrize(
    "parts",  # Separadas, para que este archivo no parezca tener una.
    [
        ("AIza", "x" * 35),
        ("AQ.", "x" * 20),
        ("sb_secret_", "x" * 20),
        ("sbp_", "0a" * 20),
        ("postgres://ana", ":inventada@db.example.com/postgres"),
        ("postgresql://postgres.abc", ":inventada@db.example.com:5432/postgres"),
        ("ghp_", "x" * 36),
        ("gho_", "x" * 36),
        ("github_pat_", "x" * 22, "_", "x" * 59),
        ("eyJhbGci", ".eyJyb2xl", ".firma"),
        ("-----BEGIN RSA ", "PRIVATE KEY-----"),
    ],
    ids=lambda parts: parts[0],
)
def test_a_key_is_noticed(parts: tuple[str, ...], encoding: str) -> None:
    assert has_a_key(f'clave = "{"".join(parts)}"\n'.encode(encoding))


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
    found = [f.name for f in files if f.is_file() and has_a_key(f.read_bytes())]
    assert found == []
