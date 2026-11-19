"""Read-only observability queries + crawl-run tracking for the monitoring dashboard.

Everything here is plain synchronous psycopg over the same DSN the rest of the Pg
paths use (funnelled through `copilot.db`). The FastAPI layer calls these via
`run_in_threadpool`. Reads never mutate; the `*_run` writers record one `crawl_run`
row per crawl and update it live so the dashboard can watch progress.

No secret ever crosses this boundary: queries select content/counts only, never the
DSN or tokens.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import threading
import uuid
from typing import Any

from copilot import db, trace
from copilot.config import load_config


def _jsonable(value: Any) -> Any:
    """Coerce psycopg row values into JSON-serializable primitives."""
    if isinstance(value, _dt.datetime):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def _rows(cur: Any) -> list[dict[str, Any]]:
    cols = [c.name for c in cur.description]
    return [{col: _jsonable(v) for col, v in zip(cols, row)} for row in cur.fetchall()]


# ── Crawl-run tracking (writes) ────────────────────────────────────────────────


def create_run(dsn: str, base_url: str, domain: str, kind: str = "crawl") -> str:
    """Insert a `running` crawl_run row and return its id. `kind` is crawl | ingest."""
    run_id = str(uuid.uuid4())
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO crawl_run (id, base_url, domain, kind, status) "
                "VALUES (%s, %s, %s, %s, 'running')",
                (run_id, base_url, domain, kind),
            )
        conn.commit()
    return run_id


def update_run(dsn: str, run_id: str, **counters: int) -> None:
    """Update the live counters on a running crawl_run row (COALESCE-style per field)."""
    allowed = ("urls_discovered", "pages_fetched", "pages_skipped", "chunks_indexed")
    sets = [f"{k} = %s" for k in allowed if k in counters]
    if not sets:
        return
    params = [counters[k] for k in allowed if k in counters]
    params.append(run_id)
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(f"UPDATE crawl_run SET {', '.join(sets)} WHERE id = %s", params)
        conn.commit()


def finish_run(
    dsn: str,
    run_id: str,
    *,
    urls_discovered: int,
    pages_fetched: int,
    pages_skipped: int,
    chunks_indexed: int,
    errors: list[str],
    urls_filtered: int = 0,
) -> None:
    """Mark a crawl_run done with final counts; per-URL errors joined into `error`."""
    err = "; ".join(errors[:10])
    if len(errors) > 10:
        err += f" … (+{len(errors) - 10} more)"
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE crawl_run SET status='done', urls_discovered=%s, pages_fetched=%s, "
                "pages_skipped=%s, chunks_indexed=%s, urls_filtered=%s, error=%s, "
                "finished_at=now() WHERE id=%s",
                (urls_discovered, pages_fetched, pages_skipped, chunks_indexed,
                 urls_filtered, err, run_id),
            )
        conn.commit()


def fail_run(dsn: str, run_id: str, error: str) -> None:
    """Mark a crawl_run failed with a short error string."""
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE crawl_run SET status='failed', error=%s, finished_at=now() WHERE id=%s",
                (error[:500], run_id),
            )
        conn.commit()


# ── Read queries (dashboard) ───────────────────────────────────────────────────


def overview(dsn: str) -> dict[str, Any]:
    """Top-level totals + one summary row per crawled site."""
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM site")
            sites = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM document")
            docs = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM chunk")
            chunks = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM plan")
            plans = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM crawl_run")
            runs = cur.fetchone()[0]
            cur.execute(
                "SELECT s.id, s.domain, s.created_at, "
                "  count(DISTINCT d.id) AS documents, count(c.id) AS chunks, "
                "  max(d.fetched_at) AS last_fetched "
                "FROM site s "
                "LEFT JOIN document d ON d.site_id = s.id "
                "LEFT JOIN chunk c ON c.document_id = d.id "
                "GROUP BY s.id, s.domain, s.created_at "
                "ORDER BY s.domain"
            )
            site_rows = _rows(cur)
    return {
        "totals": {"sites": sites, "documents": docs, "chunks": chunks, "plans": plans, "runs": runs},
        "sites": site_rows,
    }


def list_documents(dsn: str, site_id: str) -> list[dict[str, Any]]:
    """Documents (crawled URLs) for one site with per-document chunk counts."""
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT d.id, d.url, d.title, d.content_hash, d.fetched_at, "
                "  count(c.id) AS chunks "
                "FROM document d LEFT JOIN chunk c ON c.document_id = d.id "
                "WHERE d.site_id = %s "
                "GROUP BY d.id, d.url, d.title, d.content_hash, d.fetched_at "
                "ORDER BY d.url",
                (site_id,),
            )
            return _rows(cur)


def get_document(dsn: str, document_id: str) -> dict[str, Any]:
    """One document's metadata plus its ordered chunks (the crawled content)."""
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT d.id, d.url, d.title, d.content_hash, d.fetched_at, s.domain "
                "FROM document d JOIN site s ON s.id = d.site_id WHERE d.id = %s",
                (document_id,),
            )
            head = _rows(cur)
            if not head:
                return {}
            cur.execute(
                "SELECT ord, title, text FROM chunk WHERE document_id = %s ORDER BY ord",
                (document_id,),
            )
            chunks = _rows(cur)
    return {"document": head[0], "chunks": chunks}


def list_runs(dsn: str, limit: int = 50) -> list[dict[str, Any]]:
    """Recent crawl runs, newest first (running rows surface at the top by time)."""
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, base_url, domain, kind, status, urls_discovered, pages_fetched, "
                "  pages_skipped, chunks_indexed, urls_filtered, error, started_at, finished_at "
                "FROM crawl_run ORDER BY started_at DESC LIMIT %s",
                (limit,),
            )
            return _rows(cur)


def list_plans(dsn: str, limit: int = 50) -> list[dict[str, Any]]:
    """Recent action plans (the action audit trail)."""
    with db.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, action_name, action_args, sensitivity, session_ref, "
                "  claimed, expires_at, created_at "
                "FROM plan ORDER BY created_at DESC LIMIT %s",
                (limit,),
            )
            return _rows(cur)


# ── Per-request LLM usage (counts only) ────────────────────────────────────────

_USAGE_LOGGER = logging.getLogger("copilot.usage")
_USAGE_FILE_LOCK = threading.Lock()


def log_llm_usage(
    correlation_id: str,
    usage: Any,
    *,
    mode: str,
    ui_step: int,
    guide: bool,
    status: str,
    tool: str,
) -> None:
    """One JSON line per chat request: LLM call/token COUNTS plus the outcome. `tool` is the
    action/tool NAME only — never labels, typed values, prompt text or the snapshot. When
    COPILOT_USAGE_LOG is set the line is also appended to that file (the bench reads it)."""
    line = json.dumps({
        "event": "llm_usage",
        "correlation_id": correlation_id,
        "llm_calls": getattr(usage, "llm_calls", 0),
        "prompt_tokens": getattr(usage, "prompt_tokens", 0),
        "completion_tokens": getattr(usage, "completion_tokens", 0),
        "usage_missing": getattr(usage, "usage_missing", 0),
        "cost_usd": round(getattr(usage, "cost_usd", 0.0), 8),
        "cost_missing": getattr(usage, "cost_missing", 0),
        "mode": mode,
        "ui_step": ui_step,
        "guide": guide,
        "status": status,
        "tool": tool,
    })
    _USAGE_LOGGER.info(line)
    trace.event("chat.usage", meta={k: v for k, v in json.loads(line).items() if k != "event"})
    path = load_config().usage_log_path
    if path:
        with _USAGE_FILE_LOCK, open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
