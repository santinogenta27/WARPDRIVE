"""Hito QA 3 — una empresa conectada solo con su web responde preguntas de producto (decisión 107).

Con el modelo real, "¿cuánto sale el buzo canguro?" en una empresa sin el tipo de caso de compras
se clasificaba "otro" y se derivaba ("El tipo de caso no está activo"): el clasificador decía que
una pregunta de producto va al tipo que busca productos "si lo hay". Sin ese tipo, la pregunta de
producto es general y se responde con el catálogo cargado desde la web.
"""

import uuid
from typing import Any

import pytest

from app.agent import classifier


@pytest.fixture
def prompts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    def capture(llm: Any, tenant_id: Any, case_id: Any, system: str, *args: Any) -> Any:
        seen.append(system)
        return None

    monkeypatch.setattr(classifier, "_classify", capture)
    return seen


@pytest.mark.parametrize("language", ["es", "en"])
def test_sin_tipo_de_compras_el_producto_es_general(prompts: list[str], language: str) -> None:
    classifier.classify(
        None,  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(), case_id=None, company="Remeras Sol", message="cuanto sale el buzo?",
        case_types={}, language=language,
    )  # fmt: skip
    assert classifier.PRODUCTS_GENERAL[language] in prompts[-1]


@pytest.mark.parametrize("language", ["es", "en"])
def test_con_tipo_de_compras_sigue_yendo_a_compras(prompts: list[str], language: str) -> None:
    classifier.classify(
        None,  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(), case_id=None, company="Northwind", message="price of the vest?",
        case_types={"shopping": "Find products and build the cart"}, language=language,
    )  # fmt: skip
    assert classifier.PRODUCTS_GENERAL[language] not in prompts[-1]
    assert "shopping" in prompts[-1]
