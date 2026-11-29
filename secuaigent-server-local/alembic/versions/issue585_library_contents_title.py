"""library_contents に title を足す

移植元 Liquibase の ``library_contents/changeset-002-add-title``（NAW-1471）の移植（#585）。
セキュアアシスタントのライブラリのタイトルを、NAW ではなくローカルに持つ。
生成したタイトルが空のときは null。

Revision ID: issue585
Revises: issue597
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "issue585"
down_revision: str | None = "issue597"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """``library_contents.title`` 列を追加する。"""
    with op.batch_alter_table("library_contents") as batch_op:
        batch_op.add_column(sa.Column("title", sa.String(255), nullable=True))


def downgrade() -> None:
    """``library_contents.title`` 列を削除する。"""
    with op.batch_alter_table("library_contents") as batch_op:
        batch_op.drop_column("title")
