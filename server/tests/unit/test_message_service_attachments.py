from unittest.mock import AsyncMock, MagicMock, patch
from app.core.llm_client import ChatMessage
from app.schemas.attachment import AttachmentFile
from app.schemas.message import MessageContentCreateRequest, MessageContentHistoryTurn
from app.services.message_service import (
    MessageService,
    _apply_attachment_files,
)
from app.models.user import User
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


class TestMessageContentCreateRequestHistory:
    """MessageContentHistoryTurn を含むリクエストの組み立て確認"""

    def test_history_messages_default_to_empty_list(self) -> None:
        """historyMessages省略時は空リストになること"""
        req = MessageContentCreateRequest(messageId="msg-1", userInput="質問")
        assert req.historyMessages == []

    def test_history_messages_are_parsed(self) -> None:
        """historyMessagesが指定通りパースされること"""
        req = MessageContentCreateRequest(
            messageId="msg-1",
            userInput="質問",
            historyMessages=[
                MessageContentHistoryTurn(role="user", content="過去の質問")
            ],
        )
        assert req.historyMessages[0].role == "user"
        assert req.historyMessages[0].content == "過去の質問"


class TestMessageContentCreateRequestAttachmentFiles:
    """MessageContentCreateRequest の attachmentFiles/historyAttachmentFiles 検証"""

    def _file(self, name: str = "a.png") -> AttachmentFile:
        """テスト用の添付ファイルを作る。"""
        return AttachmentFile(name=name, type="image/png", data=b"data")

    def test_attachment_files_default_to_empty_list(self) -> None:
        """attachmentFiles/historyAttachmentFiles省略時は空リストになること"""
        req = MessageContentCreateRequest(messageId="msg-1", userInput="質問")
        assert req.attachmentFiles == []
        assert req.historyAttachmentFiles == []

    def test_accepts_when_history_attachment_count_mismatches(self) -> None:
        """historyAttachmentFilesの件数がattachmentsCount合計と一致しなくても、移植元と同じく受け付けること"""
        req = MessageContentCreateRequest(
            messageId="msg-1",
            userInput="質問",
            historyMessages=[
                MessageContentHistoryTurn(
                    role="user", content="過去の質問", attachmentsCount=2
                )
            ],
            historyAttachmentFiles=[self._file("a.png")],
        )
        assert len(req.historyAttachmentFiles) == 1


class TestApplyAttachmentFiles:
    """message_service._apply_attachment_files のテスト"""

    def _file(
        self, name: str = "photo.png", content_type: str = "image/png"
    ) -> AttachmentFile:
        """テスト用の添付ファイルを作る。"""
        return AttachmentFile(name=name, type=content_type, data=b"data")

    def test_returns_as_is_when_no_files(self) -> None:
        """添付ファイルがない場合そのまま返すこと"""
        messages = [ChatMessage(role="user", content="こんにちは")]
        assert _apply_attachment_files(messages, []) == messages

    def test_converts_last_user_turn_content_to_multimodal_list(self) -> None:
        """末尾のuser発話のcontentがマルチモーダル形式に変換されること"""
        messages = [
            ChatMessage(role="assistant", content="回答1"),
            ChatMessage(role="user", content="質問2"),
        ]
        result = _apply_attachment_files(messages, [self._file()])

        assert result[0] == messages[0]
        assert isinstance(result[1].content, list)
        assert result[1].content[0] == {"type": "text", "text": "質問2"}

    def test_returns_as_is_when_no_user_turn_exists(self) -> None:
        """user発話が存在しない場合は何もしないこと"""
        messages = [ChatMessage(role="assistant", content="回答のみ")]
        assert _apply_attachment_files(messages, [self._file()]) == messages


class TestStreamMessageContentWithAttachmentFiles:
    """MessageService.stream_message_content の添付ファイル関連テスト"""

    @patch("app.services.message_persistence.get_session_maker")
    @patch(
        "app.services.message_service.MessageContentRepository.save_attachment_files"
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
    async def test_persists_attachment_files_and_reflects_them_in_message_content_event(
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
        mock_save_attachment_files: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """attachmentFilesを含むリクエストの場合、MessageFileを保存しmessage_contentイベントに反映すること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus, MessageFile

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="回答"),
                ChatStreamChunk(input_tokens=1, output_tokens=1),
            ]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="回答",
        )
        mock_save_attachment_files.return_value = [
            MessageFile(
                id="file-1",
                tenant_id="tenant-1",
                name="a.png",
                type="image/png",
                data=b"data",
                message_id="content-1",
            )
        ]
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        req = _request(
            attachmentFiles=[
                AttachmentFile(name="a.png", type="image/png", data=b"data")
            ]
        )
        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            req,
            session=None,  # type: ignore[arg-type]
        )
        body = b"".join(await _consume(response)).decode()

        mock_save_attachment_files.assert_awaited_once()
        saved_files_arg = mock_save_attachment_files.await_args.args[0]
        assert len(saved_files_arg) == 1
        assert saved_files_arg[0].name == "a.png"
        assert saved_files_arg[0].message_id == "content-1"
        assert '"name": "a.png"' in body

    @patch("app.services.message_persistence.get_session_maker")
    @patch(
        "app.services.message_service.MessageContentRepository.save_attachment_files"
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
    async def test_does_not_save_attachment_files_when_none_provided(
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
        mock_save_attachment_files: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """attachmentFilesが空の場合、save_attachment_filesを呼ばずattachmentFiles=[]で永続化すること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="回答"),
                ChatStreamChunk(input_tokens=1, output_tokens=1),
            ]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="回答",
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
        body = b"".join(await _consume(response)).decode()

        mock_save_attachment_files.assert_not_awaited()
        assert '"attachmentFiles": []' in body

    @patch("app.services.message_persistence.get_session_maker")
    @patch(
        "app.services.message_service.MessageContentRepository.save_attachment_files"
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
    async def test_persists_token_usage_and_emits_message_content_even_when_attachment_save_fails(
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
        mock_save_attachment_files: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """添付ファイルの永続化が失敗しても、トークン使用量の永続化とmessage_contentイベント送出は行われること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = _assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [
                ChatStreamChunk(text_delta="回答"),
                ChatStreamChunk(input_tokens=10, output_tokens=5),
            ]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="回答",
        )
        mock_save_attachment_files.side_effect = RuntimeError("db error")
        mock_find_room.return_value = MagicMock(updated_at=None)

        mock_new_session = _mock_new_session()
        mock_session_maker = MagicMock(return_value=mock_new_session)
        mock_get_session_maker.return_value = mock_session_maker

        req = _request(
            attachmentFiles=[
                AttachmentFile(name="a.png", type="image/png", data=b"data")
            ]
        )
        response = await MessageService.stream_message_content(
            "tenant-1",
            test_user,
            req,
            session=None,  # type: ignore[arg-type]
        )
        body = b"".join(await _consume(response)).decode()

        mock_save_attachment_files.assert_awaited_once()
        mock_new_session.rollback.assert_awaited_once()
        # 添付ファイル保存失敗後もRoom更新・message_contentイベント送出まで到達すること
        final_event = sse_events(body, typed_only=True)[-1]
        assert final_event["type"] == "message_content"
        assert final_event["data"]["attachmentFiles"] == []
