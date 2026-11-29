import sqlalchemy as sa
from sqlmodel import Field, SQLModel

# 状態の既定値。移植元は既存行を加えたときの値を LEGACY_UNKNOWN とした（changeset 002）
LEGACY_UNKNOWN_STATE = "LEGACY_UNKNOWN"


class FeedbackLearningOperationGuard(SQLModel, table=True):
    """フィードバックのクラウド追加学習の操作ガード。

    移植元 `feedback_learning_operation_guards` テーブル（NAW-1418・NAW-1419。changeset 001・002）。
    画面が発行した操作 ID ごとに、学習対象と実行状態、失敗時に消す外部データを持つ。
    検索データの列（`cleanup_vector_*`・`cleanup_vdb_*`）は移植元と同じ構成で持つが、
    こちらの追加学習は検索データを作らないため使わない。
    """

    __tablename__ = "feedback_learning_operation_guards"

    tenant_id: str = Field(
        max_length=32,
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    operation_id: str = Field(max_length=32, primary_key=True)
    index_id: str | None = Field(default=None, max_length=32)
    feedback_id: str | None = Field(default=None, max_length=32)
    room_id: str | None = Field(default=None, max_length=32)
    state: str = Field(
        default=LEGACY_UNKNOWN_STATE,
        sa_column=sa.Column(
            sa.String(24), nullable=False, server_default=LEGACY_UNKNOWN_STATE
        ),
    )
    cleanup_storage_url: str | None = Field(default=None, max_length=2048)
    cleanup_vector_ids: str | None = Field(
        default=None, sa_column=sa.Column(sa.Text, nullable=True)
    )
    cleanup_vdb_endpoint_id: str | None = Field(default=None, max_length=32)
    cleanup_vdb_endpoint_url: str | None = Field(default=None, max_length=255)
