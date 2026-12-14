"""Los tests y los evals nunca corren contra Neon (decisión 119).

Solo contra una Postgres local (`make dev`, con Docker) o la del CI. Lo comprueban `conftest.py`
(`make test`) y `evals/runner.py` (`make evals`) antes de conectarse.
"""

import psycopg
from psycopg.conninfo import conninfo_to_dict

REMOTE_DOMAINS = ("neon.tech",)


def _hosts(url: str) -> list[str]:
    try:
        host = conninfo_to_dict(url).get("host") or ""
    except psycopg.ProgrammingError:
        return []
    return [h.strip().lower().rstrip(".") for h in str(host).split(",") if h.strip()]


def refusal(url: str | None) -> str | None:
    """El mensaje para negarse si `url` apunta a Neon; None si se puede usar."""
    if not url:
        return None
    for host in _hosts(url):
        if any(host == d or host.endswith(f".{d}") for d in REMOTE_DOMAINS):
            return (
                f"DATABASE_URL apunta a Neon ({host}). Los tests y los evals no corren contra "
                "Neon: usá una Postgres local con Docker (make dev y DATABASE_URL="
                "postgresql://postgres:postgres@localhost:5432/enterprise_data_ai) o dejá que "
                "los corra el CI. Sin Docker, make test-sin-base corre los tests que no usan base."
            )
    return None
