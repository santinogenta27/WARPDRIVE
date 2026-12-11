"""Tiempos por turno del chat de la prueba gratis (decisión 114).

Corre 5 preguntas típicas de un visitante, cada una en una conversación nueva, contra una prueba
real ya armada en staging, por el mismo camino que el chat (`handle_inbound` y el agente de la
prueba, con sus claves propias). Sin caché: mide llamadas reales. De cada turno lee el
`turn_timing` de la auditoría (decisión 025): cuántas llamadas al modelo hizo, cuánto tardó cada
una (y cuánto de eso fue espera) y cuánto tardó la búsqueda.

    python evals/tiempos_prueba.py --label antes
    python evals/tiempos_prueba.py --label despues
    python evals/tiempos_prueba.py --report antes,despues

Necesita `DATABASE_URL_STAGING` con una prueba lista de la tienda (`--store`, lepou por defecto).
Nunca usa las claves de la plataforma.
"""

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

OUT = HERE / ".cache" / "tiempos_prueba"
QUESTIONS = [
    "¿Qué talle me recomendás?",
    "¿Tienen envío?",
    "¿Cuánto sale {producto}?",
    "¿Qué medios de pago aceptan?",
    "¿Puedo cambiar un producto si no me queda?",
]
MODEL = "gemini-3.5-flash-lite"  # el de la prueba en producción (render.yaml)


def _setup() -> None:
    from app.config import database_url

    database_url()  # carga el .env
    os.environ["DATABASE_URL"] = os.environ["DATABASE_URL_STAGING"]
    # Solo las claves de la prueba: ninguna de la plataforma (y nada de email real).
    for k in ("ANTHROPIC_API_KEY", "VOYAGE_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY",
              "OPENAI_API_KEY", "RESEND_API_KEY", "LLM_PROVIDER"):  # fmt: skip
        os.environ[k] = ""
    os.environ["GEMINI_AGENT_MODEL"] = MODEL
    os.environ["GEMINI_CLASSIFIER_MODEL"] = MODEL
    os.environ.pop("GEMINI_MIN_INTERVAL", None)  # como producción: no está definido


def _timing(conn: Any, tenant_id: uuid.UUID, sender: str) -> dict[str, Any]:
    from app.contacts import hash_address
    from app.db.connection import tenant_scope

    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "select e.payload from audit_events e join cases c on c.id = e.case_id"
            " join contacts k on k.id = c.contact_id"
            " where k.phone_hash = %s and e.kind = 'turn_timing' order by e.seq desc limit 1",
            (hash_address(sender),),
        ).fetchone()
    conn.commit()
    return dict(row[0]) if row else {}


def measure(label: str, store_key: str) -> int:
    _setup()
    import ventas_prueba as bench

    from app.db.connection import connect

    conn = connect()
    store = bench.load_store(conn, store_key)
    product = next((str(p["name"]) for p in store.products if p.get("name")), "una remera")
    rows = []
    for n, template in enumerate(QUESTIONS):
        text = template.format(producto=product)
        sender = bench._sender(f"tiempos-{label}", str(n), uuid.uuid4().hex[:8])
        turn = bench.run_turn(conn, store, sender, text, 0, label)
        summary = _timing(conn, store.tenant_id, sender)
        steps = summary.get("pasos") or []
        calls = [
            {
                "papel": s["nombre"],
                "modelo": s.get("modelo", ""),
                "ms": s["ms"],
                "espera_ms": s.get("espera_ms", 0),
            }
            for s in steps
            if s["paso"] == "modelo"
        ]
        rows.append(
            {
                "pregunta": text,
                "total_ms": summary.get("total_ms"),
                "llamadas": calls,
                "busqueda_ms": summary.get("busqueda_ms"),
                "espera_ms": summary.get("espera_ms"),
                "base_ms": summary.get("base_ms"),
                "derivo": turn.escalated,
                "error": turn.error,
                "respuesta": turn.answer[:300],
            }
        )
        print(f"{n + 1}. {text} -> {(summary.get('total_ms') or 0) / 1000:.1f} s", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{label}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
    print(table([label]))
    return 0


def _s(ms: Any) -> str:
    return f"{int(ms or 0) / 1000:.1f}"


def table(labels: list[str]) -> str:
    lines = [
        "| Corrida | Pregunta | Total (s) | Llamadas | Cada llamada (s, espera) | Búsqueda (s) |",
        "|---|---|---|---|---|---|",
    ]
    for label in labels:
        rows = json.loads((OUT / f"{label}.json").read_text("utf-8"))
        for row in rows:
            detail = ", ".join(
                f"{c['papel']} {_s(c['ms'])}"
                + (f" ({_s(c['espera_ms'])})" if c["espera_ms"] else "")
                + (f" [{c['modelo'].split('/')[-1]}]" if c["modelo"] else "")
                for c in row["llamadas"]
            )
            flag = " · derivó" if row["derivo"] else ""
            lines.append(
                f"| {label} | {row['pregunta'][:40]}{flag} | {_s(row['total_ms'])} |"
                f" {len(row['llamadas'])} | {detail} | {_s(row['busqueda_ms'])} |"
            )
        totals = [int(r["total_ms"] or 0) for r in rows]
        calls = sum(len(r["llamadas"]) for r in rows)
        waits = sum(int(r["espera_ms"] or 0) for r in rows)
        search = sum(int(r["busqueda_ms"] or 0) for r in rows) / len(rows)
        lines.append(
            f"| **{label}** | **promedio** | **{_s(sum(totals) / len(totals))}** |"
            f" **{calls / len(rows):.1f}** | espera total {_s(waits)} s | {_s(search)} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label")
    parser.add_argument("--store", default="lepou")
    parser.add_argument("--report")
    args = parser.parse_args(argv)
    if args.report:
        print(table(args.report.split(",")))
        return 0
    if not args.label:
        parser.error("falta --label o --report")
    return measure(args.label, args.store)


if __name__ == "__main__":
    raise SystemExit(main())
