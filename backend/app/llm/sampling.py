"""Temperatura de las llamadas al modelo (decisión 116).

Con la de fábrica (1.0) la misma pregunta salía distinta cada vez; la spec pide temperatura 0 en
los evals. `LLM_TEMPERATURE` la fija (0.2 si no se dice; vacía, no se manda y vale la del
proveedor). Se manda a Gemini y a Groq. Los modelos de Claude 5.5 y GPT-5 la rechazan
(decisiones 007 y 011): a ellos no se les manda.
"""

import os

DEFAULT = 0.2


def temperature() -> float | None:
    """La temperatura configurada, o None para no mandarla."""
    raw = os.environ.get("LLM_TEMPERATURE", str(DEFAULT)).strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"LLM_TEMPERATURE no es un número: {raw!r}") from None
    if not 0 <= value <= 2:
        raise ValueError(f"LLM_TEMPERATURE fuera de rango (0 a 2): {raw!r}")
    return value
