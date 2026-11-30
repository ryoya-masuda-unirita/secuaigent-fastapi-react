"""マイグレーション issue442（`messages` の `room_id`・`parent_id` の索引）の結合テスト。

PostgreSQL ではなくインメモリ SQLite に移行前のテーブルを作り、マイグレーションの
`upgrade()`・`downgrade()` をそのまま実行して、索引が作られ・消えることを確かめる。
性能（実行計画）は PostgreSQL でしか確かめられないため、`docs/issue-442/08_動作確認.md` に記録する。
"""

import pytest
import sqlalchemy as sa

from app.models.message import Message
from tests.helpers import index_columns, load_migration, run_migration

_MIGRATION_FILE = "issue442_add_messages_room_and_parent_indexes.py"
_EXPECTED_INDEXES = {
    "messages_tenant_id_room_id_idx": ["tenant_id", "room_id"],
    "messages_parent_id_idx": ["parent_id"],
}


@pytest.fixture
def connection(sqlite_connection: sa.Connection) -> sa.Connection:
    """移行前の `messages`（`room_id`・`parent_id` の索引なし）を持つ接続を返す。"""
    metadata = sa.MetaData()
    sa.Table(
        "messages",
        metadata,
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("tenant_id", sa.String(32), nullable=False),
        sa.Column("room_id", sa.String(32), nullable=False),
        sa.Column("parent_id", sa.String(32), nullable=True),
    )
    metadata.create_all(sqlite_connection)
    return sqlite_connection


def test_migration_follows_latest_revision() -> None:
    """マイグレーションの前が、直前の先頭（issue433）であること"""
    migration = load_migration(_MIGRATION_FILE)

    assert migration.revision == "issue442"
    assert migration.down_revision == "issue433"


def test_upgrade_creates_room_and_parent_indexes(connection: sa.Connection) -> None:
    """upgrade で、(tenant_id, room_id) と parent_id の索引ができること"""
    assert not set(_EXPECTED_INDEXES) & set(index_columns(connection, "messages"))

    run_migration(connection, _MIGRATION_FILE, "upgrade")

    indexes = index_columns(connection, "messages")
    for name, columns in _EXPECTED_INDEXES.items():
        assert indexes[name] == columns


def test_downgrade_drops_both_indexes(connection: sa.Connection) -> None:
    """downgrade で、両方の索引が消えること"""
    run_migration(connection, _MIGRATION_FILE, "upgrade")

    run_migration(connection, _MIGRATION_FILE, "downgrade")

    assert not set(_EXPECTED_INDEXES) & set(index_columns(connection, "messages"))


def test_model_declares_the_same_indexes() -> None:
    """モデルが、マイグレーションと同じ名前・列・一意性の索引を宣言していること（ずれると差分が出る）"""
    table: sa.Table = Message.__table__  # type: ignore[attr-defined]
    declared = {str(index.name): index for index in table.indexes}

    for name, columns in _EXPECTED_INDEXES.items():
        index = declared[name]
        assert [c.name for c in index.columns] == columns
        # マイグレーションは、一意でない索引を作る
        assert not index.unique
