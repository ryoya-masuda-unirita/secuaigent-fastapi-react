from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi import HTTPException
from app.models.ai_model import AIModelEndpointType
from app.models.token_usage import TokenUsage
from app.services.message_service import (
    MessageService,
)
from typing import Any
from app.models.user import User
from tests.unit.asgi_disconnect import FakeSession, run_until_client_disconnects
from collections.abc import AsyncIterator
from collections.abc import Iterator
from tests.helpers import sse_events

from tests.unit.message_service_helpers import (
    _BEDROCK_MODEL,
    _ai_model,
    _tenant_endpoint,
    _assistant_endpoint,
    _assistant,
    _message,
    _request,
    _AsyncChunkIterator,
    _consume,
    _mock_new_session,
    _bedrock_tenant_endpoint,
    _bedrock_ai_model,
)

from tests.unit import message_service_helpers as _helpers

_assistant_available = _helpers._assistant_available


class TestStreamMessageContentPersistFailure:
    """MessageService.stream_message_content の保存処理が失敗した場合のテスト（Issue #254）"""

    # 内部の例外文字列。errorイベントにそのまま含まれないことを確かめるために使う。
    _INTERNAL_ERROR = "db connection lost"

    @pytest.fixture
    def stream_mocks(self) -> Iterator[dict[str, MagicMock]]:
        """ストリーミング開始前のDB検証・LLM呼び出し・保存処理をモックする。"""
        from app.core.llm_client import ChatStreamChunk

        prefix = "app.services.message_stream"
        with (
            patch(
                f"{prefix}.MessageRepository.find_by_tenant_id_and_id",
                new_callable=AsyncMock,
                return_value=_message(),
            ),
            patch(f"{prefix}.require_owned_room", new_callable=AsyncMock),
            patch(
                f"{prefix}.AssistantRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
                return_value=_assistant(),
            ),
            patch(f"{prefix}.enforce_within_quota", new_callable=AsyncMock),
            patch(
                f"{prefix}.AssistantEndpointRepository.find_chat_endpoint",
                new_callable=AsyncMock,
                return_value=(_assistant_endpoint(), _tenant_endpoint()),
            ),
            patch(
                f"{prefix}.AIModelRepository.find_by_endpoint_type_and_name",
                new_callable=AsyncMock,
                return_value=_ai_model(),
            ),
            patch(
                f"{prefix}.SystemPromptTemplateRepository.find_by_type",
                new_callable=AsyncMock,
                return_value=MagicMock(content="ライブラリ生成用システムプロンプト"),
            ),
            patch(f"{prefix}.AzureLlmChatClient.stream_chat") as mock_stream_chat,
            patch.object(
                MessageService, "_persist_message_content", new_callable=AsyncMock
            ) as mock_persist_content,
            patch.object(
                MessageService, "_persist_library", new_callable=AsyncMock
            ) as mock_persist_library,
            patch.object(
                MessageService, "_persist_token_usage", new_callable=AsyncMock
            ) as mock_persist_usage,
        ):
            mock_stream_chat.return_value = _AsyncChunkIterator(
                [
                    ChatStreamChunk(text_delta="回答"),
                    ChatStreamChunk(input_tokens=10, output_tokens=5),
                ]
            )
            mock_persist_content.return_value = MagicMock(
                model_dump=MagicMock(return_value={"id": "content-1"})
            )
            yield {
                "stream_chat": mock_stream_chat,
                "persist_content": mock_persist_content,
                "persist_library": mock_persist_library,
                "persist_usage": mock_persist_usage,
            }

    async def test_emits_error_event_when_persist_message_content_fails(
        self, stream_mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """メッセージ内容の保存でDB障害等の例外が起きた場合、errorイベントを送ってから終えること"""
        stream_mocks["persist_content"].side_effect = RuntimeError(self._INTERNAL_ERROR)

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        events = sse_events(
            b"".join(await _consume(response)).decode(), typed_only=True
        )

        assert [event["type"] for event in events] == [
            "text_delta",
            "message_stop",
            "error",
        ]
        assert events[-1]["message"] == "エラーが発生しました。"
        # 保存に失敗しても、消費済みのトークン使用量は記録すること
        stream_mocks["persist_usage"].assert_awaited_once()

    async def test_emits_error_event_without_message_content_when_persist_token_usage_fails(
        self, stream_mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """トークン使用量の保存で例外が起きた場合、message_contentを送らずerrorイベントを送ること"""
        stream_mocks["persist_usage"].side_effect = RuntimeError(self._INTERNAL_ERROR)

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        events = sse_events(
            b"".join(await _consume(response)).decode(), typed_only=True
        )

        assert [event["type"] for event in events] == [
            "text_delta",
            "message_stop",
            "error",
        ]
        assert events[-1]["message"] == "エラーが発生しました。"

    async def test_emits_error_event_without_message_content_when_persist_library_fails(
        self, stream_mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """ライブラリの保存で例外が起きた場合、message_contentを送らずerrorイベントを送ること"""
        from app.core.llm_client import ChatStreamChunk

        stream_mocks["stream_chat"].return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="<<<TITLE>>>\nタイトルA\n"),
                ChatStreamChunk(text_delta="<<<CONTENT>>>\n本文B\n"),
                ChatStreamChunk(input_tokens=10, output_tokens=5),
            ]
        )
        stream_mocks["persist_library"].side_effect = RuntimeError(self._INTERNAL_ERROR)

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(isCreateLibrary=True),
            session=None,  # type: ignore[arg-type]
        )
        events = sse_events(
            b"".join(await _consume(response)).decode(), typed_only=True
        )

        stream_mocks["persist_library"].assert_awaited_once()
        assert "message_content" not in [event["type"] for event in events]
        assert events[-1] == {"type": "error", "message": "エラーが発生しました。"}
        stream_mocks["persist_usage"].assert_awaited_once()

    async def test_does_not_expose_internal_exception_message_in_error_event(
        self, stream_mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """保存処理の例外文字列をerrorイベントにそのまま含めないこと"""
        stream_mocks["persist_content"].side_effect = RuntimeError(self._INTERNAL_ERROR)

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        body = b"".join(await _consume(response)).decode()

        assert self._INTERNAL_ERROR not in body

    async def test_emits_error_events_when_llm_and_persist_both_fail(
        self, stream_mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """LLM呼び出しと保存の両方が失敗した場合も、例外を伝播せずerrorイベントを送ること"""

        async def _raise(*args: Any, **kwargs: Any) -> AsyncIterator[Any]:
            """最初に例外を送出する非同期ジェネレータ。"""
            raise RuntimeError("azure error")
            yield  # pragma: no cover - ジェネレータにするためのダミー

        stream_mocks["stream_chat"].return_value = _raise()
        stream_mocks["persist_content"].side_effect = RuntimeError(self._INTERNAL_ERROR)

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        events = sse_events(
            b"".join(await _consume(response)).decode(), typed_only=True
        )

        assert [event["type"] for event in events] == ["error", "error"]
        assert events[-1]["message"] == "エラーが発生しました。"

    async def test_does_not_raise_when_persist_fails_after_client_disconnects(
        self, stream_mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """クライアント切断後の保存で例外が起きても、ジェネレータの終了処理で例外を送出しないこと"""
        stream_mocks["persist_content"].side_effect = RuntimeError(self._INTERNAL_ERROR)

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        body_iterator = response.body_iterator
        await body_iterator.__anext__()  # type: ignore[attr-defined]
        await body_iterator.aclose()  # type: ignore[attr-defined]

        stream_mocks["persist_content"].assert_awaited_once()
        stream_mocks["persist_usage"].assert_awaited_once()


class TestStreamMessageContentClientDisconnect:
    """MessageService.stream_message_content でクライアントが切断した場合のテスト（Issue #402）"""

    @pytest.fixture
    def stream_mocks(self) -> Iterator[dict[str, Any]]:
        """検証・LLM呼び出しをモックし、保存先を`FakeSession`・待機点つきの保存処理に差し替える。"""
        from app.core.llm_client import ChatStreamChunk

        prefix = "app.services.message_stream"
        committed: list[Any] = []
        persisted_contents: list[str] = []

        async def _persist_content(**kwargs: Any) -> MagicMock:
            """イベントループへ制御を渡してから、回答の保存を記録する。"""
            import asyncio

            await asyncio.sleep(0)
            persisted_contents.append(kwargs["answer"])
            return MagicMock(model_dump=MagicMock(return_value={"id": "content-1"}))

        with (
            patch(
                f"{prefix}.MessageRepository.find_by_tenant_id_and_id",
                new_callable=AsyncMock,
                return_value=_message(),
            ),
            patch(f"{prefix}.require_owned_room", new_callable=AsyncMock),
            patch(
                f"{prefix}.AssistantRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
                return_value=_assistant(),
            ),
            patch(f"{prefix}.enforce_within_quota", new_callable=AsyncMock),
            patch(
                f"{prefix}.AssistantEndpointRepository.find_chat_endpoint",
                new_callable=AsyncMock,
                return_value=(_assistant_endpoint(), _tenant_endpoint()),
            ),
            patch(
                f"{prefix}.AIModelRepository.find_by_endpoint_type_and_name",
                new_callable=AsyncMock,
                return_value=_ai_model(),
            ),
            patch(f"{prefix}.AzureLlmChatClient.stream_chat") as mock_stream_chat,
            patch.object(
                MessageService, "_persist_message_content", side_effect=_persist_content
            ),
            patch(
                "app.services.message_persistence.get_session_maker",
                return_value=lambda: FakeSession(committed),
            ),
        ):
            mock_stream_chat.return_value = _AsyncChunkIterator(
                [
                    ChatStreamChunk(text_delta="回答"),
                    ChatStreamChunk(input_tokens=10, output_tokens=5),
                ]
            )
            yield {"committed": committed, "persisted_contents": persisted_contents}

    async def test_persists_content_and_usage_when_client_disconnects_after_message_stop(
        self, stream_mocks: dict[str, Any], test_user: User
    ) -> None:
        """message_stopの直後にクライアントが切断しても、回答とトークン使用量が記録されること"""
        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        await run_until_client_disconnects(response, b"message_stop")

        assert stream_mocks["persisted_contents"] == ["回答"]
        committed = stream_mocks["committed"]
        assert len(committed) == 1
        assert committed[0].input_tokens == 10
        assert committed[0].output_tokens == 5


class TestStreamMessageContentProviderDispatch:
    """MessageService.stream_message_content のプロバイダ（Azure OpenAI/Bedrock）分岐のテスト"""

    @pytest.fixture
    def mocks(self) -> Iterator[dict[str, MagicMock]]:
        """送信に必要なリポジトリ・LLMクライアント・永続化先をまとめてモックする。"""
        from app.models.message import MessageContent, MessageContentStatus

        async_targets = {
            "find_message": "MessageRepository.find_by_tenant_id_and_id",
            "require_owned_room": "require_owned_room",
            "find_assistant": "AssistantRepository.find_by_id_and_tenant_id",
            "enforce": "enforce_within_quota",
            "find_endpoint": "AssistantEndpointRepository.find_chat_endpoint",
            "find_model": "AIModelRepository.find_by_endpoint_type_and_name",
            "find_room": "RoomRepository.find_by_id_and_tenant_id",
        }
        sync_targets = {
            "azure_stream": "AzureLlmChatClient.stream_chat",
            "bedrock_stream": "BedrockLlmChatClient.stream_chat",
            "save_content": "MessageContentRepository.save",
            "get_session_maker": "get_session_maker",
        }
        patchers = {
            name: patch(
                f"app.services.{'message_service' if name == 'find_room' else 'message_stream'}.{target}",
                new_callable=AsyncMock,
            )
            for name, target in async_targets.items()
        }
        patchers.update(
            {
                name: patch(
                    f"app.services.message_persistence.{target}"
                    if name == "get_session_maker"
                    else f"app.services.message_stream.{target}"
                )
                for name, target in sync_targets.items()
            }
        )
        result = {name: patcher.start() for name, patcher in patchers.items()}

        result["find_message"].return_value = _message()
        result["find_assistant"].return_value = _assistant()
        result["find_room"].return_value = MagicMock(updated_at=None)
        result["save_content"].return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="こんにちは",
        )
        result["new_session"] = _mock_new_session()
        result["get_session_maker"].return_value = MagicMock(
            return_value=result["new_session"]
        )
        yield result
        for patcher in patchers.values():
            patcher.stop()

    @staticmethod
    def _added_token_usages(new_session: MagicMock) -> list[TokenUsage]:
        """新規セッションに追加されたトークン使用量を取り出す。"""
        return [
            call.args[0]
            for call in new_session.add.call_args_list
            if isinstance(call.args[0], TokenUsage)
        ]

    async def test_streams_with_bedrock_client_for_bedrock_endpoint(
        self, mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """Bedrockのエンドポイントでは、Bedrockの種別でAIモデルを検索し、Bedrockクライアントで応答して使用量にBEDROCK_CHATを記録すること"""
        from app.core.llm_client import ChatStreamChunk

        mocks["find_endpoint"].return_value = (
            _assistant_endpoint(model=_BEDROCK_MODEL),
            _bedrock_tenant_endpoint(),
        )
        mocks["find_model"].return_value = _bedrock_ai_model()
        mocks["bedrock_stream"].return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(input_tokens=10),
                ChatStreamChunk(text_delta="こんにちは"),
                ChatStreamChunk(output_tokens=5),
            ]
        )

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        body = b"".join(await _consume(response)).decode()

        assert [event["type"] for event in sse_events(body, typed_only=True)] == [
            "text_delta",
            "message_stop",
            "message_content",
        ]
        mocks["find_model"].assert_awaited_once_with(
            AIModelEndpointType.BEDROCK_CHAT, _BEDROCK_MODEL, None
        )
        mocks["azure_stream"].assert_not_called()
        args = mocks["bedrock_stream"].call_args.args
        assert args[2] == _BEDROCK_MODEL
        # Bedrockは上限が必須のため、AIモデルの上限が渡されること
        assert args[5] == 4096
        token_usages = self._added_token_usages(mocks["new_session"])
        assert len(token_usages) == 1
        assert token_usages[0].endpoint_type == "BEDROCK_CHAT"
        assert token_usages[0].input_tokens == 10
        assert token_usages[0].output_tokens == 5

    async def test_raises_400_when_tools_specified_for_bedrock(
        self, mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """Bedrockのエンドポイントでtoolsを指定すると、ストリーミング開始前に400になりLLM呼び出し・応答保存をしないこと"""
        from app.schemas.message import ToolConfig

        mocks["find_endpoint"].return_value = (
            _assistant_endpoint(model=_BEDROCK_MODEL),
            _bedrock_tenant_endpoint(),
        )
        mocks["find_model"].return_value = _bedrock_ai_model()

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(tools=[ToolConfig(name="web_search")]),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 400
        assert "web_search/mcp" in exc_info.value.detail
        mocks["bedrock_stream"].assert_not_called()
        mocks["azure_stream"].assert_not_called()
        mocks["save_content"].assert_not_called()
        mocks["new_session"].add.assert_not_called()

    async def test_records_azure_endpoint_type_for_azure_endpoint(
        self, mocks: dict[str, MagicMock], test_user: User
    ) -> None:
        """Azure OpenAIのエンドポイントでは、Azureの種別でAIモデルを検索し、使用量にAZURE_OPENAI_CHATを記録すること"""
        from app.core.llm_client import ChatStreamChunk

        mocks["find_endpoint"].return_value = (
            _assistant_endpoint(),
            _tenant_endpoint(),
        )
        mocks["find_model"].return_value = _ai_model()
        mocks["azure_stream"].return_value = _AsyncChunkIterator(
            [ChatStreamChunk(input_tokens=10, output_tokens=5)]
        )

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        await _consume(response)

        mocks["find_model"].assert_awaited_once_with(
            AIModelEndpointType.AZURE_OPENAI_CHAT, "gpt-4o", None
        )
        mocks["bedrock_stream"].assert_not_called()
        # Azureは従来どおり、メッセージ送信では上限を指定しない（モデルの既定値に従う）
        assert mocks["azure_stream"].call_args.args[5] is None
        token_usages = self._added_token_usages(mocks["new_session"])
        assert len(token_usages) == 1
        assert token_usages[0].endpoint_type == "AZURE_OPENAI_CHAT"
