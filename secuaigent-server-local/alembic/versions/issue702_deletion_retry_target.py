"""local_operation_guards に削除の再試行対象を追加する。

Revision ID: issue702
Revises: issue585
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "issue702"
down_revision: str | None = "issue585"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """削除対象の照合用 SHA-256 を保持する列を追加する。"""
    with op.batch_alter_table("local_operation_guards") as batch_op:
        batch_op.add_column(sa.Column("retry_target", sa.String(64), nullable=True))


def downgrade() -> None:
    """削除対象の照合列を削除する。"""
    with op.batch_alter_table("local_operation_guards") as batch_op:
        batch_op.drop_column("retry_target")
