"""Los tests y los evals nunca corren contra Neon (decisión 119).

Solo contra una Postgres local (Docker) o la del CI. Si DATABASE_URL apunta a neon.tech,
`make test` y `make evals` se niegan a correr con un mensaje claro, antes de conectarse.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.db.safety import refusal

ROOT = Path(__file__).resolve().parents[2]
NEON = "postgresql://u:p@ep-quiet-sky-123456-pooler.sa-east-1.aws.neon.tech/db?sslmode=require"


@pytest.mark.parametrize(
    "url",
    [
        NEON,
        "postgresql://u:p@EP-QUIET-SKY.SA-EAST-1.AWS.NEON.TECH/db",
        "postgres://u@ep-x.neon.tech:5432/db",
        "host=ep-x.us-east-2.aws.neon.tech dbname=db user=u",
    ],
)
def test_una_base_de_neon_se_rechaza(url: str) -> None:
    message = refusal(url)
    assert message is not None
    assert "Neon" in message and "Docker" in message
    assert "p@" not in message  # el mensaje no muestra la contraseña


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "postgresql://postgres:postgres@localhost:5432/enterprise_data_ai",
        "postgresql://postgres:postgres@127.0.0.1/enterprise_data_ai",
        "host=localhost dbname=enterprise_data_ai",
        # Que "neon" aparezca en otra parte no alcanza: cuenta el host.
        "postgresql://neon.tech:pw@localhost/neon_tech",
    ],
)
def test_una_base_local_se_acepta(url: str | None) -> None:
    assert refusal(url) is None


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    env["DATABASE_URL"] = NEON
    env["PYTHONPATH"] = str(ROOT / "backend")
    env.pop("TESTS_SIN_BASE", None)
    return subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def test_make_test_se_niega_a_correr_contra_neon() -> None:
    done = _run(["-m", "pytest", "backend/tests/test_base_de_tests.py", "-k", "se_acepta"])
    assert done.returncode != 0
    assert "DATABASE_URL apunta a Neon" in done.stdout + done.stderr
    assert "passed" not in done.stdout


def test_make_evals_se_niega_a_correr_contra_neon() -> None:
    done = _run(["evals/runner.py", "--simulated", "--report", os.devnull])
    assert done.returncode != 0
    assert "DATABASE_URL apunta a Neon" in done.stdout + done.stderr
