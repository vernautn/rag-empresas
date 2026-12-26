"""Los tests de integración van aparte y, sin la base de pruebas, fallan en vez de saltearse."""

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
GROUP = "tests/integracion"


def run_pytest(*arguments: str, **environment: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *arguments],
        cwd=BACKEND,
        env=os.environ | {"PYTHONIOENCODING": "utf-8"} | environment,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )


def assert_refused(result: subprocess.CompletedProcess[str], reason: str) -> None:
    assert result.returncode == pytest.ExitCode.USAGE_ERROR, result.stdout
    assert reason in result.stderr
    assert "passed" not in result.stdout and "skipped" not in result.stdout


def test_fails_if_the_database_is_off() -> None:
    with socket.socket() as reserved:  # Tiene el puerto, pero no atiende.
        reserved.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{reserved.getsockname()[1]}"
        # Con claves inventadas, para que no haga falta tener creado el entorno.
        keys = {"SUPABASE_URL": url, "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY": "inventada"}
        result = run_pytest(GROUP, **keys)

    assert_refused(result, "scripts.local_env crear")
    # Crearla borra lo que haya: antes ofrece prenderla.
    before, _, _ = result.stderr.partition("scripts.local_env crear")
    assert "npx supabase start" in before


@pytest.mark.parametrize(
    ("environment", "reason"),
    [
        ({"SUPABASE_URL": "https://base.example.com"}, "SUPABASE_URL"),
        ({"APP_ENV": "produccion"}, "APP_ENV"),
    ],
)
def test_refuses_another_database(environment: dict[str, str], reason: str) -> None:
    assert_refused(run_pytest(GROUP, **environment), reason)


def test_the_two_groups_do_not_mix() -> None:
    assert_refused(run_pytest(GROUP, "tests/test_health.py"), f"python -m pytest {GROUP}")


def test_the_quick_group_says_what_it_leaves_out() -> None:
    result = run_pytest("--collect-only", "-q")

    assert result.returncode == 0, result.stdout
    tests = [line for line in result.stdout.splitlines() if "::" in line]
    assert any("test_health.py" in test for test in tests)
    assert not any("integracion" in test for test in tests)
    assert f"python -m pytest {GROUP}" in result.stdout
