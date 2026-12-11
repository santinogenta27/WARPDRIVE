"""Las claves de la prueba gratis (decisiones 099, 100 y 114).

El chat de la prueba va primero con Groq (`TRIAL_GROQ_API_KEY`, modelo de `TRIAL_GROQ_MODEL`) y,
si Groq da 429 o falla, con Gemini (`TRIAL_GEMINI_API_KEY`): `TrialChatProvider`. El armado y los
embeddings siguen solo con Gemini. Lo que sigue sobre la clave de Gemini vale igual para la de
Groq: solo la prueba la usa, se lee solo acá y nunca cae en las claves de la plataforma.

La prueba gratis usa SOLO `TRIAL_GEMINI_API_KEY`, y esa clave la usa SOLO la prueba. Es el único
lugar que lee la variable (un test lo verifica).

- El armado, los embeddings de fondo y el chat del agente de prueba van con ella, por
  `LLMClient` y `Embedder`, con el uso registrado en `usage`.
- Nunca cae en las claves de la plataforma (Groq, `GEMINI_API_KEY` ni Voyage), tampoco de
  respaldo. Sin la clave, o con su cuota agotada, el proveedor y el embedder lanzan `TrialBusy`.
  El armado sigue con búsqueda por texto y el chat le dice al visitante que la demo está ocupada.
- Después de la cuota DIARIA agotada, `BUSY_SECONDS` sin volver a llamar: así no se insiste en
  cada mensaje. Un 429 por minuto no bloquea nada: se renueva solo.
"""

import json
import logging
import os
import threading
import time
import uuid
from dataclasses import replace
from functools import lru_cache
from typing import Any

import httpx

from app.llm.embedder import Embedder, InputType
from app.llm.errors import QuotaExhausted
from app.llm.gemini import GeminiEmbedder, GeminiProvider, GeminiTransport
from app.llm.groq import GroqProvider, GroqTransport
from app.llm.types import LLMResponse, UsageRecorder

logger = logging.getLogger(__name__)
ENV = "TRIAL_GEMINI_API_KEY"
GROQ_ENV = "TRIAL_GROQ_API_KEY"
GROQ_MODEL_ENV = "TRIAL_GROQ_MODEL"
# El más rápido con tool calling de la cuenta, y el mejor en los evals de Acme (decisión 020).
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
# Groq responde en ~1 s: si tarda mucho más, sale por Gemini.
GROQ_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
# Cuánto descansa Groq antes de volver a probarlo: tras un 429 por minuto (8000 tokens por
# minuto: ~2 llamadas de la prueba), tras la cuota diaria y tras cualquier otra falla.
GROQ_REST_MINUTE = 20.0
GROQ_REST_DAILY = 3600.0
GROQ_REST_ERROR = 60.0
# Los tokens por minuto del plan gratis de Groq (los mismos en todos sus modelos de chat). Una
# llamada que no entra en lo que queda del minuto va directo a Gemini (decisión 115): intentarla
# daba un 429 y dejaba a Groq descansando, también para las llamadas chicas que sí entraban.
GROQ_TOKENS_PER_MINUTE = 8000
CHARS_PER_TOKEN = 4  # estimación (JSON y texto); si queda corta, el 429 cae en Gemini igual
EXPECTED_OUTPUT = 512  # la salida que se cuenta de una llamada (una respuesta del chat)
BUSY_SECONDS = 300.0
# El armado no espera: una sola llamada, con timeout corto. Si falla, sigue por texto.
EMBED_TIMEOUT = httpx.Timeout(12.0, connect=5.0)
CHAT_TIMEOUT = httpx.Timeout(60.0, connect=5.0)
_lock = threading.Lock()
_busy_until = 0.0
_groq_rest_until = 0.0
_groq_spent: list[tuple[float, int]] = []  # (cuándo, tokens) del último minuto


class TrialBusy(QuotaExhausted):
    """La prueba no tiene su clave o se le agotó la cuota."""

    def __init__(self, message: str = "La demo no tiene cuota disponible") -> None:
        super().__init__(message, daily=True)


def api_key() -> str:
    return os.environ.get(ENV) or ""


def http_client(timeout: httpx.Timeout = CHAT_TIMEOUT) -> httpx.Client:
    return httpx.Client(timeout=timeout)


def groq_api_key() -> str:
    return os.environ.get(GROQ_ENV) or ""


def groq_model() -> str:
    return os.environ.get(GROQ_MODEL_ENV) or DEFAULT_GROQ_MODEL


def groq_http_client() -> httpx.Client:
    return httpx.Client(timeout=GROQ_TIMEOUT)


def busy() -> bool:
    return time.monotonic() < _busy_until


def mark_busy() -> None:
    global _busy_until
    with _lock:
        _busy_until = time.monotonic() + BUSY_SECONDS


def reset() -> None:
    global _busy_until, _groq_rest_until
    with _lock:
        _busy_until = 0.0
        _groq_rest_until = 0.0
        _groq_spent.clear()
    _chat_transport.cache_clear()
    _groq_transport.cache_clear()


def _check() -> str:
    key = api_key()
    if not key:
        raise TrialBusy(f"Falta {ENV}")
    if busy():
        raise TrialBusy("La cuota de la prueba está agotada")
    return key


@lru_cache(maxsize=4)
def _chat_transport(key: str) -> GeminiTransport:
    """Uno por clave y por proceso: respeta la pausa entre llamadas de un mensaje al otro. Pocos
    reintentos: el visitante está esperando la respuesta."""
    return GeminiTransport(api_key=key, http_client=http_client(), max_retries=2, max_wait=15.0)


class TrialProvider:
    """El modelo de la prueba: Gemini con la clave de la prueba. `on_busy` se llama al lanzar
    `TrialBusy` (el agente de prueba cambia el mensaje)."""

    def __init__(self, on_busy: Any = None) -> None:
        self._on_busy = on_busy or (lambda: None)

    def create(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
        system: str | None = None,
        **options: Any,
    ) -> LLMResponse:
        try:
            provider = GeminiProvider(_chat_transport(_check()))
            return provider.create(
                model=model, messages=messages, max_tokens=max_tokens, system=system, **options
            )
        except QuotaExhausted as error:
            self._on_busy()
            if error.daily and not isinstance(error, TrialBusy):  # la por minuto se renueva sola
                mark_busy()
            raise TrialBusy(str(error)) from error


@lru_cache(maxsize=4)
def _groq_transport(key: str) -> GroqTransport:
    """Uno por clave y por proceso. Sin esperas ni reintentos: ante un 429 (o cualquier falla)
    la llamada sale enseguida por Gemini, que es más rápido que esperar a que Groq renueve sus
    tokens del minuto."""
    return GroqTransport(
        api_key=key, http_client=groq_http_client(), min_tokens=0, max_retries=0, max_wait=90.0
    )


def _groq_rest(seconds: float) -> None:
    global _groq_rest_until
    with _lock:
        _groq_rest_until = max(_groq_rest_until, time.monotonic() + seconds)


def _groq_resting() -> bool:
    return time.monotonic() < _groq_rest_until


def estimate_tokens(
    messages: list[dict[str, Any]], system: str | None, max_tokens: int, options: dict[str, Any]
) -> int:
    """Los tokens que Groq cuenta para una llamada: la entrada (sistema, mensajes y herramientas)
    más una salida típica. No el `max_tokens` entero: el agente pide 4096 y Groq no los cuenta
    (una llamada de 4000 tokens de entrada pasa con 8000 por minuto)."""
    text = json.dumps([system, messages, options.get("tools")], ensure_ascii=False, default=str)
    return len(text) // CHARS_PER_TOKEN + min(max_tokens, EXPECTED_OUTPUT)


def _groq_fits(tokens: int) -> bool:
    """¿Entra en lo que queda de los tokens del minuto de Groq (los de este proceso)?"""
    now = time.monotonic()
    with _lock:
        _groq_spent[:] = [(at, n) for at, n in _groq_spent if now - at < 60.0]
        used = sum(n for _, n in _groq_spent)
    return used + tokens <= GROQ_TOKENS_PER_MINUTE


def _groq_note(tokens: int) -> None:
    with _lock:
        _groq_spent.append((time.monotonic(), tokens))


class TrialChatProvider:
    """El modelo del chat de la prueba (decisión 114): Groq con su clave de la prueba y, si no
    hay clave, está descansando o la llamada falla (429, 5xx, red, una salida que Groq no pudo
    interpretar, un modelo sin precio), la misma llamada por Gemini con la clave de la prueba
    (`TrialProvider`), con el evento "respaldo". Con Gemini, el chat piensa lo mínimo."""

    def __init__(self, on_busy: Any = None) -> None:
        self._gemini = TrialProvider(on_busy=on_busy)

    def create(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
        system: str | None = None,
        **options: Any,
    ) -> LLMResponse:
        key = groq_api_key()
        if not key:  # sin Groq configurado, Gemini es el modelo de la prueba (como antes)
            return self._create_gemini(model, messages, max_tokens, system, options)
        estimate = estimate_tokens(messages, system, max_tokens, options)
        if not _groq_resting() and _groq_fits(estimate):
            response = self._groq(key, model, messages, max_tokens, system, options)
            if response is not None:
                usage = response.usage
                _groq_note(max(int(usage.input_tokens or 0) + int(usage.output_tokens or 0), 1))
                return response
            _groq_note(estimate)  # lo que Groq contó aunque no respondiera
        fallback = self._create_gemini(model, messages, max_tokens, system, options)
        return replace(fallback, events=(*fallback.events, "respaldo"))

    def _groq(
        self,
        key: str,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
        system: str | None,
        options: dict[str, Any],
    ) -> LLMResponse | None:
        target = groq_model()
        try:
            provider = GroqProvider(
                _groq_transport(key), models={m: target for m in _REQUESTED_MODELS}
            )
            response = provider.create(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                system=system,
                **{**options, "output_config": {"effort": "low"}},  # el mínimo de gpt-oss
            )
        except QuotaExhausted as error:
            _groq_rest(GROQ_REST_DAILY if error.daily else GROQ_REST_MINUTE)
            logger.info("Prueba: Groq sin cuota (%s); sigue con Gemini", error)
            return None
        except Exception as error:  # noqa: BLE001 — cualquier falla de Groq sale por Gemini
            _groq_rest(GROQ_REST_ERROR)
            logger.warning("Prueba: Groq falló (%s); sigue con Gemini", type(error).__name__)
            return None
        if response.stop_reason == "refusal":  # Groq no pudo generar una salida válida
            logger.info("Prueba: Groq no generó una salida válida; sigue con Gemini")
            return None
        return response

    def _create_gemini(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
        system: str | None,
        options: dict[str, Any],
    ) -> LLMResponse:
        return self._gemini.create(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            system=system,
            **{**options, "output_config": {"effort": "minimal"}},
        )


# Los modelos que pide el agente (agente, clasificador y supervisor): todos van al de Groq.
_REQUESTED_MODELS = ("claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5")


class TrialEmbedder:
    """Los embeddings de la prueba (el armado, el fondo y las búsquedas del chat)."""

    dimensions = GeminiEmbedder.dimensions

    def __init__(
        self,
        recorder: UsageRecorder,
        *,
        transport: GeminiTransport | None = None,
        on_busy: Any = None,
        marks_busy: bool = True,
    ) -> None:
        self._recorder = recorder
        self._transport = transport
        self._on_busy = on_busy or (lambda: None)
        # El armado no deja la demo "ocupada": sigue por texto y completa los vectores después
        # (decisión 101). Visto: un 429 del armado bloqueaba el chat 5 minutos.
        self._marks_busy = marks_busy

    def embed(
        self,
        texts: list[str],
        *,
        tenant_id: uuid.UUID,
        input_type: InputType = "document",
        case_id: uuid.UUID | None = None,
    ) -> list[list[float]]:
        try:
            key = _check()
            transport = self._transport or _chat_transport(key)
            return GeminiEmbedder(self._recorder, transport).embed(
                texts, tenant_id=tenant_id, input_type=input_type, case_id=case_id
            )
        except QuotaExhausted as error:
            self._on_busy()
            daily = error.daily and not isinstance(error, TrialBusy)  # la por minuto se renueva
            if daily and self._marks_busy:
                mark_busy()
            raise TrialBusy(str(error)) from error


def trial_embedder(recorder: UsageRecorder, *, client: httpx.Client | None = None) -> Embedder:
    """El embedder del armado: una sola llamada con timeout corto, sin esperar reintentos."""
    key = api_key()
    transport = None
    if key:
        transport = GeminiTransport(
            api_key=key,
            http_client=client or http_client(EMBED_TIMEOUT),
            min_interval=0.5,
            max_retries=0,
        )
    return TrialEmbedder(recorder, transport=transport, marks_busy=False)
