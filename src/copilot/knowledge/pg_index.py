"""Postgres/pgvector KnowledgeIndex — same `.retrieve()` contract as the in-memory Retriever.

Embeds the query, runs a pgvector cosine top-K over `chunk`, and applies the same
`min_score` abstain floor the in-memory `Retriever` uses. Returned as `[(Chunk, score)]`
so `retrieve_node` is agnostic to which index backs it. Connections are short-lived
per query (retrieve_node runs in LangGraph's threadpool under `ainvoke`).
"""

from __future__ import annotations

from copilot import db
from copilot.knowledge.chunker import Chunk
from copilot.knowledge.embedder import Embedder, embed_query


class PgKnowledgeIndex:
    def __init__(
        self,
        dsn: str,
        embedder: Embedder,
        top_k: int,
        min_score: float,
        site_id: str | None = None,
        site_domain: str = "",
    ) -> None:
        self._dsn = dsn
        self._embedder = embedder
        self._top_k = top_k
        self._min_score = min_score
        # Site scoping. A shared DB accumulates every site ever crawled (live incident
        # 2026-07-16: leftover docs.cdp.coinbase.com pages out-voted the steam-clone help
        # and answered "What is the platform?" with AgentKit). KB_SITE_DOMAIN pins
        # retrieval to one site's corpus; empty = unscoped (single-site DBs, dev).
        self._site_id = site_id
        self._site_domain = site_domain.strip()

    def retrieve(self, query: str) -> list[tuple[Chunk, float]]:
        if not query.strip():
            return []
        query_vec = db.format_vector(embed_query(self._embedder, query))

        # Always JOIN document so the true page URL travels with each chunk (used by
        # the citation builder for crawled/ingested corpora, where chunk.source is a
        # relative path). Optional site scoping adds a WHERE on the same join.
        params: list[object] = [query_vec]
        joins = "JOIN document d ON d.id = c.document_id "
        conditions: list[str] = []
        if self._site_id is not None:
            conditions.append("d.site_id = %s")
            params.append(self._site_id)
        if self._site_domain:
            joins += "JOIN site s ON s.id = d.site_id "
            conditions.append("s.domain = %s")
            params.append(self._site_domain)
        where = ("WHERE " + " AND ".join(conditions) + " ") if conditions else ""
        # cosine similarity = 1 - cosine distance (<=>). Order by distance asc = score desc.
        sql = (
            "SELECT c.id, c.text, c.source, c.title, d.url, d.title, "
            "1 - (c.embedding <=> %s::vector) AS score "
            "FROM chunk c "
            + joins
            + where
            + "ORDER BY c.embedding <=> %s::vector "
            "LIMIT %s"
        )
        params.append(query_vec)
        params.append(self._top_k)

        with db.connect(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()

        results: list[tuple[Chunk, float]] = []
        for row in rows:
            chunk_id, text, source, title, url, doc_title, score = row
            score = float(score)
            if score < self._min_score:
                continue
            results.append(
                (Chunk(id=str(chunk_id), text=text, source=source, title=title, url=url or "", doc_title=doc_title or ""), score)
            )
        return results
