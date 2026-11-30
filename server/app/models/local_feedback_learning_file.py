from datetime import datetime

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

# 未削除の行は、対象（フィードバックかルームの一方）と追加学習日時を持つ。削除の記録は、
# 追加の記録より先に届いたときのために主キーだけで持てるようにする（移植元と同じ制約）。
SUBJECT_CHECK = "deleted OR (created_at IS NOT NULL AND ((feedback_id IS NULL) <> (room_id IS NULL)))"


class LocalFeedbackLearningFile(SQLModel, table=True):
    """ローカル用サーバーで処理済みのフィードバック学習ファイルの参照。

    移植元 `local_feedback_learning_files` テーブル（NAW-1415）。学習データとベクトルは
    ローカル用サーバーが持ち、クラウドは一覧の学習先の表示と絞り込みのための参照だけを持つ。
    """

    __tablename__ = "local_feedback_learning_files"
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["index_id", "tenant_id"],
            ["indexes.id", "indexes.tenant_id"],
            ondelete="CASCADE",
            name="fk_local_feedback_learning_files_index",
        ),
        sa.CheckConstraint(
            SUBJECT_CHECK, name="ck_local_feedback_learning_files_subject"
        ),
        # マイグレーション issue595 と同じ名前・列・条件（autogenerate が削除の差分を出さないように揃える）
        sa.Index(
            "ix_local_feedback_learning_files_feedback",
            "tenant_id",
            "feedback_id",
            postgresql_where=sa.text("NOT deleted AND feedback_id IS NOT NULL"),
        ),
        sa.Index(
            "ix_local_feedback_learning_files_room",
            "tenant_id",
            "room_id",
            postgresql_where=sa.text("NOT deleted AND room_id IS NOT NULL"),
        ),
    )

    tenant_id: str = Field(max_length=32, primary_key=True)
    index_id: str = Field(max_length=32, primary_key=True)
    id: str = Field(max_length=36, primary_key=True)
    feedback_id: str | None = Field(default=None, max_length=32)
    room_id: str | None = Field(default=None, max_length=32)
    created_at: datetime | None = Field(
        default=None, sa_column=sa.Column(sa.DateTime(timezone=True), nullable=True)
    )
    deleted: bool = Field(
        default=False,
        sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false()),
    )
