from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from app.models.ai_model import AIModel, AIModelEndpointType
from app.models.assistant import Assistant, AssistantEndpoint, AssistantType
from app.models.tenant_endpoint import EndpointType, TenantEndpoint
from app.schemas.message import MessageContentCreateRequest
from typing import Any
from collections.abc import AsyncIterator
from collections.abc import Iterator


_BEDROCK_MODEL = "anthropic.claude-sonnet-5"


def _ai_model(name: str = "gpt-4o", token_weight: str = "1.0") -> AIModel:
    """テスト用のAIモデルを作る。"""
    return AIModel(
        id=1,
        endpoint_type=AIModelEndpointType.AZURE_OPENAI_CHAT,
        name=name,
        max_tokens=4096,
        token_weight=Decimal(token_weight),
    )


def _tenant_endpoint(endpoint_id: str = "endpoint-1") -> TenantEndpoint:
    """テスト用のテナントエンドポイントを作る。"""
    return TenantEndpoint(
        id=endpoint_id,
        tenant_id="tenant-1",
        type=EndpointType.AZURE_OPENAI_CHAT,
        endpoint_name="azure",
        endpoint="https://example.openai.azure.com",
        api_key="api-key",
    )


def _assistant_endpoint(model: str = "gpt-4o") -> AssistantEndpoint:
    """テスト用のアシスタントエンドポイントを作る。"""
    return AssistantEndpoint(
        assistant_id="assistant-1",
        endpoint_id="endpoint-1",
        tenant_id="tenant-1",
        model=model,
    )


def _assistant(assistant_type: AssistantType = AssistantType.SAAS_CHAT) -> Assistant:
    """テスト用のアシスタントを作る。"""
    return Assistant(
        id="assistant-1",
        tenant_id="tenant-1",
        type=assistant_type,
        name="Assistant",
        include_history=False,
    )


def _message(assistant_id: str | None = "assistant-1") -> MagicMock:
    """テスト用のメッセージを模したモックを作る。"""
    return MagicMock(id="msg-1", room_id="room-1", assistant_id=assistant_id)


def _request(**overrides: Any) -> MessageContentCreateRequest:
    """テスト用のリクエストを作る（`overrides` で既定値を上書きする）。"""
    defaults = {
        "messageId": "msg-1",
        "userInput": "こんにちは",
        "historyMessages": [],
    }
    defaults.update(overrides)
    return MessageContentCreateRequest(**defaults)


class _AsyncChunkIterator:
    """チャンク列を非同期イテレータとして返すテスト用のスタブ。"""

    def __init__(self, chunks: list) -> None:
        """返すチャンク列を受け取る。"""
        self._chunks = chunks

    def __aiter__(self) -> AsyncIterator[Any]:
        """非同期イテレータを返す。"""
        return self._gen()

    async def _gen(self) -> AsyncIterator[Any]:
        """チャンクを順に返す。"""
        for chunk in self._chunks:
            yield chunk


async def _consume(streaming_response: Any) -> list[bytes]:
    """ストリーミングレスポンスの本文チャンクをすべて読む。"""
    return [chunk async for chunk in streaming_response.body_iterator]


def _mock_new_session() -> MagicMock:
    """新規セッションを模した非同期モックを作る。"""
    mock_new_session = AsyncMock()
    mock_new_session.__aenter__.return_value = mock_new_session
    mock_new_session.add = MagicMock()
    return mock_new_session


@pytest.fixture(autouse=True)
def _assistant_available() -> Iterator[AsyncMock]:
    """アシスタントは所属チームで使える前提にする（利用可否の判定は別のテストで確かめる）"""
    with patch(
        "app.services.message_service.GroupAssistantRepository.exists_available_to_user",
        new_callable=AsyncMock,
        return_value=True,
    ) as mock_is_available:
        yield mock_is_available


def _bedrock_tenant_endpoint() -> TenantEndpoint:
    """テスト用のBedrockエンドポイントを作る。"""
    return TenantEndpoint(
        id="endpoint-1",
        tenant_id="tenant-1",
        type=EndpointType.BEDROCK_CHAT,
        endpoint_name="bedrock",
        endpoint="https://bedrock-mantle.ap-northeast-1.api.aws/anthropic",
        api_key="api-key",
    )


def _bedrock_ai_model() -> AIModel:
    """テスト用のBedrockのAIモデルを作る。"""
    return AIModel(
        id=2,
        endpoint_type=AIModelEndpointType.BEDROCK_CHAT,
        name=_BEDROCK_MODEL,
        max_tokens=4096,
        token_weight=Decimal("1.0"),
    )
