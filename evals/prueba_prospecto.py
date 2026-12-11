"""Arma una prueba de prospecto en staging con el código local y le hace preguntas (decisión 115).

Sirve para mostrarle a un prospecto cómo responde el agente con su tienda antes de mandarle el
link: arma la prueba (como la pantalla del operador, decisión 109) pero corre el armado acá, con
este código, en lugar de dejarlo en la cola del worker de staging. Después hace cada pregunta en
una conversación nueva, por el mismo camino que el chat, y muestra la respuesta completa, el
tiempo, quién respondió (Groq o Gemini) y si derivó.

    python evals/prueba_prospecto.py --site https://tienda.com --build
    python evals/prueba_prospecto.py --site https://tienda.com --ask preguntas.txt

Necesita `DATABASE_URL_STAGING`. Usa solo las claves de la prueba, nunca las de la plataforma.
"""

import argparse
import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

OUT = HERE / ".cache" / "prueba_prospecto"


def _trial(conn: Any, domain: str) -> Any:
    row = conn.execute(
        "select id from trials where domain = %s and prospect and status = any(%s)"
        " order by created_at desc limit 1",
        (domain, ["building", "ready"]),
    ).fetchone()
    conn.commit()
    if row is None:
        return None
    from app.trial import service

    return service.get(conn, row[0])


def build(site: str, language: str) -> int:
    from app.db.connection import connect
    from app.llm.client import PostgresUsageRecorder
    from app.trial import build as builder
    from app.trial import keys, prospect, service

    conn = connect()
    domain = service.normalize_site(site)[1]
    old = conn.execute(
        "select id from trials where domain = %s and prospect and status = any(%s)",
        (domain, ["building", "ready", "failed"]),
    ).fetchall()
    for (trial_id,) in old:  # la prueba anterior de este dominio, borrada como lo hace el panel
        prospect.delete(conn, trial_id)
    conn.commit()
    with conn.transaction():
        trial, _ = prospect.create(conn, site=site, language=language)
        # El armado corre acá, con este código: sin el job, el worker de staging no lo toma.
        conn.execute(
            "delete from jobs where idempotency_key = %s and status = 'queued'",
            (f"trial-build-{trial.id}",),
        )
    started = time.monotonic()
    builder.run_build(
        conn,
        trial.id,
        embedder=keys.trial_embedder(PostgresUsageRecorder(conn)),
        checkpoint=conn.commit,
    )
    conn.commit()
    ready = service.get(conn, trial.id)
    assert ready is not None
    quality = ready.progress.get("quality") or {}
    print(f"Prueba {ready.id}: {ready.status} en {time.monotonic() - started:.1f} s")
    print(json.dumps({k: quality.get(k) for k in (
        "source", "found", "complete", "discarded", "requests", "http", "seconds")},
        ensure_ascii=False))  # fmt: skip
    return 0 if ready.status == "ready" else 1


def _answered_by(conn: Any, tenant_id: uuid.UUID, since: Any) -> list[str]:
    from app.db.connection import tenant_scope

    with tenant_scope(conn, tenant_id):
        rows = conn.execute(
            "select model, events from usage where tenant_id = %s and created_at >= %s"
            " order by created_at",
            (tenant_id, since),
        ).fetchall()
    conn.commit()
    return [
        str(model).split("/")[-1] + (" (respaldo)" if "respaldo" in (events or []) else "")
        for model, events in rows
        if "embed" not in str(model)
    ]


def ask(site: str, questions: list[str], label: str) -> int:
    import tiempos_prueba as timing
    import ventas_prueba as bench

    from app.db.connection import connect
    from app.trial import service

    conn = connect()
    domain = service.normalize_site(site)[1]
    trial = _trial(conn, domain)
    if trial is None or trial.status != "ready":
        raise SystemExit(f"No hay una prueba lista de {domain}: corré --build primero")
    store = bench.Store(
        domain, trial.id, trial.tenant_id, trial.language, list(trial.products or []),
        "", domain, [],
    )  # fmt: skip
    rows = []
    for n, text in enumerate(questions):
        sender = bench._sender(f"prospecto-{label}", str(n), uuid.uuid4().hex[:8])
        now = conn.execute("select now()").fetchone()
        conn.commit()
        since = now[0] if now else None
        turn = bench.run_turn(conn, store, sender, text, 0, label)
        summary = timing._timing(conn, store.tenant_id, sender)
        models = _answered_by(conn, store.tenant_id, since)
        row = {
            "pregunta": text,
            "respuesta": turn.answer,
            "total_s": round(int(summary.get("total_ms") or 0) / 1000, 1),
            "modelos": models,
            "derivo": turn.escalated,
            "herramientas": [t for t in turn.tools if t.get("tool") not in ("rag",)],
            "error": turn.error,
        }
        rows.append(row)
        print(f"\n### {n + 1}. {text}\n")
        print(turn.answer or "(sin respuesta)")
        print(f"\n_{row['total_s']} s · {', '.join(models) or 'sin modelo'}"
              f"{' · DERIVÓ' if turn.escalated else ''}{' · ' + turn.error if turn.error else ''}_",
              flush=True)  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{domain}-{label}.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str), "utf-8")
    print(f"\nGuardado en {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", required=True)
    parser.add_argument("--language", default="en")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--ask", help="un archivo con una pregunta por línea")
    parser.add_argument("--label", default="prueba")
    args = parser.parse_args(argv)
    timing_setup()
    if args.build:
        return build(args.site, args.language)
    if args.ask:
        lines = Path(args.ask).read_text("utf-8").splitlines()
        return ask(args.site, [q.strip() for q in lines if q.strip()], args.label)
    parser.error("falta --build o --ask")
    return 2


def timing_setup() -> None:
    import tiempos_prueba as timing

    timing._setup()  # staging, solo las claves de la prueba, sin email real


if __name__ == "__main__":
    raise SystemExit(main())
