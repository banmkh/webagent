"""Non-UUID plan ids against the Postgres store — no database needed.

The `plan.id` column is uuid-typed; a malformed caller-supplied id used to reach
psycopg and raise InvalidTextRepresentation, which the confirm/revise handlers'
catch-all turned into 500 internal_error. It must be a plain `plan_not_found`,
and it must never open a connection.
"""

import pytest

from copilot import store as store_mod


@pytest.mark.parametrize(
    "bad_id",
    ["plan_doesnotexist", "", "1", "123e4567-e89b-12d3-a456-42661417400", "'; DROP TABLE plan;--"],
)
async def test_pg_store_non_uuid_plan_id_is_not_found(monkeypatch, bad_id):
    async def _no_connect(*_a, **_k):
        raise AssertionError("connect_async called for a non-UUID plan id")

    monkeypatch.setattr(store_mod.db, "connect_async", _no_connect)
    pg = store_mod.PgPlanStore("postgresql://unused")
    with pytest.raises(store_mod.PlanNotFound):
        await pg.get_plan(bad_id, "sess")
    with pytest.raises(store_mod.PlanNotFound):
        await pg.claim_plan(bad_id, "sess")


def test_is_uuid_accepts_canonical_and_rejects_garbage():
    assert store_mod._is_uuid("00000000-0000-0000-0000-000000000000")
    assert store_mod._is_uuid("018d67de-dfd8-47b3-a55e-6997d3d78fee")
    assert not store_mod._is_uuid("plan_doesnotexist")
    assert not store_mod._is_uuid(None)  # type: ignore[arg-type]
