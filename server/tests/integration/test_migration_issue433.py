"""マイグレーション issue433（`message_contents.message_id` の索引）の結合テスト。

PostgreSQL ではなくインメモリ SQLite に移行前のテーブルを作り、マイグレーションの
`upgrade()`・`downgrade()` をそのまま実行して、索引が作られ・消えることを確かめる。
性能（実行計画）は PostgreSQL でしか確かめられないため、`docs/issue-433/08_動作確認.md` に記録する。
"""

import pytest
import sqlalchemy as sa

from app.models.message import MessageContent
from tests.helpers import index_columns, load_migration, run_migration

_MIGRATION_FILE = "issue433_add_message_contents_message_id_index.py"
_INDEX_NAME = "message_contents_message_id_idx"


@pytest.fixture
def connection(sqlite_connection: sa.Connection) -> sa.Connection:
    """移行前の `message_contents`（`message_id` の索引なし）を持つ接続を返す。"""
    metadata = sa.MetaData()
    sa.Table(
        "message_contents",
        metadata,
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("message_id", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    metadata.create_all(sqlite_connection)
    return sqlite_connection


def test_migration_follows_latest_revision() -> None:
    """マイグレーションの前が、直前の先頭（issue309）であること"""
    migration = load_migration(_MIGRATION_FILE)

    assert migration.revision == "issue433"
    assert migration.down_revision == "issue309"


def test_upgrade_creates_message_id_index(connection: sa.Connection) -> None:
    """upgrade で、message_id だけの索引ができること"""
    assert _INDEX_NAME not in index_columns(connection, "message_contents")

    run_migration(connection, _MIGRATION_FILE, "upgrade")

    assert index_columns(connection, "message_contents")[_INDEX_NAME] == ["message_id"]


def test_downgrade_drops_message_id_index(connection: sa.Connection) -> None:
    """downgrade で、索引が消えること"""
    run_migration(connection, _MIGRATION_FILE, "upgrade")

    run_migration(connection, _MIGRATION_FILE, "downgrade")

    assert _INDEX_NAME not in index_columns(connection, "message_contents")


def test_model_declares_the_same_index() -> None:
    """モデルが、マイグレーションと同じ名前・列の索引を宣言していること（ずれると差分が出る）"""
    table: sa.Table = MessageContent.__table__  # type: ignore[attr-defined]
    indexes = {
        str(index.name): [c.name for c in index.columns] for index in table.indexes
    }

    assert indexes[_INDEX_NAME] == ["message_id"]
