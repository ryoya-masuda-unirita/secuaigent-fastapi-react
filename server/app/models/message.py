import uuid
from datetime import datetime
from enum import Enum

import sqlalchemy as sa
from sqlmodel import Field, SQLModel


class MessageContentStatus(str, Enum):
    """メッセージ内容の状態の取りうる値。"""

    OK = "OK"
    ERROR = "ERROR"


class MessageRating(str, Enum):
    """メッセージへの評価の取りうる値。"""

    GOOD = "GOOD"
    BAD = "BAD"


class Message(SQLModel, table=True):
    """チャットの質問スレッド本体。回答本文は`MessageContent`に持つ。"""

    __tablename__ = "messages"
    __table_args__ = (
        sa.UniqueConstraint("id", "tenant_id", name="uq_messages_id_tenant_id"),
        sa.ForeignKeyConstraint(
            ["room_id", "tenant_id"],
            ["rooms.id", "rooms.tenant_id"],
            ondelete="CASCADE",
            name="fk_messages_room_id",
        ),
        # 一覧の絞り込みと、rooms からの CASCADE の探索。マイグレーション issue442 と同じ名前・列
        sa.Index("messages_tenant_id_room_id_idx", "tenant_id", "room_id"),
        # 自己参照の外部キー（CASCADE）の探索。マイグレーション issue442 と同じ名前・列
        sa.Index("messages_parent_id_idx", "parent_id"),
    )

    id: str = Field(
        max_length=32, primary_key=True, default_factory=lambda: uuid.uuid4().hex
    )
    tenant_id: str = Field(
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    room_id: str = Field(max_length=32)
    # アシスタント削除時に SET NULL されるため nullable。
    assistant_id: str | None = Field(
        default=None,
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("assistants.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    parent_id: str | None = Field(
        default=None,
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    # チャット送信時に指定された tools（web_search / mcp 等）。ToolConfig のリストを JSON 文字列で保持する。
    tools: str | None = Field(default=None, sa_column=sa.Column(sa.Text, nullable=True))
    # チャット編集・再生成で再利用するため、送信時に適用したプロンプトテンプレート本文を保持する。
    prompt_template_content: str | None = Field(
        default=None, sa_column=sa.Column(sa.Text, nullable=True)
    )
    is_create_library: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, default=False)
    )


class MessageContent(SQLModel, table=True):
    """メッセージの回答本文（質問再生成・回答再生成のたびに更新される）。"""

    __tablename__ = "message_contents"
    # message_id の索引は、外部キー（CASCADE）・結合・IN の絞り込みで使う。マイグレーション
    # issue433・012 と同じ名前・列（autogenerate が削除の差分を出さないように揃える）
    __table_args__ = (
        sa.Index("message_contents_message_id_idx", "message_id"),
        sa.Index("message_contents_created_at_idx", "id", "created_at"),
    )

    id: str = Field(
        max_length=32, primary_key=True, default_factory=lambda: uuid.uuid4().hex
    )
    tenant_id: str = Field(
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    message_id: str = Field(
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    status: MessageContentStatus = Field(
        sa_column=sa.Column(
            sa.Enum(
                MessageContentStatus, name="messagecontentstatus", create_type=True
            ),
            nullable=False,
        ),
    )
    question: str = Field(sa_column=sa.Column(sa.Text, nullable=False))
    answer: str = Field(sa_column=sa.Column(sa.Text, nullable=False))
    context: str | None = Field(
        default=None, sa_column=sa.Column(sa.Text, nullable=True)
    )
    # 参照ファイルパスのリストをカンマ区切り文字列で保持する。
    file_paths: str | None = Field(
        default=None, sa_column=sa.Column(sa.Text, nullable=True)
    )
    created_at: datetime = Field(
        sa_column=sa.Column(
            sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    updated_at: datetime = Field(
        sa_column=sa.Column(
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )


class MessageFile(SQLModel, table=True):
    """メッセージ内容に紐づく添付ファイルの実体。

    カラム名は移植元に合わせ`message_id`だが、実際には`message_contents.id`を参照する。
    """

    __tablename__ = "message_files"

    id: str = Field(
        max_length=32, primary_key=True, default_factory=lambda: uuid.uuid4().hex
    )
    tenant_id: str = Field(
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    name: str = Field(max_length=255, nullable=False)
    type: str = Field(max_length=128, nullable=False)
    data: bytes = Field(sa_column=sa.Column(sa.LargeBinary, nullable=False))
    message_id: str = Field(
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("message_contents.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    created_at: datetime = Field(
        sa_column=sa.Column(
            sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    updated_at: datetime = Field(
        sa_column=sa.Column(
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )


class MessageFeedback(SQLModel, table=True):
    """メッセージへの評価。1メッセージにつき1件（`message_id`に一意制約）。"""

    __tablename__ = "message_feedbacks"
    __table_args__ = (
        sa.UniqueConstraint("message_id", name="uq_message_feedbacks_message_id"),
    )

    id: str = Field(
        max_length=32, primary_key=True, default_factory=lambda: uuid.uuid4().hex
    )
    tenant_id: str = Field(
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    user_id: uuid.UUID = Field(
        sa_column=sa.Column(
            sa.UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    message_id: str = Field(
        sa_column=sa.Column(
            sa.String(32),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    rating: MessageRating = Field(
        sa_column=sa.Column(
            sa.Enum(MessageRating, name="messagerating", create_type=True),
            nullable=False,
        ),
    )
    # RAGインデックスへの参照。移植元は indexes.id への外部キー（ON DELETE SET NULL）を
    # 持つが、こちらはインデックス機能の移植前にこの列を足したため、外部キーを付けていない。
    index_id: str | None = Field(default=None, max_length=64)
    created_at: datetime = Field(
        sa_column=sa.Column(
            sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    updated_at: datetime = Field(
        sa_column=sa.Column(
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )
