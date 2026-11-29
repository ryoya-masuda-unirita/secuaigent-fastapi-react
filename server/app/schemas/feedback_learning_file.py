from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, PlainSerializer

from app.core.validation_messages import (
    NOT_NULL_DEFAULT_MESSAGE,
    RequestModel,
    ValidationMessages,
)
from app.models.file import File, FileStatus


class FeedbackLearningFileResponse(BaseModel):
    """フィードバック学習ファイル（移植元 `FeedbackLearningFileResponse` 相当）。"""

    id: str
    indexId: str
    createdAt: datetime
    # 移植元は enum の名前（ENABLE・DISABLE・DELETED）で返す。DB は序数で保存する。
    status: Annotated[
        FileStatus, PlainSerializer(lambda s: s.name, return_type=str, when_used="json")
    ]

    @classmethod
    def from_file(cls, file: File) -> "FeedbackLearningFileResponse":
        """ファイルから応答を作る。

        Parameters
        ----------
        file : File
            学習ファイル。

        Returns
        -------
        FeedbackLearningFileResponse
            応答。
        """
        return cls(
            id=file.id,
            indexId=file.index_id,
            createdAt=file.created_at,
            status=file.status,
        )


class LocalFeedbackLearningFileRequest(RequestModel):
    """ローカル学習ファイルの記録（移植元 `LocalFeedbackLearningFileRequest` 相当）。

    `feedbackId` と `roomId` のどちらか一方の指定は、対象の存在確認と合わせてサービスで検証する
    （移植元と同じく、どちらも無い・両方ある場合は 400）。
    """

    feedback_id: str | None = Field(default=None, alias="feedbackId")
    room_id: str | None = Field(default=None, alias="roomId")
    created_at: Annotated[
        datetime,
        Field(alias="createdAt"),
        ValidationMessages(not_null=NOT_NULL_DEFAULT_MESSAGE),
    ]
