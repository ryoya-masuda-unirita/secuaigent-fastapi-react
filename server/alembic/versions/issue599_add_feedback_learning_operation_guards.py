"""Add feedback_learning_operation_guards table

Revision ID: issue599
Revises: issue595
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "issue599"
down_revision: str | None = "issue595"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """マイグレーションを適用する。"""
    # 移植元 changeset 001（主キー・テナント FK）と 002（学習対象・状態・後片付けの列）を合わせる
    op.create_table(
        "feedback_learning_operation_guards",
        sa.Column("tenant_id", sa.String(32), nullable=False),
        sa.Column("operation_id", sa.String(32), nullable=False),
        sa.Column("index_id", sa.String(32), nullable=True),
        sa.Column("feedback_id", sa.String(32), nullable=True),
        sa.Column("room_id", sa.String(32), nullable=True),
        sa.Column(
            "state", sa.String(24), nullable=False, server_default="LEGACY_UNKNOWN"
        ),
        sa.Column("cleanup_storage_url", sa.String(2048), nullable=True),
        sa.Column("cleanup_vector_ids", sa.Text(), nullable=True),
        sa.Column("cleanup_vdb_endpoint_id", sa.String(32), nullable=True),
        sa.Column("cleanup_vdb_endpoint_url", sa.String(255), nullable=True),
        sa.PrimaryKeyConstraint(
            "tenant_id", "operation_id", name="pk_feedback_learning_operation_guards"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="CASCADE",
            name="fk_feedback_learning_operation_guards_tenant",
        ),
    )


def downgrade() -> None:
    """マイグレーションを取り消す。"""
    op.drop_table("feedback_learning_operation_guards")
