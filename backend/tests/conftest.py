"""Fixtures compartidas.

Los tests de base de datos corren contra DATABASE_URL: una Postgres local (Docker) o la del CI,
nunca Neon (decisión 119). Cada test usa una transacción que se revierte al final.
Con TESTS_SIN_BASE=1 (`make test-sin-base`) corren solo los que no usan base.
"""

import os
from collections.abc import Iterator

import psycopg
import pytest

from app.config import database_url
from app.db.connection import connect
from app.db.migrate import migrate
from app.db.safety import refusal


def pytest_configure(config: pytest.Config) -> None:
    if os.environ.get("TESTS_SIN_BASE"):
        # Vacía: el .env no la vuelve a cargar y los tests de base se saltean.
        os.environ["DATABASE_URL"] = ""
        return
    message = refusal(database_url())
    if message:
        pytest.exit(message, returncode=2)


@pytest.fixture(autouse=True)
def encryption_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clave de cifrado propia de los tests (no depende del .env local)."""
    monkeypatch.setenv("ENCRYPTION_KEY", "s3gMcV8bfYlqsO1y1V2N2rU0n-c4Wcq1xYQq0p6CwVU=")
    # El worker del onboarding que vive en la API no arranca en los tests.
    monkeypatch.setenv("ONBOARDING_WORKER", "off")
    # El chat de la prueba no llama a Groq de verdad con la clave del .env local: los tests
    # que lo prueban la definen (decisión 114). Vacía, el .env no la vuelve a cargar.
    monkeypatch.setenv("TRIAL_GROQ_API_KEY", "")


@pytest.fixture(autouse=True)
def panel_in_company_language(monkeypatch: pytest.MonkeyPatch) -> None:
    """El panel sale en inglés por defecto (decisión 085). Los tests de antes miran el panel en
    el idioma de la empresa, como antes: corren con ese idioma por defecto. Los del Hito 13
    vuelven al inglés."""
    from app.panel import auth

    monkeypatch.setattr(auth, "DEFAULT_LANGUAGE", "company")


@pytest.fixture(scope="session")
def db_url() -> str:
    url = database_url()
    if not url:
        pytest.skip("DATABASE_URL no está definida")
    return url


@pytest.fixture(scope="session")
def migrated(db_url: str) -> str:
    migrate(db_url)
    return db_url


@pytest.fixture
def conn(migrated: str) -> Iterator[psycopg.Connection]:
    connection = connect(migrated)
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()
