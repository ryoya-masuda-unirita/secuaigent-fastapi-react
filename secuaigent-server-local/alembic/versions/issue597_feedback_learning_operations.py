"""files に learning_operation_id を足し、local_operation_guards を作る

移植元 Liquibase の ``files/changeset-003-add-learning-operation-id`` と
``operation_guards/changeset-001-create-local-operation-guards``（NAW-1419）の移植（#597）。

Revision ID: issue597
Revises: issue253
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "issue597"
down_revision: str | None = "issue253"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """``files.learning_operation_id`` 列と ``local_operation_guards`` テーブルを作る。"""
    with op.batch_alter_table("files") as batch_op:
        batch_op.add_column(
            sa.Column("learning_operation_id", sa.String(32), nullable=True)
        )
    op.create_table(
        "local_operation_guards",
        sa.Column("tenant_id", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("operation_id", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint(
            "tenant_id", "kind", "operation_id", name="pk_local_operation_guards"
        ),
    )


def downgrade() -> None:
    """upgrade で作った列とテーブルを削除する。"""
    op.drop_table("local_operation_guards")
    with op.batch_alter_table("files") as batch_op:
        batch_op.drop_column("learning_operation_id")
