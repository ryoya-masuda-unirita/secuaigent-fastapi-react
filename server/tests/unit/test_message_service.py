from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi import HTTPException
from app.core.llm_client import ChatMessage
from app.models.assistant import AssistantType
from app.services.message_service import (
    MessageService,
)
from typing import Any
from app.models.user import User
from collections.abc import AsyncIterator
from tests.helpers import sse_events

from tests.unit.message_service_helpers import (
    _ai_model,
    _tenant_endpoint,
    _assistant_endpoint,
    _assistant,
    _message,
    _request,
    _AsyncChunkIterator,
    _consume,
    _mock_new_session,
)

from tests.unit import message_service_helpers as _helpers

_assistant_available = _helpers._assistant_available


class TestStreamMessageContent:
    """MessageService.stream_message_content のテスト"""

    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_403_when_assistant_not_available(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        _assistant_available: AsyncMock,
        test_user: User,
    ) -> None:
        """所属チームで使えないアシスタントの場合403になり、種類の確認以降に進まないこと"""
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant(AssistantType.SECURE)
        _assistant_available.return_value = False

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Access Denied"
        _assistant_available.assert_awaited_once()

    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_404_when_message_not_found(
        self, mock_find_message: MagicMock, test_user: User
    ) -> None:
        """指定messageIdのメッセージが存在しない場合404になること"""
        mock_find_message.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 404

    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_403_when_room_not_owned(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        test_user: User,
    ) -> None:
        """対象メッセージが所属するルームの所有者でない場合403になること"""
        mock_find_message.return_value = _message()
        mock_require_owned_room.side_effect = HTTPException(
            status_code=403, detail="Access Denied"
        )

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 403

    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_message_has_no_assistant_id(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        test_user: User,
    ) -> None:
        """対象メッセージにassistant_idが紐づいていない場合400になること"""
        mock_find_message.return_value = _message(assistant_id=None)

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 400

    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_assistant_not_found(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        test_user: User,
    ) -> None:
        """メッセージのassistant_idに対応するアシスタントが存在しない場合400になること"""
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 400

    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_secure_assistant_type(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        test_user: User,
    ) -> None:
        """アシスタント種別がSECUREの場合400になること"""
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant(AssistantType.SECURE)

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 400

    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_429_when_quota_exceeded(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        test_user: User,
    ) -> None:
        """テナントのクレジット上限を超過している場合429になること"""
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_enforce.side_effect = HTTPException(status_code=429, detail="quota")

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 429

    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_chat_endpoint_not_found(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        test_user: User,
    ) -> None:
        """アシスタントに紐づくチャットエンドポイントが存在しない場合400になること"""
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 400

    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_ai_model_not_found(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        test_user: User,
    ) -> None:
        """アシスタントのエンドポイントに対応するAIモデルが存在しない場合400になること"""
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 400

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_streams_text_delta_then_message_stop_and_persists_content(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """text_delta・message_stop・message_contentイベントを順に送出し、内容を永続化すること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="こんに"),
                ChatStreamChunk(text_delta="ちは"),
                ChatStreamChunk(input_tokens=10, output_tokens=5),
            ]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="こんにちは",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        chunks = await _consume(response)
        body = b"".join(chunks).decode()

        # 移植元と同じく、イベント名の行は付けずdata行のJSONのtypeで種別を表すこと
        assert "event:" not in body
        events = sse_events(body, typed_only=True)
        assert [event["type"] for event in events] == [
            "text_delta",
            "text_delta",
            "message_stop",
            "message_content",
        ]
        assert [event["text"] for event in events[:2]] == ["こんに", "ちは"]
        assert events[2]["inputTokens"] == 10
        assert events[2]["outputTokens"] == 5
        assert events[3]["data"]["id"] == "content-1"
        assert events[3]["data"]["status"] == "OK"
        mock_save_content.assert_awaited_once()
        # get_session_maker()は永続化(MessageContent保存後のRoom更新)とトークン使用量
        # 永続化の2箇所で呼ばれるため、addは2回(Room, TokenUsage)呼ばれる。
        assert mock_new_session.add.call_count == 2
        assert mock_new_session.commit.await_count == 2

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_passes_tools_to_llm_client_for_saas_chat(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """SAAS_CHATでtoolsを指定した場合、AzureLlmChatClient.stream_chatへ変換済みtoolsが渡ること"""
        from app.models.message import MessageContent, MessageContentStatus
        from app.schemas.message import ToolConfig

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator([])
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(tools=[ToolConfig(name="web_search")]),
            session=None,  # type: ignore[arg-type]
        )
        await _consume(response)

        args, _ = mock_stream_chat.call_args
        passed_tools = args[6]
        assert passed_tools is not None
        assert len(passed_tools) == 1
        assert passed_tools[0].name == "web_search"

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_tools_none_by_default(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """tools未指定時はAzureLlmChatClient.stream_chatへtools=Noneが渡ること（回帰確認）"""
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator([])
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        await _consume(response)

        args, _ = mock_stream_chat.call_args
        assert args[6] is None

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_passes_response_format_and_prepends_instruction_when_specified(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """responseFormat指定時、JSON指示のsystemメッセージを前置しresponse_formatを渡すこと"""
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator([])
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(responseFormat={"type": "json_object"}),
            session=None,  # type: ignore[arg-type]
        )
        await _consume(response)

        call_args = mock_stream_chat.call_args.args
        messages = call_args[3]
        response_format_arg = call_args[7]
        assert messages[0] == ChatMessage(
            role="system", content="回答は JSON 形式で出力してください。"
        )
        assert response_format_arg == {"type": "json_object"}

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_does_not_pass_response_format_when_not_specified(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """responseFormat未指定時、response_formatを渡さずJSON指示文も前置しないこと"""
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator([])
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        await _consume(response)

        call_args = mock_stream_chat.call_args.args
        messages = call_args[3]
        response_format_arg = call_args[7]
        assert messages[0] == ChatMessage(role="user", content="こんにちは")
        assert response_format_arg is None

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_emits_error_event_and_persists_error_status_when_azure_call_fails(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """Azure呼び出し中に例外が発生した場合、errorイベント送出後ERRORステータスで永続化すること"""
        from app.models.message import MessageContent, MessageContentStatus

        async def _raise(*args: Any, **kwargs: Any) -> AsyncIterator[Any]:
            """最初に例外を送出する非同期ジェネレータ。"""
            raise RuntimeError("azure error")
            yield  # pragma: no cover - ジェネレータにするためのダミー

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _raise()
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.ERROR,
            question="こんにちは",
            answer="",
        )
        mock_find_room.return_value = None

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        chunks = await _consume(response)
        body = b"".join(chunks).decode()

        # 移植元と同じく、errorイベントの後にERRORステータスのmessage_contentが届くこと
        events = sse_events(body, typed_only=True)
        assert [event["type"] for event in events] == ["error", "message_content"]
        assert "azure error" in events[0]["message"]
        assert events[1]["data"]["status"] == "ERROR"

        saved_content = mock_save_content.await_args.args[0]
        assert saved_content.status == MessageContentStatus.ERROR
        # 例外メッセージで回答本文を上書きせず、ストリーム済みの内容(この場合は空)を保持すること
        assert saved_content.answer == ""

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_preserves_partial_answer_when_azure_call_fails_mid_stream(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """途中までtext_deltaを配信後に例外が発生した場合、例外メッセージで回答を上書きしないこと"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        async def _raise_after_first_chunk(
            *args: Any, **kwargs: Any
        ) -> AsyncIterator[Any]:
            """最初のチャンクを返した後に例外を送出する非同期ジェネレータ。"""
            yield ChatStreamChunk(text_delta="途中まで回答")
            raise RuntimeError("azure error")

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _raise_after_first_chunk()
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.ERROR,
            question="こんにちは",
            answer="途中まで回答",
        )
        mock_find_room.return_value = None

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        await _consume(response)

        saved_content = mock_save_content.await_args.args[0]
        assert saved_content.status == MessageContentStatus.ERROR
        assert saved_content.answer == "途中まで回答"

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_persists_content_and_usage_even_when_client_disconnects_mid_stream(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """クライアント切断でジェネレータがaclose()された場合でも、内容とトークン使用量を永続化すること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        async def _hang_after_first_chunk(
            *args: Any, **kwargs: Any
        ) -> AsyncIterator[Any]:
            """最初のチャンクを返した後に待ち続ける非同期ジェネレータ。"""
            yield ChatStreamChunk(text_delta="途中まで")
            yield ChatStreamChunk(input_tokens=3, output_tokens=2)
            # クライアント切断を模すため、ここで無期限に待つ(aclose()でGeneratorExitが
            # 送出される想定の待機ポイント)。
            import asyncio

            await asyncio.Event().wait()

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _hang_after_first_chunk()
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="途中まで",
        )
        mock_find_room.return_value = None

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(),
            session=None,  # type: ignore[arg-type]
        )
        agen = response.body_iterator
        # message_stopまで届く前に切断された状況を模すため、text_deltaイベントを
        # 1件読み進めた直後にaclose()し、GeneratorExitを送出させる。
        await agen.__anext__()  # type: ignore[attr-defined]
        await agen.aclose()  # type: ignore[attr-defined]

        # GeneratorExitはfinallyでの永続化を妨げないこと（try/exceptでは捕捉されない
        # BaseException派生のため、finallyへ確実に到達している必要がある）。
        mock_save_content.assert_awaited_once()
        saved_content = mock_save_content.await_args.args[0]
        assert saved_content.answer == "途中まで"


class TestStreamMessageContentRegenerate:
    """MessageService.stream_message_content のmessageContentId(再生成)分岐のテスト"""

    @patch(
        "app.services.message_service.MessageContentRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    async def test_raises_404_when_message_content_not_found_for_regenerate(
        self, mock_find_content: MagicMock, test_user: User
    ) -> None:
        """指定messageContentIdのメッセージ内容が存在しない場合404になること"""
        mock_find_content.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            await MessageService.stream_message_content(
                "tenant-1",
                test_user,
                _request(messageId=None, messageContentId="content-1"),
                session=None,  # type: ignore[arg-type]
            )

        assert exc_info.value.status_code == 404

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.update_answer")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_service.MessageContentRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    async def test_regenerates_existing_content_and_overwrites_answer(
        self,
        mock_find_content: MagicMock,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_update_answer: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """messageContentId指定時、既存の回答が上書きされ質問文は変更されないこと"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="元の質問",
            answer="元の回答",
        )
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="新しい回答"),
                ChatStreamChunk(input_tokens=10, output_tokens=5),
            ]
        )
        mock_update_answer.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="元の質問",
            answer="新しい回答",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(messageId=None, messageContentId="content-1"),
            session=None,  # type: ignore[arg-type]
        )
        chunks = await _consume(response)
        body = b"".join(chunks).decode()

        final_event = sse_events(body, typed_only=True)[-1]
        assert final_event["type"] == "message_content"
        assert final_event["data"]["question"] == "元の質問"
        assert final_event["data"]["answer"] == "新しい回答"

        mock_update_answer.assert_awaited_once()
        _, update_kwargs = mock_update_answer.await_args
        assert update_kwargs["answer"] == "新しい回答"
        assert update_kwargs["status"] == MessageContentStatus.OK

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.update_answer")
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_service.MessageContentRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    async def test_emits_error_event_when_regenerate_target_deleted_during_stream(
        self,
        mock_find_content: MagicMock,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_update_answer: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """再生成対象がストリーミング中に削除され永続化できない場合、最後にerrorイベントを送ること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        # 開始時の存在確認では見つかり、永続化時の再取得では削除済み(None)になる競合
        mock_find_content.side_effect = [
            MessageContent(
                id="content-1",
                tenant_id="tenant-1",
                message_id="msg-1",
                status=MessageContentStatus.OK,
                question="元の質問",
                answer="元の回答",
            ),
            None,
        ]
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="新しい回答"),
                ChatStreamChunk(input_tokens=10, output_tokens=5),
            ]
        )
        mock_new_session = _mock_new_session()
        mock_get_session_maker.return_value = MagicMock(return_value=mock_new_session)

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(messageId=None, messageContentId="content-1"),
            session=None,  # type: ignore[arg-type]
        )
        body = b"".join(await _consume(response)).decode()

        events = sse_events(body, typed_only=True)
        assert [event["type"] for event in events] == [
            "text_delta",
            "message_stop",
            "error",
        ]
        assert events[-1]["message"] == "エラーが発生しました。"
        mock_update_answer.assert_not_called()

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.update_answer")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_service.MessageContentRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    async def test_regenerate_preserves_question_when_error_occurs(
        self,
        mock_find_content: MagicMock,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_update_answer: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """再生成中にエラーが発生した場合もERRORステータスで上書きされ質問文は保持されること"""
        from app.models.message import MessageContent, MessageContentStatus

        async def _raise(*args: Any, **kwargs: Any) -> AsyncIterator[Any]:
            """最初に例外を送出する非同期ジェネレータ。"""
            raise RuntimeError("azure error")
            yield  # pragma: no cover - ジェネレータにするためのダミー

        mock_find_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="元の質問",
            answer="元の回答",
        )
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _raise()
        mock_update_answer.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.ERROR,
            question="元の質問",
            answer="",
        )
        mock_find_room.return_value = None

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(messageId=None, messageContentId="content-1"),
            session=None,  # type: ignore[arg-type]
        )
        await _consume(response)

        mock_update_answer.assert_awaited_once()
        _, update_kwargs = mock_update_answer.await_args
        assert update_kwargs["status"] == MessageContentStatus.ERROR
        assert update_kwargs["answer"] == ""


class TestStreamMessageContentCreateLibrary:
    """MessageService.stream_message_content のライブラリ生成(isCreateLibrary)モードのテスト"""

    def _library_prompt(self) -> MagicMock:
        """ライブラリ生成用のシステムプロンプトを模したモックを作る。"""
        return MagicMock(content="ライブラリ生成用システムプロンプト")

    @patch("app.services.message_persistence.get_session_maker")
    @patch(
        "app.services.message_persistence.LibraryRepository.create_with_content",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.SystemPromptTemplateRepository.find_by_type",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_streams_library_title_and_content_delta_then_persists_library(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_find_prompt: MagicMock,
        mock_save_library: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """isCreateLibrary=trueの場合、library_title_delta/library_content_deltaを配信しライブラリを永続化すること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_find_prompt.return_value = self._library_prompt()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="<<<TITLE>>>\nタイトルA\n"),
                ChatStreamChunk(text_delta="<<<CONTENT>>>\n本文B\n"),
                ChatStreamChunk(text_delta="<<<COMMENT>>>\nコメントC"),
                ChatStreamChunk(input_tokens=10, output_tokens=5),
            ]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="コメントC",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(isCreateLibrary=True),
            session=None,  # type: ignore[arg-type]
        )
        chunks = await _consume(response)
        body = b"".join(chunks).decode()

        events = sse_events(body, typed_only=True)
        texts_by_type: dict[str, str] = {}
        for event in events:
            if "text" in event:
                texts_by_type[event["type"]] = (
                    texts_by_type.get(event["type"], "") + event["text"]
                )
        assert texts_by_type["library_title_delta"].startswith("タイトルA")
        assert texts_by_type["library_content_delta"].startswith("本文B")
        assert texts_by_type["text_delta"] == "コメントC"
        assert [event["type"] for event in events][-2:] == [
            "message_stop",
            "message_content",
        ]

        mock_save_library.assert_awaited_once()
        saved_library = mock_save_library.await_args.args[0]
        assert saved_library.title == "タイトルA"
        assert mock_save_library.await_args.args[1] == "本文B"
        assert saved_library.tenant_id == "tenant-1"
        assert saved_library.message_id == "msg-1"

    @patch("app.services.message_persistence.get_session_maker")
    @patch(
        "app.services.message_persistence.LibraryRepository.create_with_content",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.SystemPromptTemplateRepository.find_by_type",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_falls_back_to_default_title_when_title_empty(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_find_prompt: MagicMock,
        mock_save_library: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """タイトルが空の場合、デフォルト値「ライブラリ」で永続化され案内文がtext_deltaで配信されること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_find_prompt.return_value = self._library_prompt()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="<<<TITLE>>>\n<<<CONTENT>>>\n本文のみ"),
                ChatStreamChunk(input_tokens=10, output_tokens=5),
            ]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="「ライブラリ」を作成しました",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(isCreateLibrary=True),
            session=None,  # type: ignore[arg-type]
        )
        chunks = await _consume(response)
        body = b"".join(chunks).decode()

        assert '"text": "「ライブラリ」を作成しました"' in body
        saved_library = mock_save_library.await_args.args[0]
        assert saved_library.title == "ライブラリ"

    @patch("app.services.message_persistence.get_session_maker")
    @patch(
        "app.services.message_persistence.LibraryRepository.create_with_content",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.SystemPromptTemplateRepository.find_by_type",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.enforce_within_quota", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_truncates_title_to_255_characters(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_find_prompt: MagicMock,
        mock_save_library: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """タイトルが255文字を超える場合、255文字に切り詰められて永続化されること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        long_title = "あ" * 300
        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_find_prompt.return_value = self._library_prompt()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(
                    text_delta=f"<<<TITLE>>>\n{long_title}\n<<<CONTENT>>>\n本文"
                ),
                ChatStreamChunk(input_tokens=10, output_tokens=5),
            ]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="",
        )
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            _request(isCreateLibrary=True),
            session=None,  # type: ignore[arg-type]
        )
        await _consume(response)

        saved_library = mock_save_library.await_args.args[0]
        assert len(saved_library.title) == 255
