"""Decisión 116 — temperatura baja y configurable en las llamadas al modelo.

La spec pide temperatura 0 en los evals, y con la de fábrica (1.0) la misma pregunta salía
distinta cada vez. Va en cada pedido a Gemini y a Groq (`LLM_TEMPERATURE`, 0.2 si no se dice;
vacía, no se manda). Los modelos de Claude 5.5 y GPT-5 la rechazan: a ellos no se les manda.
"""

import pytest

from app.llm import gemini, groq, sampling

MESSAGES = [{"role": "user", "content": "¿Tenés el anillo en oro?"}]


def test_por_defecto_la_temperatura_es_baja(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_TEMPERATURE", raising=False)
    assert sampling.temperature() == 0.2


@pytest.mark.parametrize(("raw", "expected"), [("0", 0.0), ("0.2", 0.2), (" 1 ", 1.0), ("", None)])
def test_la_temperatura_se_configura(
    monkeypatch: pytest.MonkeyPatch, raw: str, expected: float | None
) -> None:
    monkeypatch.setenv("LLM_TEMPERATURE", raw)
    assert sampling.temperature() == expected


@pytest.mark.parametrize("raw", ["caliente", "-1", "3"])
def test_una_temperatura_invalida_falla_al_leerla(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("LLM_TEMPERATURE", raw)
    with pytest.raises(ValueError, match="LLM_TEMPERATURE"):
        sampling.temperature()


def test_gemini_manda_la_temperatura(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_TEMPERATURE", "0")
    body = gemini._request(MESSAGES, 512, None, {"output_config": {"effort": "low"}})
    assert body["generationConfig"]["temperature"] == 0.0
    monkeypatch.setenv("LLM_TEMPERATURE", "")
    body = gemini._request(MESSAGES, 512, None, {})
    assert "temperature" not in body["generationConfig"]


def test_groq_manda_la_temperatura(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_TEMPERATURE", raising=False)
    body = groq._request("openai/gpt-oss-20b", MESSAGES, 512, None, {})
    assert body["temperature"] == 0.2


def test_a_gpt5_no_se_le_manda(monkeypatch: pytest.MonkeyPatch) -> None:
    """La misma API de chat en OpenAI (decisión 049): GPT-5 solo acepta la de fábrica."""
    monkeypatch.setenv("LLM_TEMPERATURE", "0")
    body = groq._request("gpt-5-mini", MESSAGES, 512, None, {})
    assert "temperature" not in body
