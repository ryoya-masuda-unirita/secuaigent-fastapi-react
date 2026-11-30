from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi import HTTPException
from app.core.llm_client import ChatMessage, EmbeddingResult
from app.core.vector_store import VectorSearchResult
from app.models.ai_model import AIModel, AIModelEndpointType
from app.models.token_usage import TokenUsage
from app.services.message_service import (
    MessageService,
)
from app.models.user import User
from sqlalchemy.ext.asyncio import AsyncSession
from tests.unit.rag_helpers import (
    build_embedding_endpoint,
    build_file,
    build_index,
    build_rag_assistant,
    build_vdb_endpoint,
)

from tests.unit.message_service_helpers import (
    _ai_model,
    _tenant_endpoint,
    _assistant_endpoint,
    _message,
    _request,
    _AsyncChunkIterator,
    _consume,
    _mock_new_session,
)

from tests.unit import message_service_helpers as _helpers

_assistant_available = _helpers._assistant_available


class TestStreamMessageContentRag:
    """MessageService.stream_message_content のSAAS_RAG分岐のテスト"""

    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_rag_assistant_has_no_index_id(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        test_user: User,
    ) -> None:
        """SAAS_RAGアシスタントにindex_idが紐付いていない場合400になること"""
        mock_find_message.return_value = _message()

        with (
            patch(
                "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_assistant,
            patch(
                "app.services.message_stream.enforce_within_quota",
                new_callable=AsyncMock,
            ),
            patch(
                "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
                new_callable=AsyncMock,
            ) as mock_find_endpoint,
            patch(
                "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
                new_callable=AsyncMock,
            ) as mock_find_model,
        ):
            mock_find_assistant.return_value = build_rag_assistant(index_id=None)
            mock_find_endpoint.return_value = (
                _assistant_endpoint(),
                _tenant_endpoint(),
            )
            mock_find_model.return_value = _ai_model()

            with pytest.raises(HTTPException) as exc_info:
                await MessageService.stream_message_content(
                    "tenant-1",
                    test_user,
                    _request(),
                    session=None,  # type: ignore[arg-type]
                )

        assert exc_info.value.status_code == 400

    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_rag_index_not_found(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        test_user: User,
    ) -> None:
        """index_idはあるがインデックスが存在しない場合400になること"""
        mock_find_message.return_value = _message()

        with (
            patch(
                "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_assistant,
            patch(
                "app.services.message_stream.enforce_within_quota",
                new_callable=AsyncMock,
            ),
            patch(
                "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
                new_callable=AsyncMock,
            ) as mock_find_endpoint,
            patch(
                "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
                new_callable=AsyncMock,
            ) as mock_find_model,
            patch(
                "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_index,
        ):
            mock_find_assistant.return_value = build_rag_assistant()
            mock_find_endpoint.return_value = (
                _assistant_endpoint(),
                _tenant_endpoint(),
            )
            mock_find_model.return_value = _ai_model()
            mock_find_index.return_value = None

            with pytest.raises(HTTPException) as exc_info:
                await MessageService.stream_message_content(
                    "tenant-1",
                    test_user,
                    _request(),
                    session=None,  # type: ignore[arg-type]
                )

        assert exc_info.value.status_code == 400

    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_rag_embedding_endpoint_not_found(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        test_user: User,
    ) -> None:
        """インデックスに埋め込みタイプのエンドポイントが紐付いていない場合400になること"""
        mock_find_message.return_value = _message()

        with (
            patch(
                "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_assistant,
            patch(
                "app.services.message_stream.enforce_within_quota",
                new_callable=AsyncMock,
            ),
            patch(
                "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
                new_callable=AsyncMock,
            ) as mock_find_endpoint,
            patch(
                "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
                new_callable=AsyncMock,
            ) as mock_find_model,
            patch(
                "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_index,
            patch(
                "app.services.message_rag.IndexRepository"
                ".find_tenant_endpoints_grouped_by_index_ids",
                new_callable=AsyncMock,
            ) as mock_find_index_endpoints,
        ):
            mock_find_assistant.return_value = build_rag_assistant()
            mock_find_endpoint.return_value = (
                _assistant_endpoint(),
                _tenant_endpoint(),
            )
            mock_find_model.return_value = _ai_model()
            mock_find_index.return_value = build_index()
            mock_find_index_endpoints.return_value = {"index-1": []}

            with pytest.raises(HTTPException) as exc_info:
                await MessageService.stream_message_content(
                    "tenant-1",
                    test_user,
                    _request(),
                    session=None,  # type: ignore[arg-type]
                )

        assert exc_info.value.status_code == 400

    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_rag_vector_db_endpoint_not_found(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        test_user: User,
    ) -> None:
        """テナントにVDBタイプのエンドポイントが存在しない場合400になること"""
        mock_find_message.return_value = _message()

        with (
            patch(
                "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_assistant,
            patch(
                "app.services.message_stream.enforce_within_quota",
                new_callable=AsyncMock,
            ),
            patch(
                "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
                new_callable=AsyncMock,
            ) as mock_find_endpoint,
            patch(
                "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
                new_callable=AsyncMock,
            ) as mock_find_model,
            patch(
                "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_index,
            patch(
                "app.services.message_rag.IndexRepository"
                ".find_tenant_endpoints_grouped_by_index_ids",
                new_callable=AsyncMock,
            ) as mock_find_index_endpoints,
            patch(
                "app.services.message_rag.TenantEndpointRepository"
                ".find_by_tenant_id_and_type",
                new_callable=AsyncMock,
            ) as mock_find_vdb_endpoints,
        ):
            mock_find_assistant.return_value = build_rag_assistant()
            mock_find_endpoint.return_value = (
                _assistant_endpoint(),
                _tenant_endpoint(),
            )
            mock_find_model.return_value = _ai_model()
            mock_find_index.return_value = build_index()
            mock_find_index_endpoints.return_value = {
                "index-1": [build_embedding_endpoint()]
            }
            mock_find_vdb_endpoints.return_value = []

            with pytest.raises(HTTPException) as exc_info:
                await MessageService.stream_message_content(
                    "tenant-1",
                    test_user,
                    _request(),
                    session=None,  # type: ignore[arg-type]
                )

        assert exc_info.value.status_code == 400

    @patch("app.services.message_stream.require_owned_room", new_callable=AsyncMock)
    @patch(
        "app.services.message_service.MessageRepository.find_by_tenant_id_and_id",
        new_callable=AsyncMock,
    )
    async def test_raises_400_when_rag_embedding_creation_fails(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        test_user: User,
    ) -> None:
        """埋め込みAPI呼び出しが例外を送出した場合、500ではなく400になること"""
        mock_find_message.return_value = _message()

        with (
            patch(
                "app.services.message_service.AssistantRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_assistant,
            patch(
                "app.services.message_stream.enforce_within_quota",
                new_callable=AsyncMock,
            ),
            patch(
                "app.services.message_stream.AssistantEndpointRepository.find_chat_endpoint",
                new_callable=AsyncMock,
            ) as mock_find_endpoint,
            patch(
                "app.services.message_stream.AIModelRepository.find_by_endpoint_type_and_name",
                new_callable=AsyncMock,
            ) as mock_find_model,
            patch(
                "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
                new_callable=AsyncMock,
            ) as mock_find_index,
            patch(
                "app.services.message_rag.IndexRepository"
                ".find_tenant_endpoints_grouped_by_index_ids",
                new_callable=AsyncMock,
            ) as mock_find_index_endpoints,
            patch(
                "app.services.message_rag.TenantEndpointRepository"
                ".find_by_tenant_id_and_type",
                new_callable=AsyncMock,
            ) as mock_find_vdb_endpoints,
            patch(
                "app.services.message_rag.AzureLlmEmbeddingClient.create_embedding",
                new_callable=AsyncMock,
            ) as mock_create_embedding,
        ):
            mock_find_assistant.return_value = build_rag_assistant()
            mock_find_endpoint.return_value = (
                _assistant_endpoint(),
                _tenant_endpoint(),
            )
            mock_find_model.return_value = _ai_model()
            mock_find_index.return_value = build_index()
            mock_find_index_endpoints.return_value = {
                "index-1": [build_embedding_endpoint()]
            }
            mock_find_vdb_endpoints.return_value = [build_vdb_endpoint()]
            mock_create_embedding.side_effect = RuntimeError("azure auth error")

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
        "app.services.message_rag.FileRepository.find_not_deleted_by_ids_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureAiSearchVectorStoreClient.similarity_search",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureLlmEmbeddingClient.create_embedding",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.TenantEndpointRepository.find_by_tenant_id_and_type",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository"
        ".find_tenant_endpoints_grouped_by_index_ids",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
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
    async def test_rag_streams_with_context_from_vector_search(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_find_index: MagicMock,
        mock_find_index_endpoints: MagicMock,
        mock_find_vdb_endpoints: MagicMock,
        mock_create_embedding: MagicMock,
        mock_similarity_search: MagicMock,
        mock_find_files: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """ベクトル検索結果からRAGコンテキストを構築し、システムメッセージ追加・永続化すること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = build_rag_assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())

        def _find_model_side_effect(
            endpoint_type: AIModelEndpointType, name: str, session: AsyncSession
        ) -> AIModel:
            """エンドポイント種別ごとに対応するAIモデルを返す。"""
            if endpoint_type == AIModelEndpointType.AZURE_OPENAI_CHAT:
                return _ai_model()
            return _ai_model(name="text-embedding-ada-002", token_weight="2.0")

        mock_find_model.side_effect = _find_model_side_effect
        mock_find_index.return_value = build_index()
        mock_find_index_endpoints.return_value = {
            "index-1": [build_embedding_endpoint()]
        }
        mock_find_vdb_endpoints.return_value = [build_vdb_endpoint()]
        mock_create_embedding.return_value = EmbeddingResult(
            embedding=[0.1, 0.2], tokens=7
        )
        mock_similarity_search.return_value = [
            VectorSearchResult(content="資料1", file_unique_id="f001"),
            VectorSearchResult(content="資料2", file_unique_id="f002"),
        ]
        mock_find_files.return_value = [
            build_file("f001", reference="ref1.pdf"),
            build_file("f002", reference="ref2.pdf"),
        ]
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
            context="資料1資料2",
            file_paths="ref1.pdf,ref2.pdf",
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

        # ベクトル検索(Azure AI Search)にはVDB接続情報が属するテナントID
        # (`vdb.tenant_id`)がインデックス名として渡されること。
        mock_similarity_search.assert_awaited_once()
        assert mock_similarity_search.await_args.args[2] == "tenant-1"

        # チャットへの会話履歴の先頭に、区切り文字なしで連結したRAGコンテキストを
        # 含むシステムメッセージが追加されていること。
        chat_messages_arg = mock_stream_chat.call_args.args[3]
        assert chat_messages_arg[0].role == "system"
        assert "資料1資料2" in chat_messages_arg[0].content

        saved_content = mock_save_content.await_args.args[0]
        assert saved_content.context == "資料1資料2"
        assert saved_content.file_paths == "ref1.pdf,ref2.pdf"

        # 埋め込みトークン数・埋め込みcredit(token_weight=2.0のため ceil(7*2.0/1000)=1)
        # が TokenUsage として永続化されること。
        added_objects = [call.args[0] for call in mock_new_session.add.call_args_list]
        token_usages = [obj for obj in added_objects if isinstance(obj, TokenUsage)]
        assert len(token_usages) == 1
        assert token_usages[0].embedding_tokens == 7
        assert token_usages[0].embedding_credits == 1

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_rag.FileRepository.find_not_deleted_by_ids_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureAiSearchVectorStoreClient.similarity_search",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureLlmEmbeddingClient.create_embedding",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.TenantEndpointRepository.find_by_tenant_id_and_type",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository"
        ".find_tenant_endpoints_grouped_by_index_ids",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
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
    async def test_passes_tools_to_llm_client_for_saas_rag(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_find_index: MagicMock,
        mock_find_index_endpoints: MagicMock,
        mock_find_vdb_endpoints: MagicMock,
        mock_create_embedding: MagicMock,
        mock_similarity_search: MagicMock,
        mock_find_files: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """SAAS_RAGでtoolsを指定した場合、AzureLlmChatClient.stream_chatへ変換済みtoolsが渡ること"""
        from app.models.message import MessageContent, MessageContentStatus
        from app.schemas.message import ToolConfig

        def _find_model_side_effect(
            endpoint_type: AIModelEndpointType, name: str, session: AsyncSession
        ) -> AIModel:
            """エンドポイント種別ごとに対応するAIモデルを返す。"""
            if endpoint_type == AIModelEndpointType.AZURE_OPENAI_CHAT:
                return _ai_model()
            return _ai_model(name="text-embedding-ada-002", token_weight="2.0")

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = build_rag_assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.side_effect = _find_model_side_effect
        mock_find_index.return_value = build_index()
        mock_find_index_endpoints.return_value = {
            "index-1": [build_embedding_endpoint()]
        }
        mock_find_vdb_endpoints.return_value = [build_vdb_endpoint()]
        mock_create_embedding.return_value = EmbeddingResult(
            embedding=[0.1, 0.2], tokens=7
        )
        mock_similarity_search.return_value = []
        mock_find_files.return_value = []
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
        "app.services.message_rag.FileRepository.find_not_deleted_by_ids_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureAiSearchVectorStoreClient.similarity_search",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureLlmEmbeddingClient.create_embedding",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.TenantEndpointRepository.find_by_tenant_id_and_type",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository"
        ".find_tenant_endpoints_grouped_by_index_ids",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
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
    async def test_json_response_instruction_precedes_rag_context_message(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_find_index: MagicMock,
        mock_find_index_endpoints: MagicMock,
        mock_find_vdb_endpoints: MagicMock,
        mock_create_embedding: MagicMock,
        mock_similarity_search: MagicMock,
        mock_find_files: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """SAAS_RAGでresponseFormat指定時、JSON指示のsystemメッセージがRAGコンテキストの
        systemメッセージより先頭に来ること"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        def _find_model_side_effect(
            endpoint_type: AIModelEndpointType, name: str, session: AsyncSession
        ) -> AIModel:
            """エンドポイント種別ごとに対応するAIモデルを返す。"""
            if endpoint_type == AIModelEndpointType.AZURE_OPENAI_CHAT:
                return _ai_model()
            return _ai_model(name="text-embedding-ada-002", token_weight="2.0")

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = build_rag_assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.side_effect = _find_model_side_effect
        mock_find_index.return_value = build_index()
        mock_find_index_endpoints.return_value = {
            "index-1": [build_embedding_endpoint()]
        }
        mock_find_vdb_endpoints.return_value = [build_vdb_endpoint()]
        mock_create_embedding.return_value = EmbeddingResult(
            embedding=[0.1, 0.2], tokens=7
        )
        mock_similarity_search.return_value = [
            VectorSearchResult(content="資料1", file_unique_id="f001"),
        ]
        mock_find_files.return_value = [build_file("f001", reference="ref1.pdf")]
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [ChatStreamChunk(text_delta="回答")]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="回答",
            context="資料1",
            file_paths="ref1.pdf",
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

        chat_messages_arg = mock_stream_chat.call_args.args[3]
        assert chat_messages_arg[0] == ChatMessage(
            role="system", content="回答は JSON 形式で出力してください。"
        )
        assert chat_messages_arg[1].role == "system"
        assert "資料1" in chat_messages_arg[1].content
        assert mock_stream_chat.call_args.args[7] == {"type": "json_object"}

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_rag.FileRepository.find_not_deleted_by_ids_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureAiSearchVectorStoreClient.similarity_search",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureLlmEmbeddingClient.create_embedding",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.TenantEndpointRepository.find_by_tenant_id_and_type",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository"
        ".find_tenant_endpoints_grouped_by_index_ids",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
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
    async def test_rag_skips_files_not_found_in_tenant(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_find_index: MagicMock,
        mock_find_index_endpoints: MagicMock,
        mock_find_vdb_endpoints: MagicMock,
        mock_create_embedding: MagicMock,
        mock_similarity_search: MagicMock,
        mock_find_files: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """検索結果の一部がテナント内に存在しないファイルの場合、コンテキストに反映されないこと"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = build_rag_assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_find_index.return_value = build_index()
        mock_find_index_endpoints.return_value = {
            "index-1": [build_embedding_endpoint()]
        }
        mock_find_vdb_endpoints.return_value = [build_vdb_endpoint()]
        mock_create_embedding.return_value = EmbeddingResult(
            embedding=[0.1, 0.2], tokens=3
        )
        mock_similarity_search.return_value = [
            VectorSearchResult(content="資料1", file_unique_id="f001"),
            VectorSearchResult(content="資料2(未解決)", file_unique_id="f999"),
        ]
        # f999はテナント内に存在しないため、find_by_ids_and_tenant_idの戻り値に含めない。
        mock_find_files.return_value = [build_file("f001", reference="ref1.pdf")]
        mock_stream_chat.return_value = _AsyncChunkIterator(
            [ChatStreamChunk(input_tokens=1, output_tokens=1)]
        )
        mock_save_content.return_value = MessageContent(
            id="content-1",
            tenant_id="tenant-1",
            message_id="msg-1",
            status=MessageContentStatus.OK,
            question="こんにちは",
            answer="",
            context="資料1",
            file_paths="ref1.pdf",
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
        assert saved_content.context == "資料1"
        assert saved_content.file_paths == "ref1.pdf"

    @patch("app.services.message_persistence.get_session_maker")
    @patch("app.services.message_service.MessageContentRepository.save")
    @patch(
        "app.services.message_service.RoomRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch("app.services.message_stream.AzureLlmChatClient.stream_chat")
    @patch(
        "app.services.message_rag.FileRepository.find_not_deleted_by_ids_and_tenant_id",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureAiSearchVectorStoreClient.similarity_search",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.AzureLlmEmbeddingClient.create_embedding",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.TenantEndpointRepository.find_by_tenant_id_and_type",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository"
        ".find_tenant_endpoints_grouped_by_index_ids",
        new_callable=AsyncMock,
    )
    @patch(
        "app.services.message_rag.IndexRepository.find_by_id_and_tenant_id",
        new_callable=AsyncMock,
    )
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
    async def test_rag_no_system_message_when_search_returns_empty(
        self,
        mock_find_message: MagicMock,
        mock_require_owned_room: MagicMock,
        mock_find_assistant: MagicMock,
        mock_enforce: MagicMock,
        mock_find_endpoint: MagicMock,
        mock_find_model: MagicMock,
        mock_find_index: MagicMock,
        mock_find_index_endpoints: MagicMock,
        mock_find_vdb_endpoints: MagicMock,
        mock_create_embedding: MagicMock,
        mock_similarity_search: MagicMock,
        mock_find_files: MagicMock,
        mock_stream_chat: MagicMock,
        mock_find_room: MagicMock,
        mock_save_content: MagicMock,
        mock_get_session_maker: MagicMock,
        test_user: User,
    ) -> None:
        """ベクトル検索結果が空の場合、RAGシステムメッセージを追加しないこと"""
        from app.core.llm_client import ChatStreamChunk
        from app.models.message import MessageContent, MessageContentStatus

        mock_find_message.return_value = _message()
        mock_find_assistant.return_value = build_rag_assistant()
        mock_find_endpoint.return_value = (_assistant_endpoint(), _tenant_endpoint())
        mock_find_model.return_value = _ai_model()
        mock_find_index.return_value = build_index()
        mock_find_index_endpoints.return_value = {
            "index-1": [build_embedding_endpoint()]
        }
        mock_find_vdb_endpoints.return_value = [build_vdb_endpoint()]
        mock_create_embedding.return_value = EmbeddingResult(
            embedding=[0.1, 0.2], tokens=2
        )
        mock_similarity_search.return_value = []
        mock_find_files.return_value = []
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

        chat_messages_arg = mock_stream_chat.call_args.args[3]
        assert chat_messages_arg[0].role == "user"

        saved_content = mock_save_content.await_args.args[0]
        assert saved_content.context is None
        assert saved_content.file_paths is None
