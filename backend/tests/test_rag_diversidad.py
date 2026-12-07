"""Hito QA 3 — un catálogo grande no tapa a las políticas cortas (decisión 107).

Con el modelo real, "I didn't like the coffee. Can I get a refund?" en una tienda cargada desde su
web (Death Wish Coffee) trajo los 5 fragmentos del catálogo (40 cafés) y ninguno de la política de
reembolsos, y el agente derivó. La búsqueda híbrida trae como mucho 3 fragmentos por documento si
hay otros candidatos.
"""

import psycopg
from simulated.stack import build_simulated_stack

from app.companies.create import create_company
from app.rag.indexer import index_document
from app.rag.search import MAX_PER_SOURCE, hybrid_search


def test_el_catalogo_no_tapa_la_politica_de_reembolsos(conn: psycopg.Connection) -> None:
    stack = build_simulated_stack(conn, company="northwind")
    tenant = create_company(
        conn, "Cafe Fuerte", "dueno@cafefuerte.example", "clave-cafe-1"
    ).tenant_id
    lines = "\n".join(
        f"- Strong Coffee Blend {n}: USD 13.99 · coffee · bold dark roast coffee you can refund? "
        f"no, this is coffee number {n} with notes of chocolate and caramel and more coffee."
        for n in range(60)
    )
    index_document(conn, tenant, stack.embedder, title="Catalog", source="catalogo", text=lines)
    index_document(
        conn, tenant, stack.embedder, title="Refund policy", source="refund-policy",
        text="Refund policy. If you are not satisfied with our coffee, email us for a refund. "
        "60 day money back guarantee.",
    )  # fmt: skip
    found = hybrid_search(
        conn, tenant, stack.embedder, "I didn't like the coffee. Can I get a refund?"
    )
    sources = [r.source for r in found]
    assert "refund-policy" in sources, sources
    # Los primeros MAX_PER_SOURCE + 1 lugares ya incluyen la política; el resto se completa.
    assert "refund-policy" in sources[: MAX_PER_SOURCE + 1]
    assert len(found) == 5


def test_con_un_solo_documento_se_completan_los_lugares(conn: psycopg.Connection) -> None:
    stack = build_simulated_stack(conn, company="northwind")
    tenant = create_company(conn, "Cafe Solo", "dueno@cafesolo.example", "clave-cafe-2").tenant_id
    text = "\n".join(
        f"Coffee {n}: a bold dark roast coffee with chocolate notes." for n in range(80)
    )
    index_document(conn, tenant, stack.embedder, title="Catalog", source="catalogo", text=text)
    found = hybrid_search(conn, tenant, stack.embedder, "dark roast coffee")
    assert len(found) == 5 and {r.source for r in found} == {"catalogo"}
