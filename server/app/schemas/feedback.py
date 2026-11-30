from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.message import MessageRating
from app.models.room import RoomRating
from app.schemas.pagination import PagedResponseWithPageCount

_RESPONSE_STATUS_VALUES = {"has_response", "no_response"}
_SATISFACTION_VALUES = {"star1", "star2", "star3", "star4", "star5"}
_SORT_FIELD_VALUES = {
    "updatedAt",
    "name",
    "count",
    "review1",
    "review2",
    "review3",
    "review4",
    "review5",
}
_SORT_ORDER_VALUES = {"asc", "desc"}
# 移植元の3つのフィードバック一覧のRequestで共通の`@Pattern`の文言。
_SORT_ORDER_MESSAGE = "ソート順は asc または desc を指定してください"
_FEEDBACK_MESSAGE_SORT_FIELD_VALUES = {"updatedAt", "name", "accuracy", "add", "folder"}
_FEEDBACK_ROOM_SORT_FIELD_VALUES = {"updatedAt", "chat", "name", "level"}


class FeedbackUserListRequest(BaseModel):
    """ユーザー別フィードバック集計の検索条件。"""

    page: int = Field(default=0, ge=0)
    size: int = Field(default=20, ge=1, le=100)
    responseStatus: str | None = None
    satisfaction: str | None = None
    sortField: str = "updatedAt"
    sortOrder: str = "desc"

    @field_validator("responseStatus")
    @classmethod
    def _validate_response_status(cls, value: str | None) -> str | None:
        """responseStatusがhas_response/no_responseのいずれかであることを検証する。"""
        if value is not None and value not in _RESPONSE_STATUS_VALUES:
            raise ValueError("responseStatus は has_response または no_response です")
        return value

    @field_validator("satisfaction")
    @classmethod
    def _validate_satisfaction(cls, value: str | None) -> str | None:
        """satisfactionがstar1〜star5のいずれかであることを検証する。"""
        if value is not None and value not in _SATISFACTION_VALUES:
            raise ValueError("satisfaction は star1〜star5 のいずれかです")
        return value

    @field_validator("sortField")
    @classmethod
    def _validate_sort_field(cls, value: str) -> str:
        """sortFieldが許容値のいずれかであることを検証する。"""
        if value not in _SORT_FIELD_VALUES:
            raise ValueError(
                "ソート項目は updatedAt, name, count, review1, review2, review3,"
                " review4, review5 のいずれかを指定してください"
            )
        return value

    @field_validator("sortOrder")
    @classmethod
    def _validate_sort_order(cls, value: str) -> str:
        """sortOrderがasc/descのいずれかであることを検証する。"""
        if value not in _SORT_ORDER_VALUES:
            raise ValueError(_SORT_ORDER_MESSAGE)
        return value


class FeedbackUserInfo(BaseModel):
    """フィードバック集計の対象ユーザー。"""

    id: str
    userId: str
    displayName: str


class FeedbackRoomCount(BaseModel):
    """ルーム評価の段階ごとの件数。"""

    excellent: int = 0
    veryGood: int = 0
    good: int = 0
    average: int = 0
    poor: int = 0


class FeedbackUserItemResponse(BaseModel):
    """ユーザー別フィードバック集計の1件分。

    移植元 `FeedbackUserResponse` は Lombok の `isResponded` から `responded` として
    出力する。React の型（移植元 client の複製）は `isResponded` を読むため、
    互換のため両方を同じ値で返す。
    """

    user: FeedbackUserInfo
    responded: bool
    isResponded: bool
    feedbackMessageCount: int
    feedbackRoomCount: FeedbackRoomCount
    updatedAt: datetime


class PagedFeedbackUserResponse(PagedResponseWithPageCount[FeedbackUserItemResponse]):
    """ユーザー別フィードバック集計のページ応答。"""


class FeedbackUserListResponse(BaseModel):
    """ユーザー別フィードバック集計の応答（`feedbacks` で包む）。"""

    feedbacks: PagedFeedbackUserResponse


class FeedbackMessageListRequest(BaseModel):
    """メッセージ評価一覧の検索条件。"""

    page: int = Field(default=0, ge=0)
    size: int = Field(default=20, ge=1, le=100)
    assistantId: str | None = None
    rating: MessageRating | None = None
    folderId: str | None = None
    sortField: str = "updatedAt"
    sortOrder: str = "desc"

    @field_validator("sortField")
    @classmethod
    def _validate_feedback_message_sort_field(cls, value: str) -> str:
        """feedbackMessage用のsortFieldが許容値のいずれかであることを検証する。"""
        if value not in _FEEDBACK_MESSAGE_SORT_FIELD_VALUES:
            raise ValueError(
                "ソート項目は updatedAt, name, accuracy, add, folder"
                " のいずれかを指定してください"
            )
        return value

    @field_validator("sortOrder")
    @classmethod
    def _validate_feedback_message_sort_order(cls, value: str) -> str:
        """feedbackMessage用のsortOrderがasc/descのいずれかであることを検証する。"""
        if value not in _SORT_ORDER_VALUES:
            raise ValueError(_SORT_ORDER_MESSAGE)
        return value


class FeedbackMessageContentResponse(BaseModel):
    """評価されたメッセージの質問と回答。"""

    question: str | None
    answer: str | None


class FeedbackMessageInfoResponse(BaseModel):
    """評価されたメッセージの情報。"""

    assistantId: str | None
    assistantName: str | None
    content: FeedbackMessageContentResponse


class FeedbackMessageItemResponse(BaseModel):
    """メッセージ評価1件分の応答。"""

    id: str
    tenantId: str
    userId: str
    messageId: str
    message: FeedbackMessageInfoResponse
    rating: MessageRating
    indexId: str | None
    createdAt: datetime
    updatedAt: datetime


class PagedFeedbackMessageResponse(
    PagedResponseWithPageCount[FeedbackMessageItemResponse]
):
    """メッセージ評価一覧のページ応答。"""


class ExternalServerInfoResponse(BaseModel):
    """アシスタントが使う外部サーバー（ローカルサーバー）の情報。"""

    url: str
    authKey: str


class FeedbackMessageListResponse(BaseModel):
    """メッセージ評価一覧の応答（`feedbacks` で包む）。"""

    feedbacks: PagedFeedbackMessageResponse
    assistantIdToServerMap: dict[str, ExternalServerInfoResponse]


class FeedbackRoomListRequest(BaseModel):
    """ルーム評価一覧の検索条件。"""

    page: int = Field(default=0, ge=0)
    size: int = Field(default=20, ge=1, le=100)
    assistantId: str | None = None
    rating: RoomRating | None = None
    folderId: str | None = None
    sortField: str = "updatedAt"
    sortOrder: str = "desc"

    @field_validator("sortField")
    @classmethod
    def _validate_feedback_room_sort_field(cls, value: str) -> str:
        """feedbackRoom用のsortFieldが許容値のいずれかであることを検証する。"""
        if value not in _FEEDBACK_ROOM_SORT_FIELD_VALUES:
            raise ValueError(
                "ソート項目は updatedAt, chat, name, level のいずれかを指定してください"
            )
        return value

    @field_validator("sortOrder")
    @classmethod
    def _validate_feedback_room_sort_order(cls, value: str) -> str:
        """feedbackRoom用のsortOrderがasc/descのいずれかであることを検証する。"""
        if value not in _SORT_ORDER_VALUES:
            raise ValueError(_SORT_ORDER_MESSAGE)
        return value


class RoomInfoResponse(BaseModel):
    """評価されたルームの情報（移植元 `FeedbackRoomResponse.RoomInfo`）。"""

    id: str
    name: str | None
    defaultAssistantId: str | None
    defaultAssistantName: str | None
    rating: RoomRating


class FeedbackRoomItemResponse(BaseModel):
    """ルーム評価1件分（移植元 `FeedbackRoomResponse`）。"""

    id: str
    tenantId: str
    userId: str
    userName: str | None
    roomId: str
    room: RoomInfoResponse
    rating: RoomRating
    # ルームに紐づくファイルのうち最新のもののインデックスID。無ければ null。
    indexId: str | None
    createdAt: datetime
    updatedAt: datetime


class PagedFeedbackRoomResponse(PagedResponseWithPageCount[FeedbackRoomItemResponse]):
    """ルーム評価一覧のページ応答。"""


class FeedbackRoomListResponse(BaseModel):
    """ルーム評価一覧の応答（`feedbacks` で包む）。"""

    feedbacks: PagedFeedbackRoomResponse
