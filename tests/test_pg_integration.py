"""Postgres/pgvector integration tests.

Skipped cleanly unless DATABASE_URL points at a reachable Postgres with pgvector
(e.g. the docker-compose `db` service). Covers: schema round-trip, vector search
returns the seeded chunk, and the single-use plan claim (incl. a concurrent race).
"""

import asyncio
import os
import uuid

import pytest

DATABASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="DATABASE_URL not set")

psycopg = pytest.importorskip("psycopg")

from copilot import db  # noqa: E402
from copilot.knowledge.pg_index import PgKnowledgeIndex  # noqa: E402
from copilot.store import PgPlanStore, PlanConflict, PlanNotFound  # noqa: E402


@pytest.fixture(autouse=True)
def clean_db():
    db.ensure_schema(DATABASE_URL)
    with db.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE plan, chunk, document, site RESTART IDENTITY CASCADE")
        conn.commit()
    yield


def _seed_chunk(vector: list[float], text: str, source: str) -> None:
    site_id = str(uuid.uuid4())
    doc_id = str(uuid.uuid4())
    with db.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO site (id, domain) VALUES (%s, %s)", (site_id, source + ".test"))
            cur.execute(
                "INSERT INTO document (id, site_id, url, title, content_hash) "
                "VALUES (%s, %s, %s, %s, %s)",
                (doc_id, site_id, "/" + source, source, "h"),
            )
            cur.execute(
                "INSERT INTO chunk (id, document_id, ord, text, source, title, embedding) "
                "VALUES (%s, %s, 0, %s, %s, %s, %s::vector)",
                (str(uuid.uuid4()), doc_id, text, source, source, db.format_vector(vector)),
            )
        conn.commit()


class _StubEmbedder:
    def __init__(self, vec: list[float]) -> None:
        self._vec = vec

    def embed(self, texts):
        return [self._vec for _ in texts]


def test_schema_round_trip():
    v = [0.1] * db.EMBED_DIM
    _seed_chunk(v, "hello world", "doc")
    with db.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM chunk")
            assert cur.fetchone()[0] == 1


def test_vector_search_returns_seeded_chunk():
    target = [1.0] + [0.0] * (db.EMBED_DIM - 1)
    _seed_chunk(target, "the answer you want", "match")
    # Seed distractor chunks so the planner exercises the HNSW index path (a 2-row
    # table seq-scans and would mask an index-recall bug). Each distractor points a
    # different unit axis, so none is close to `target`.
    for axis in range(1, 16):
        v = [0.0] * db.EMBED_DIM
        v[axis] = 1.0
        _seed_chunk(v, f"unrelated {axis}", f"miss{axis}")

    index = PgKnowledgeIndex(DATABASE_URL, _StubEmbedder(target), top_k=1, min_score=0.5)
    results = index.retrieve("query")
    assert len(results) == 1
    chunk, score = results[0]
    assert chunk.source == "match"
    assert score > 0.9


def test_vector_search_surfaces_document_url():
    # Citations for crawled content resolve their url from document.url (joined at
    # query time), not the KB_SOURCE_BASE_URL derivation used for the file corpus.
    target = [1.0] + [0.0] * (db.EMBED_DIM - 1)
    _seed_chunk(target, "the answer you want", "match")
    index = PgKnowledgeIndex(DATABASE_URL, _StubEmbedder(target), top_k=1, min_score=0.5)
    chunk, _score = index.retrieve("query")[0]
    assert chunk.url == "/match"      # _seed_chunk stored document.url = "/" + source


async def test_plan_claim_single_use():
    store = PgPlanStore(DATABASE_URL)
    plan_id = await store.create_plan("checkout", {"quantity": 1}, 3, "sess-1", "cid-1", 900)

    got = await store.get_plan(plan_id, "sess-1")
    assert got["action_name"] == "checkout"
    assert got["action_args"] == {"quantity": 1}

    # Wrong session → not found (ownership check).
    with pytest.raises(PlanNotFound):
        await store.get_plan(plan_id, "other")

    claimed = await store.claim_plan(plan_id, "sess-1")
    assert claimed["action_name"] == "checkout"

    # Second claim loses.
    with pytest.raises(PlanConflict):
        await store.claim_plan(plan_id, "sess-1")


async def test_plan_claim_is_atomic_under_concurrency():
    store = PgPlanStore(DATABASE_URL)
    plan_id = await store.create_plan("checkout", {"quantity": 2}, 3, "s", "c", 900)

    results = await asyncio.gather(
        store.claim_plan(plan_id, "s"),
        store.claim_plan(plan_id, "s"),
        return_exceptions=True,
    )
    wins = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, PlanConflict)]
    assert len(wins) == 1
    assert len(conflicts) == 1


async def test_expired_plan_cannot_be_claimed():
    store = PgPlanStore(DATABASE_URL)
    plan_id = await store.create_plan("checkout", {"quantity": 1}, 3, "s", "c", ttl_seconds=-1)
    with pytest.raises(PlanConflict):
        await store.claim_plan(plan_id, "s")


def test_site_domain_scoping_excludes_foreign_corpus():
    """KB_SITE_DOMAIN pins retrieval to one site (incident 2026-07-16: leftover
    docs.cdp.coinbase.com pages out-voted the host site's own help corpus)."""
    v = [1.0] + [0.0] * (db.EMBED_DIM - 1)
    _seed_chunk(v, "our platform is the steam clone", "ours")     # domain ours.test
    _seed_chunk(v, "AgentKit is a modular toolkit", "foreign")    # domain foreign.test

    unscoped = PgKnowledgeIndex(DATABASE_URL, _StubEmbedder(v), top_k=4, min_score=0.3)
    assert {c.source for c, _ in unscoped.retrieve("what is the platform?")} == {"ours", "foreign"}

    scoped = PgKnowledgeIndex(
        DATABASE_URL, _StubEmbedder(v), top_k=4, min_score=0.3, site_domain="ours.test"
    )
    hits = scoped.retrieve("what is the platform?")
    assert [c.source for c, _ in hits] == ["ours"]
    assert hits[0][0].text == "our platform is the steam clone"

    other = PgKnowledgeIndex(
        DATABASE_URL, _StubEmbedder(v), top_k=4, min_score=0.3, site_domain="nosuch.test"
    )
    assert other.retrieve("what is the platform?") == []


def test_pg_extension_token_roundtrip():
    from copilot.token_store import PgExtensionTokenStore

    store = PgExtensionTokenStore(DATABASE_URL)

    async def go():
        rec, plaintext = await store.create("ext-user:pg", "laptop", 30)
        assert (await store.verify(plaintext)).token_id == rec.token_id
        assert await store.verify(plaintext[:-1] + ("A" if plaintext[-1] != "A" else "B")) is None
        assert any(r.token_id == rec.token_id for r in await store.list())
        assert await store.revoke(rec.token_id) is True
        assert await store.verify(plaintext) is None
        assert await store.revoke("000000000000") is False

    asyncio.run(go())


def test_pg_accounts_usage_history_roundtrip():
    import datetime as _dt

    from copilot.accounts import PgAccountStore, UsernameTaken
    from copilot.token_store import PgExtensionTokenStore

    store = PgAccountStore(DATABASE_URL)
    tokens = PgExtensionTokenStore(DATABASE_URL)
    user = f"u{uuid.uuid4().hex[:8]}"

    async def go():
        acc = await store.create(user, "pg password 1", None)
        with pytest.raises(UsernameTaken):
            await store.create(user, "other pass 22", None)
        assert (await store.get(user)).id == acc.id
        assert (await store.update(user, daily_quota=5)).daily_quota == 5
        assert (await store.update(user, disabled=True)).disabled_at is not None
        await store.add_usage(acc.user_ref, "2026-11-20", 1, 0.001)
        await store.add_usage(acc.user_ref, "2026-11-20", 2, 0.002)
        m, c = await store.usage(acc.user_ref, "2026-11-20")
        assert m == 3 and abs(c - 0.003) < 1e-9
        await store.add_history(acc.user_ref, "user", "hello", {"k": 1})
        await store.add_history(acc.user_ref, "assistant", "hi", None)
        rows = await store.history(acc.user_ref, 10)
        assert [r["text"] for r in rows] == ["hello", "hi"] and rows[0]["meta"] == {"k": 1}
        future = _dt.datetime.now(tz=_dt.timezone.utc) + _dt.timedelta(days=1)
        assert await store.prune_history(future) >= 2
        _, plaintext = await tokens.create(acc.user_ref, "", 30)
        assert await tokens.revoke_user(acc.user_ref) == 1
        assert await tokens.verify(plaintext) is None

    asyncio.run(go())


def test_pg_feedback_upsert_count_and_list():
    import datetime as _dt

    from copilot.accounts import PgAccountStore

    store = PgAccountStore(DATABASE_URL)
    user = f"ext-guest:{uuid.uuid4().hex[:8]}"
    row = {"user_ref": user, "turn_id": "ext-abc", "rating": "down", "reasons": ["stopped_early"], "note": "dừng",
           "origin": "https://shop.example", "outcome": "done", "client_version": "0.1.0"}

    async def go():
        await store.add_feedback(row)
        await store.add_feedback({**row, "rating": "up", "reasons": []})  # a later vote replaces the first
        since = _dt.datetime.now(tz=_dt.timezone.utc) - _dt.timedelta(minutes=5)
        assert await store.feedback_count_since(user, since) == 1
        mine = [r for r in await store.list_feedback("", since, 1000) if r["user_ref"] == user]
        assert len(mine) == 1 and mine[0]["rating"] == "up" and mine[0]["reasons"] == []
        assert not [r for r in await store.list_feedback("down", since, 1000) if r["user_ref"] == user]

    asyncio.run(go())


def test_pg_feedback_case_put_get_flag_delete_prune():
    import datetime as _dt

    from copilot.accounts import PgAccountStore

    store = PgAccountStore(DATABASE_URL)
    user = f"ext-guest:{uuid.uuid4().hex[:8]}"
    row = {"user_ref": user, "turn_id": "ext-case1", "rating": "down", "reasons": [], "note": "",
           "origin": "https://shop.example", "outcome": "done", "client_version": "0.1.0"}

    async def go():
        since = _dt.datetime.now(tz=_dt.timezone.utc) - _dt.timedelta(minutes=5)
        await store.add_feedback(row)
        mine = lambda rows: [r for r in rows if r["user_ref"] == user]  # noqa: E731
        assert mine(await store.list_feedback("down", since, 1000))[0]["has_case"] is False
        await store.put_case(user, "ext-case1", {"steps": [{"cid": "ext-case1-s1"}], "final_page": {"title": "Giỏ"}})
        await store.put_case(user, "ext-case1", {"steps": [{"cid": "ext-case1-s1"}], "final_page": {"title": "Cart"}})
        assert mine(await store.list_feedback("down", since, 1000))[0]["has_case"] is True
        case = await store.get_case(user, "ext-case1")
        assert case["final_page"]["title"] == "Cart" and case["ts"]
        assert await store.delete_case(user, "ext-case1") == 1 and await store.get_case(user, "ext-case1") is None
        await store.put_case(user, "ext-case2", {"steps": []})
        assert await store.prune_cases(_dt.datetime.now(tz=_dt.timezone.utc) - _dt.timedelta(days=1)) >= 0
        assert await store.get_case(user, "ext-case2") is not None
        assert await store.delete_cases(user) == 1

    asyncio.run(go())


def test_pg_admin_sessions_and_usage_since():
    from copilot.accounts import PgAccountStore
    from copilot.admin_users import PgAdminStore

    store, accounts = PgAdminStore(DATABASE_URL), PgAccountStore(DATABASE_URL)
    name, ref = f"adm{uuid.uuid4().hex[:8]}", f"ext-user:{uuid.uuid4().hex[:8]}"

    async def go():
        assert await store.get(name) is None
        await store.set_password(name, "Zr7-quiet-Lantern_92", must_change=True)
        assert (await store.get(name)).must_change is True
        one, two = await store.open_session(name), await store.open_session(name)
        assert (await store.session_admin(one)).username == name
        await store.close_session(one)
        assert await store.session_admin(one) is None and await store.session_admin(two) is not None
        await store.set_password(name, "mossy!Tugboat.418-K", must_change=False)
        assert await store.session_admin(two) is None and (await store.get(name)).must_change is False
        await accounts.add_usage(ref, "2026-11-20", 2, 0.5)
        await accounts.add_usage(ref, "2026-11-19", 1, 0.1)
        assert [r for r in await accounts.usage_since("2026-11-20") if r[0] == ref] == [(ref, "2026-11-20", 2, 0.5)]

    asyncio.run(go())
