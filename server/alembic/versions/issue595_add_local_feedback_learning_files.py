"""Add local_feedback_learning_files table

Revision ID: issue595
Revises: issue460
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "issue595"
down_revision: str | None = "issue460"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """マイグレーションを適用する。"""
    op.create_table(
        "local_feedback_learning_files",
        sa.Column("tenant_id", sa.String(32), nullable=False),
        sa.Column("index_id", sa.String(32), nullable=False),
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("feedback_id", sa.String(32), nullable=True),
        sa.Column("room_id", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.PrimaryKeyConstraint(
            "tenant_id", "index_id", "id", name="pk_local_feedback_learning_files"
        ),
        sa.ForeignKeyConstraint(
            ["index_id", "tenant_id"],
            ["indexes.id", "indexes.tenant_id"],
            ondelete="CASCADE",
            name="fk_local_feedback_learning_files_index",
        ),
        sa.CheckConstraint(
            "deleted OR (created_at IS NOT NULL"
            " AND ((feedback_id IS NULL) <> (room_id IS NULL)))",
            name="ck_local_feedback_learning_files_subject",
        ),
    )
    # 一覧の学習先は対象ごとに引くため、未削除の行だけの部分インデックスを張る（移植元と同じ）
    op.create_index(
        "ix_local_feedback_learning_files_feedback",
        "local_feedback_learning_files",
        ["tenant_id", "feedback_id"],
        postgresql_where=sa.text("NOT deleted AND feedback_id IS NOT NULL"),
    )
    op.create_index(
        "ix_local_feedback_learning_files_room",
        "local_feedback_learning_files",
        ["tenant_id", "room_id"],
        postgresql_where=sa.text("NOT deleted AND room_id IS NOT NULL"),
    )


def downgrade() -> None:
    """マイグレーションを取り消す。"""
    op.drop_index(
        "ix_local_feedback_learning_files_room",
        table_name="local_feedback_learning_files",
    )
    op.drop_index(
        "ix_local_feedback_learning_files_feedback",
        table_name="local_feedback_learning_files",
    )
    op.drop_table("local_feedback_learning_files")
