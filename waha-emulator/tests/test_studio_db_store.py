"""ワークフローの DB 保存（PostgreSQL）の実 DB テスト（#644）。

`WAHA_STUDIO_TEST_DATABASE_URL` を設定したときだけ動かす（未設定なら skip）。
テストごとに専用のスキーマ（`waha_test_<hex>`）を作り、最後に消す。

    WAHA_STUDIO_TEST_DATABASE_URL=postgresql://secuaigent_onprem:secuaigent_onprem_password@127.0.0.1:15432/secuaigent_onprem \\
        uv run python -m pytest tests/test_studio_db_store.py
"""

import os
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import httpx
import psycopg
import pytest
from psycopg import sql

from tests.conftest import ADMIN_AUTH_HEADERS, make_settings, running_emulator
from tests.studio_support import flow_data
from waha_emulator.main import create_app
from waha_emulator.workflows.db_store import (
    STORE_TIMEOUT_MESSAGE,
    DbGraphStore,
    RevisionConflictError,
    ServiceIdConflictError,
    StoreDataError,
    StoreTimeoutError,
)

DATABASE_URL = os.environ.get("WAHA_STUDIO_TEST_DATABASE_URL", "")
ADMIN = "/admin/workflows"

pytestmark = pytest.mark.skipif(
    not DATABASE_URL, reason="WAHA_STUDIO_TEST_DATABASE_URL が未設定"
)


@pytest.fixture
def schema() -> Iterator[str]:
    """テスト専用のスキーマ名を返し、終わったらスキーマを消す。

    Yields
    ------
    str
        スキーマ名。
    """
    name = f"waha_test_{uuid.uuid4().hex[:12]}"
    yield name
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name))
        )


def _rows(schema: str, query: str) -> list[tuple[Any, ...]]:
    """スキーマ名を埋めた SQL を流し、行を返す。

    Parameters
    ----------
    schema : str
        スキーマ名。
    query : str
        `{schema}` を含む SQL。

    Returns
    -------
    list[tuple[Any, ...]]
        行。
    """
    with psycopg.connect(DATABASE_URL) as conn:
        return conn.execute(
            sql.SQL(query).format(schema=sql.Identifier(schema))
        ).fetchall()


def test_write_inserts_rows_and_history(schema: str) -> None:
    """作成すると、ワークフロー・サービス ID・履歴（create）が入り、読み直せること"""
    store = DbGraphStore(DATABASE_URL, schema)

    store.create("wf-1", flow_data("wf-1", service_ids=["a", "b"]))

    assert store.exists("wf-1")
    assert store.load_all() == [("wf-1", flow_data("wf-1", service_ids=["a", "b"]))]
    assert _rows(schema, "SELECT id, name, revision FROM {schema}.workflows") == [
        ("wf-1", "推敲 wf-1", 1)
    ]
    assert _rows(
        schema,
        "SELECT service_id, workflow_id FROM {schema}.workflow_service_ids"
        " ORDER BY service_id",
    ) == [("a", "wf-1"), ("b", "wf-1")]
    assert _rows(
        schema, "SELECT workflow_id, revision, action FROM {schema}.workflow_history"
    ) == [("wf-1", 1, "create")]


def test_update_increments_revision_and_replaces_service_ids(schema: str) -> None:
    """更新すると、版が増え、サービス ID が入れ替わり、履歴（update）が足されること"""
    store = DbGraphStore(DATABASE_URL, schema)
    store.create("wf-1", flow_data("wf-1", service_ids=["a"]))

    store.update("wf-1", flow_data("wf-1", service_ids=["b"]), 1)

    assert _rows(schema, "SELECT revision FROM {schema}.workflows") == [(2,)]
    assert _rows(schema, "SELECT service_id FROM {schema}.workflow_service_ids") == [
        ("b",)
    ]
    assert _rows(
        schema,
        "SELECT revision, action, definition->'serviceIds'"
        " FROM {schema}.workflow_history ORDER BY history_id",
    ) == [(1, "create", ["a"]), (2, "update", ["b"])]


def test_update_with_stale_revision_changes_nothing(schema: str) -> None:
    """条件付き更新は先行だけ成功し、古いrevisionでは定義・ID・履歴を変えないこと"""
    store = DbGraphStore(DATABASE_URL, schema)
    assert store.create("wf-1", flow_data("wf-1", service_ids=["a"])) == 1
    assert store.update("wf-1", flow_data("wf-1", service_ids=["first"]), 1) == 2

    with pytest.raises(RevisionConflictError):
        store.update("wf-1", flow_data("wf-1", service_ids=["stale"]), 1)

    snapshot = store.load_one_with_revision("wf-1")
    assert snapshot is not None
    assert snapshot[0]["serviceIds"] == ["first"]
    assert snapshot[1] == 2
    assert _rows(schema, "SELECT service_id FROM {schema}.workflow_service_ids") == [
        ("first",)
    ]
    assert _rows(
        schema, "SELECT revision FROM {schema}.workflow_history ORDER BY history_id"
    ) == [(1,), (2,)]


def test_delete_keeps_history(schema: str) -> None:
    """削除すると、行とサービス ID が消え、履歴（delete）は残ること。なくても失敗しないこと"""
    store = DbGraphStore(DATABASE_URL, schema)
    store.create("wf-1", flow_data("wf-1"))

    store.delete("wf-1")
    store.delete("wf-1")

    assert not store.exists("wf-1")
    assert _rows(schema, "SELECT count(*) FROM {schema}.workflow_service_ids") == [(0,)]
    assert _rows(
        schema, "SELECT action FROM {schema}.workflow_history ORDER BY history_id"
    ) == [("create",), ("delete",)]


def test_value_rejected_by_jsonb_raises_store_data_error(schema: str) -> None:
    """jsonb に入らない文字（NUL）を含む定義は StoreDataError になり、何も書かれないこと"""
    store = DbGraphStore(DATABASE_URL, schema)
    data = flow_data("wf-1")
    data["name"] = "bad\u0000name"

    with pytest.raises(StoreDataError):
        store.create("wf-1", data)

    assert not store.exists("wf-1")
    assert _rows(schema, "SELECT count(*) FROM {schema}.workflow_history") == [(0,)]


def test_duplicate_service_id_is_rejected_by_unique_constraint(schema: str) -> None:
    """別のワークフローと同じサービス ID を書くと一意制約で弾かれ、何も書かれないこと"""
    store = DbGraphStore(DATABASE_URL, schema)
    store.create("wf-1", flow_data("wf-1", service_ids=["shared"]))

    with pytest.raises(ServiceIdConflictError):
        store.create("wf-2", flow_data("wf-2", service_ids=["shared"]))

    assert [graph_id for graph_id, _ in store.load_all()] == ["wf-1"]
    assert _rows(schema, "SELECT count(*) FROM {schema}.workflow_history") == [(1,)]


def test_concurrent_create_same_id_keeps_exactly_one_definition(schema: str) -> None:
    """別接続から同じIDを同時作成しても、一方だけ成功し先行定義を上書きしないこと"""
    first_store = DbGraphStore(DATABASE_URL, schema)
    second_store = DbGraphStore(DATABASE_URL, schema)
    barrier = Barrier(2)
    definitions = [
        flow_data("wf-1", service_ids=["candidate-a"]),
        flow_data("wf-1", service_ids=["candidate-b"]),
    ]

    def create(store: DbGraphStore, data: dict[str, Any]) -> object:
        barrier.wait()
        try:
            return store.create("wf-1", data)
        except ServiceIdConflictError as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(create, (first_store, second_store), definitions))

    assert sum(result == 1 for result in results) == 1
    assert sum(isinstance(result, ServiceIdConflictError) for result in results) == 1
    stored = first_store.load_one_with_revision("wf-1")
    assert stored is not None
    definition, revision = stored
    assert definition in definitions
    assert revision == 1
    assert _rows(schema, "SELECT count(*) FROM {schema}.workflows") == [(1,)]
    assert _rows(schema, "SELECT count(*) FROM {schema}.workflow_history") == [(1,)]
    assert _rows(schema, "SELECT count(*) FROM {schema}.workflow_service_ids") == [(1,)]


def test_ensure_schema_keeps_existing_rows(schema: str) -> None:
    """表があるときに作り直しても、データが残ること"""
    DbGraphStore(DATABASE_URL, schema).create("wf-1", flow_data("wf-1"))

    store = DbGraphStore(DATABASE_URL, schema)

    assert store.exists("wf-1")


def test_repr_does_not_show_database_url(schema: str) -> None:
    """表現に接続先（パスワード）が出ないこと"""
    store = DbGraphStore(DATABASE_URL, schema)

    assert DATABASE_URL not in repr(store)


def test_connection_sets_lock_and_statement_timeouts(schema: str) -> None:
    """各接続に設定したロック待ち・SQL実行タイムアウトが適用されること"""
    store = DbGraphStore(
        DATABASE_URL, schema, lock_timeout_ms=123, statement_timeout_ms=456
    )

    with store._connect() as conn:
        settings = conn.execute(
            "SELECT current_setting('lock_timeout'),"
            " current_setting('statement_timeout')"
        ).fetchone()

    assert settings == ("123ms", "456ms")


def test_row_lock_timeout_rolls_back_and_store_can_be_reused(schema: str) -> None:
    """別接続の行ロックを短時間で打ち切り、解放後は同じStoreで更新できること"""
    store = DbGraphStore(
        DATABASE_URL, schema, lock_timeout_ms=100, statement_timeout_ms=2_000
    )
    store.create("wf-1", flow_data("wf-1", service_ids=["before"]))

    with psycopg.connect(DATABASE_URL) as blocker:
        blocker.execute(
            sql.SQL("SELECT id FROM {}.workflows WHERE id = %s FOR UPDATE").format(
                sql.Identifier(schema)
            ),
            ("wf-1",),
        )
        started = time.monotonic()
        with pytest.raises(StoreTimeoutError, match="タイムアウト"):
            store.update("wf-1", flow_data("wf-1", service_ids=["blocked"]), 1)
        elapsed = time.monotonic() - started
        assert elapsed < 1.0

    assert store.update("wf-1", flow_data("wf-1", service_ids=["after"]), 1) == 2
    updated = store.load_one("wf-1")
    assert updated is not None
    assert updated["serviceIds"] == ["after"]


async def test_admin_api_returns_safe_503_for_row_lock_timeout(schema: str) -> None:
    """DBロック待ち超過は秘密を含まない503となり、ロック解放後に更新できること"""
    store = DbGraphStore(
        DATABASE_URL, schema, lock_timeout_ms=100, statement_timeout_ms=2_000
    )
    store.create("wf-1", flow_data("wf-1"))
    settings = make_settings(
        WAHA_STUDIO_DATABASE_URL=DATABASE_URL,
        WAHA_STUDIO_DB_SCHEMA=schema,
        WORKFLOW_DB_LOCK_TIMEOUT_MS=100,
        WORKFLOW_DB_STATEMENT_TIMEOUT_MS=2_000,
    )

    async with running_emulator(settings, store=store) as (_, client):
        current = await client.get(f"{ADMIN}/wf-1")
        revision = current.json()["revision"]
        with psycopg.connect(DATABASE_URL) as blocker:
            blocker.execute(
                sql.SQL("SELECT id FROM {}.workflows WHERE id = %s FOR UPDATE").format(
                    sql.Identifier(schema)
                ),
                ("wf-1",),
            )
            response = await client.put(
                f"{ADMIN}/wf-1",
                json={
                    **flow_data("wf-1", service_ids=["blocked"]),
                    "revision": revision,
                },
            )
        assert response.status_code == 503
        assert response.json() == {"detail": STORE_TIMEOUT_MESSAGE}
        assert DATABASE_URL not in response.text

        recovered = await client.put(
            f"{ADMIN}/wf-1",
            json={**flow_data("wf-1", service_ids=["after"]), "revision": revision},
        )
    assert recovered.status_code == 200
    assert recovered.json()["serviceIds"] == ["after"]


async def test_admin_api_saves_to_db_and_survives_restart(schema: str) -> None:
    """管理用 API で作成したワークフローが DB に入り、エミュレーターを作り直しても残って呼べること"""
    settings = make_settings(
        WAHA_STUDIO_DATABASE_URL=DATABASE_URL, WAHA_STUDIO_DB_SCHEMA=schema
    )
    async with running_emulator(settings, store=DbGraphStore(DATABASE_URL, schema)) as (
        _,
        client,
    ):
        created = await client.post(ADMIN, json=flow_data("polish"))
        assert created.status_code == 201
        conflict = await client.post(
            ADMIN, json=flow_data("other", service_ids=["polish"])
        )
        assert conflict.status_code == 409

    async with running_emulator(settings, store=DbGraphStore(DATABASE_URL, schema)) as (
        _,
        client,
    ):
        listed = await client.get(ADMIN)
        run = await client.post(f"{ADMIN}/polish/run", json={"question": "こんにちは"})

    assert [w["id"] for w in listed.json()] == ["polish"]
    assert run.status_code == 200
    assert _rows(schema, "SELECT id FROM {schema}.workflows") == [("polish",)]


async def test_create_app_uses_database_url_from_settings(schema: str) -> None:
    """保存場所を渡さなければ、設定の WAHA_STUDIO_DATABASE_URL の DB に保存すること"""
    settings = make_settings(
        WAHA_STUDIO_DATABASE_URL=DATABASE_URL, WAHA_STUDIO_DB_SCHEMA=schema
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://waha.test",
            headers=ADMIN_AUTH_HEADERS,
        ) as client:
            created = await client.post(ADMIN, json=flow_data("polish"))

    assert created.status_code == 201
    assert _rows(schema, "SELECT id FROM {schema}.workflows") == [("polish",)]


def test_migration_is_conditional_and_records_one_history_row(schema: str) -> None:
    """元定義が一致する時だけ移行し、競合時は値も履歴も変えない。"""
    import copy

    from waha_emulator.workflows.flow_migration import migrate_v3

    store = DbGraphStore(DATABASE_URL, schema)
    original = flow_data("wf-1", service_ids=["service"])
    store.create("wf-1", original)
    outdated = copy.deepcopy(original)
    outdated["nodes"][1]["config"]["instruction"] = "古い内容"
    migrated = migrate_v3(original)
    assert not store.migrate_if_unchanged("wf-1", outdated, migrated)
    assert store.load_one("wf-1") == original
    assert store.migrate_if_unchanged("wf-1", original, migrated)
    assert not store.migrate_if_unchanged("wf-1", original, migrated)
    assert store.load_one("wf-1") == migrated
    assert _rows(
        schema,
        "SELECT revision, action FROM {schema}.workflow_history ORDER BY revision",
    ) == [(1, "create"), (2, "update")]
    assert _rows(
        schema, "SELECT service_id, workflow_id FROM {schema}.workflow_service_ids"
    ) == [("service", "wf-1")]


def test_migration_waits_for_user_update_and_does_not_overwrite_it(schema: str) -> None:
    """行ロックが解放された後、同時更新を検知して移行を書き込まない。"""
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event

    from psycopg.types.json import Jsonb

    from waha_emulator.workflows.flow_migration import migrate_v3

    store = DbGraphStore(DATABASE_URL, schema)
    original = flow_data("wf-1")
    store.create("wf-1", original)
    edited = flow_data("wf-1")
    edited["name"] = "並行更新"
    started = Event()

    def migrate() -> bool:
        started.set()
        return store.migrate_if_unchanged("wf-1", original, migrate_v3(original))

    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(
            sql.SQL(
                "UPDATE {}.workflows SET definition = %s, name = %s, revision = revision + 1 WHERE id = %s"
            ).format(sql.Identifier(schema)),
            (Jsonb(edited), edited["name"], "wf-1"),
        )
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(migrate)
            assert started.wait(5)
            with pytest.raises(TimeoutError):
                future.result(timeout=0.2)
            conn.commit()
            assert future.result(timeout=5) is False
    assert store.load_one("wf-1") == edited
    assert _rows(schema, "SELECT revision FROM {schema}.workflows") == [(2,)]
    assert _rows(schema, "SELECT revision, action FROM {schema}.workflow_history") == [
        (1, "create")
    ]


def test_migration_rolls_back_if_history_write_fails(schema: str) -> None:
    """履歴追記で失敗した場合、定義と版番号もトランザクション全体で戻る。"""
    from waha_emulator.workflows.flow_migration import migrate_v3

    class BrokenHistoryStore(DbGraphStore):
        def _add_history(self, *args: Any, **kwargs: Any) -> None:
            raise RuntimeError("history write failed")

    store = DbGraphStore(DATABASE_URL, schema)
    original = flow_data("wf-1")
    store.create("wf-1", original)
    failing = BrokenHistoryStore(DATABASE_URL, schema)
    with pytest.raises(RuntimeError, match="history write failed"):
        failing.migrate_if_unchanged("wf-1", original, migrate_v3(original))
    assert store.load_one("wf-1") == original
    assert _rows(schema, "SELECT revision FROM {schema}.workflows") == [(1,)]
    assert _rows(schema, "SELECT revision, action FROM {schema}.workflow_history") == [
        (1, "create")
    ]
