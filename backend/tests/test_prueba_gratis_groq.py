"""El chat de la prueba gratis va primero con Groq y, si falla, con Gemini (decisión 114).

- Groq con `TRIAL_GROQ_API_KEY` y el modelo de `TRIAL_GROQ_MODEL`; Gemini con
  `TRIAL_GEMINI_API_KEY`. Nunca las claves de la plataforma (`GROQ_API_KEY`, `GEMINI_API_KEY`).
- Un 429 de Groq, un 5xx, un corte de red o una salida que Groq no pudo interpretar: la misma
  llamada sale por Gemini, sin esperar. Después de un 429, Groq descansa un rato.
- Los embeddings siguen en Gemini. Todo por `LLMClient`, con el uso en `usage`.
- Con Gemini, el chat pide el razonamiento mínimo (`thinkingLevel: MINIMAL`).
- Las variables de la prueba se leen solo en `app/trial/keys.py`.
"""

import json
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from test_prueba_gratis_clave import _contact, _Gemini, _no_platform, _ready_trial

from app.companies import agent as company_agent
from app.db.connection import tenant_scope
from app.llm.client import LLMClient
from app.llm.types import TokenUsage
from app.trial import keys, models, service

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
GROQ_KEY = "clave-de-groq-de-la-prueba"
GEMINI_KEY = "clave-de-gemini-de-la-prueba"


class _Groq:
    """La API de Groq simulada: anota la clave y el cuerpo de cada pedido."""

    def __init__(self, status: int = 200, error: str | None = None) -> None:
        self.status = status
        self.error = error
        self.keys: list[str] = []
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.keys.append(request.headers["authorization"].removeprefix("Bearer "))
        self.bodies.append(json.loads(request.content))
        if self.status == 0:
            raise httpx.ConnectError("sin red", request=request)
        if self.status == 429:
            return httpx.Response(429, headers={"retry-after": "7"}, json={"error": {}})
        if self.status == 400:
            error = {"code": "tool_use_failed", "failed_generation": "<|channel|>basura"}
            return httpx.Response(400, json={"error": error})
        if self.status >= 500:
            return httpx.Response(self.status, json={"error": {"message": "caído"}})
        return httpx.Response(
            200,
            json={
                "model": self.bodies[-1]["model"],
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "Despachamos en 48 horas."},
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 9},
            },
        )


class _Recorder:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def record(self, **row: Any) -> None:
        self.rows.append(row)


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ALLOW_PRIVATE_SYSTEM_URLS", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://agente.example")
    # Las claves de la plataforma están cargadas: la prueba igual no las tiene que usar.
    monkeypatch.setenv("GROQ_API_KEY", "clave-de-groq-de-la-plataforma")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-de-gemini-de-la-plataforma")
    monkeypatch.setenv("TRIAL_GEMINI_API_KEY", GEMINI_KEY)
    monkeypatch.setenv("TRIAL_GROQ_API_KEY", GROQ_KEY)
    monkeypatch.delenv("TRIAL_GROQ_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_MIN_INTERVAL", "0")
    models.reset()
    service.reset_sandboxes()
    yield
    models.reset()
    service.reset_sandboxes()


def _apis(monkeypatch: pytest.MonkeyPatch, groq: _Groq, gemini: _Gemini) -> None:
    monkeypatch.setattr(
        keys, "http_client", lambda *args: httpx.Client(transport=httpx.MockTransport(gemini))
    )
    monkeypatch.setattr(
        keys, "groq_http_client", lambda: httpx.Client(transport=httpx.MockTransport(groq))
    )


def _chat(recorder: _Recorder) -> LLMClient:
    return LLMClient(provider=keys.TrialChatProvider(), recorder=recorder)


def _ask(llm: LLMClient) -> Any:
    return llm.complete(
        tenant_id=uuid.uuid4(),
        model="claude-sonnet-5-5",
        messages=[{"role": "user", "content": "¿Tienen envío?"}],
        max_tokens=256,
        output_config={"effort": "low"},
    )


# -- de punta a punta ----------------------------------------------------------------------------
def test_el_chat_de_la_prueba_responde_con_groq(
    conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, trial = _ready_trial(conn)
    assert trial.tenant_id is not None
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)
    _no_platform(monkeypatch)

    agent = company_agent.build_agent(conn, trial.tenant_id)
    result = agent.handle_message(
        trial.tenant_id, _contact(conn, trial.tenant_id), "¿Cuánto tarda el envío?"
    )
    assert "mucha demanda" not in result.message
    assert groq.bodies and set(groq.keys) == {GROQ_KEY}
    assert {b["model"] for b in groq.bodies} == {keys.DEFAULT_GROQ_MODEL}
    # Los embeddings de la búsqueda siguen con Gemini y la clave de la prueba.
    agent._embedder.embed(["envíos"], tenant_id=trial.tenant_id, input_type="query")  # type: ignore[attr-defined]
    assert gemini.keys and set(gemini.keys) == {GEMINI_KEY}
    with tenant_scope(conn, trial.tenant_id):
        usage = conn.execute(
            "select kind, model from usage where tenant_id = %s and created_at >= %s",
            (trial.tenant_id, trial.created_at),
        ).fetchall()
    llm = [model for kind, model in usage if kind == "llm"]
    assert llm and all(model == keys.DEFAULT_GROQ_MODEL for model in llm)
    assert ("embedding", "gemini-embedding-2") in usage


def test_con_groq_sin_cuota_el_chat_sigue_con_gemini(
    conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, trial = _ready_trial(conn)
    assert trial.tenant_id is not None
    groq, gemini = _Groq(status=429), _Gemini()
    _apis(monkeypatch, groq, gemini)
    _no_platform(monkeypatch)

    agent = company_agent.build_agent(conn, trial.tenant_id)
    result = agent.handle_message(
        trial.tenant_id, _contact(conn, trial.tenant_id), "¿Cuánto tarda el envío?"
    )
    assert "mucha demanda" not in result.message
    assert len(groq.keys) == 1  # un solo intento: después del 429, Groq descansa
    assert set(gemini.keys) == {GEMINI_KEY}
    with tenant_scope(conn, trial.tenant_id):
        usage = conn.execute(
            "select model, events from usage where tenant_id = %s and kind = 'llm'"
            " and created_at >= %s",
            (trial.tenant_id, trial.created_at),
        ).fetchall()
    assert usage and all(model.startswith("gemini") for model, _ in usage)
    assert all("respaldo" in events for _, events in usage)


# -- el respaldo, llamada por llamada --------------------------------------------------------------
@pytest.mark.parametrize("status", [429, 500, 503, 0, 400], ids=["429", "500", "503", "red", "400"])
def test_si_groq_falla_la_llamada_sale_por_gemini(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    groq, gemini = _Groq(status=status), _Gemini()
    _apis(monkeypatch, groq, gemini)
    recorder = _Recorder()

    response = _ask(_chat(recorder))
    assert response.text == "Despachamos en 48 horas hábiles."
    assert response.model.startswith("gemini")
    assert "respaldo" in response.events
    assert groq.keys == [GROQ_KEY]  # un solo intento: el visitante está esperando
    assert gemini.keys == [GEMINI_KEY]
    [row] = recorder.rows
    assert row["model"].startswith("gemini") and row["events"] == ["respaldo"]


def test_despues_de_un_429_groq_descansa_y_despues_vuelve(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(keys.time, "monotonic", lambda: now[0])
    groq, gemini = _Groq(status=429), _Gemini()
    _apis(monkeypatch, groq, gemini)
    llm = _chat(_Recorder())

    _ask(llm)
    _ask(llm)  # descansando: ni lo intenta
    assert len(groq.keys) == 1 and len(gemini.keys) == 2
    now[0] += keys.GROQ_REST_MINUTE + 1
    groq.status = 200
    assert _ask(llm).model == keys.DEFAULT_GROQ_MODEL
    assert len(groq.keys) == 2


def test_sin_clave_de_groq_va_directo_a_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIAL_GROQ_API_KEY", "")  # vacía: el .env no la vuelve a cargar
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)

    response = _ask(_chat(_Recorder()))
    assert groq.keys == [] and gemini.keys == [GEMINI_KEY]
    assert "respaldo" not in response.events


def test_groq_y_gemini_sin_cuota_la_demo_esta_ocupada(monkeypatch: pytest.MonkeyPatch) -> None:
    groq, gemini = _Groq(status=429), _Gemini(quota=False)
    _apis(monkeypatch, groq, gemini)
    hits: list[bool] = []
    llm = LLMClient(
        provider=keys.TrialChatProvider(on_busy=lambda: hits.append(True)), recorder=_Recorder()
    )
    with pytest.raises(keys.TrialBusy):
        _ask(llm)
    assert hits and set(gemini.keys) == {GEMINI_KEY}


def test_el_modelo_de_groq_se_cambia_por_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIAL_GROQ_MODEL", "openai/gpt-oss-120b")
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)

    assert _ask(_chat(_Recorder())).model == "openai/gpt-oss-120b"
    assert groq.bodies[0]["model"] == "openai/gpt-oss-120b"
    assert groq.bodies[0]["reasoning_effort"] == "low"  # el mínimo de gpt-oss


def test_un_modelo_de_groq_sin_precio_cae_en_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin precio no se puede registrar el costo: no se llama a Groq."""
    monkeypatch.setenv("TRIAL_GROQ_MODEL", "modelo-que-no-existe")
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)

    assert _ask(_chat(_Recorder())).model.startswith("gemini")
    assert groq.keys == []


def test_con_gemini_el_chat_piensa_lo_minimo(monkeypatch: pytest.MonkeyPatch) -> None:
    bodies: list[dict[str, Any]] = []
    gemini = _Gemini()

    def spy(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return gemini(request)

    monkeypatch.setattr(
        keys, "http_client", lambda *args: httpx.Client(transport=httpx.MockTransport(spy))
    )
    monkeypatch.setattr(
        keys, "groq_http_client", lambda: httpx.Client(transport=httpx.MockTransport(_Groq(429)))
    )
    llm = _chat(_Recorder())
    _ask(llm)  # el agente pide "low"
    llm.complete(  # el supervisor no pide nada
        tenant_id=uuid.uuid4(),
        model="claude-haiku-5-5",
        messages=[{"role": "user", "content": "¿Está bien?"}],
        max_tokens=64,
    )
    levels = [b["generationConfig"]["thinkingConfig"]["thinkingLevel"] for b in bodies]
    assert levels == ["MINIMAL", "MINIMAL"]


def test_el_armado_sigue_solo_con_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    """Groq es para el chat: el armado (resumen del catálogo) no cambia."""
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)
    llm = LLMClient(provider=keys.TrialProvider(), recorder=_Recorder())
    llm.complete(
        tenant_id=uuid.uuid4(),
        model="claude-haiku-5-5",
        messages=[{"role": "user", "content": "Resumí."}],
        max_tokens=64,
    )
    assert groq.keys == [] and gemini.keys == [GEMINI_KEY]


def test_el_uso_de_groq_queda_registrado_con_su_costo(monkeypatch: pytest.MonkeyPatch) -> None:
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)
    recorder = _Recorder()
    _ask(_chat(recorder))
    [row] = recorder.rows
    assert row["model"] == keys.DEFAULT_GROQ_MODEL
    assert row["usage"] == TokenUsage(input_tokens=50, output_tokens=9)
    assert isinstance(row["cost_usd"], Decimal)


# -- las variables de la prueba, en un solo lugar --------------------------------------------------
def test_las_variables_de_groq_de_la_prueba_se_leen_solo_en_trial_keys() -> None:
    allowed = BACKEND / "app" / "trial" / "keys.py"
    for name in ("TRIAL_GROQ_API_KEY", "TRIAL_GROQ_MODEL"):
        found = [
            path
            for folder in (BACKEND / "app", REPO / "evals", REPO / "mocks")
            for path in folder.rglob("*.py")
            if name in path.read_text("utf-8", errors="ignore")
        ]
        assert found == [allowed], name


def test_la_prueba_no_usa_la_clave_de_groq_de_la_plataforma(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRIAL_GROQ_API_KEY", "")
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)
    _ask(_chat(_Recorder()))
    assert "clave-de-groq-de-la-plataforma" not in groq.keys
    assert "clave-de-gemini-de-la-plataforma" not in gemini.keys


# -- los tokens por minuto de Groq (decisión 115) ------------------------------------------------
def _ask_big(llm: LLMClient, chars: int) -> Any:
    """Una llamada del tamaño de la del agente después de buscar (un resultado largo)."""
    return llm.complete(
        tenant_id=uuid.uuid4(),
        model="claude-sonnet-5-5",
        messages=[{"role": "user", "content": "x" * chars}],
        max_tokens=4096,
    )


def test_una_llamada_que_no_entra_en_el_minuto_de_groq_va_directo_a_gemini(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Con 8000 tokens por minuto, la llamada del agente después de buscar no entra: intentarla
    daba un 429 y dejaba a Groq descansando también para las llamadas chicas."""
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)
    recorder = _Recorder()
    llm = _chat(recorder)

    _ask_big(llm, keys.GROQ_TOKENS_PER_MINUTE * keys.CHARS_PER_TOKEN)
    assert groq.bodies == []  # ni lo intenta
    assert gemini.keys == [GEMINI_KEY]
    assert "respaldo" in recorder.rows[-1]["events"]

    _ask(llm)  # una chica sigue yendo a Groq: no quedó descansando
    assert len(groq.bodies) == 1
    assert not keys._groq_resting()


def test_groq_cuenta_lo_que_gasto_en_el_ultimo_minuto(monkeypatch: pytest.MonkeyPatch) -> None:
    groq, gemini = _Groq(), _Gemini()
    _apis(monkeypatch, groq, gemini)
    now = [1000.0]
    monkeypatch.setattr(keys.time, "monotonic", lambda: now[0])
    llm = _chat(_Recorder())
    big = (keys.GROQ_TOKENS_PER_MINUTE // 2) * keys.CHARS_PER_TOKEN

    _ask_big(llm, big)  # la mitad del minuto: entra
    assert len(groq.bodies) == 1
    keys._groq_note(keys.GROQ_TOKENS_PER_MINUTE // 2)  # lo que Groq contó de esa llamada
    _ask_big(llm, big)  # la otra mitad ya no
    assert len(groq.bodies) == 1 and len(gemini.keys) == 1

    now[0] += 61.0  # pasó el minuto
    _ask_big(llm, big)
    assert len(groq.bodies) == 2


def test_el_max_tokens_del_agente_no_cuenta_entero() -> None:
    """El agente pide 4096 de salida y Groq no los cuenta: una llamada de ~4000 tokens de entrada
    tiene que entrar en un minuto vacío."""
    messages = [{"role": "user", "content": "x" * (4000 * keys.CHARS_PER_TOKEN)}]
    tokens = keys.estimate_tokens(messages, "", 4096, {})
    assert tokens < keys.GROQ_TOKENS_PER_MINUTE
    assert tokens >= 4000
