import base64
import json
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import patch
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import sessionmaker
from app.core.llm_client import ChatMessage, ChatStreamChunk
from app.models.assistant import (
    Assistant,
    AssistantEndpoint,
    AssistantType,
)
from app.models.message import (
    Message,
    MessageContent,
)
from app.models.room import Room
from app.models.tenant import Tenant
from app.models.tenant_endpoint import EndpointType, TenantEndpoint
from app.models.token_usage import TokenUsage
from app.repositories.assistant_endpoint_repository import AssistantEndpointRepository
from tests.helpers import sse_events

from tests.integration import message_fixtures as _message_fixtures

messages_tenant = _message_fixtures.messages_tenant
other_tenant = _message_fixtures.other_tenant
message_owner_user = _message_fixtures.message_owner_user
other_user_same_tenant = _message_fixtures.other_user_same_tenant
_add_group = _message_fixtures._add_group
_assistant = _message_fixtures._assistant
message_assistant = _message_fixtures.message_assistant
unassigned_assistant = _message_fixtures.unassigned_assistant
other_group_assistant = _message_fixtures.other_group_assistant
multi_group_assistant = _message_fixtures.multi_group_assistant
message_chat_endpoint = _message_fixtures.message_chat_endpoint
owned_room = _message_fixtures.owned_room
other_users_room = _message_fixtures.other_users_room
owned_message = _message_fixtures.owned_message
other_users_message = _message_fixtures.other_users_message
share_target_group = _message_fixtures.share_target_group
shared_room_share = _message_fixtures.shared_room_share
owned_message_content = _message_fixtures.owned_message_content
other_users_message_content = _message_fixtures.other_users_message_content
owner_headers = _message_fixtures.owner_headers
other_user_headers = _message_fixtures.other_user_headers
_content_form = _message_fixtures._content_form
_patched_llm = _message_fixtures._patched_llm
_last_visible_message_id = _message_fixtures._last_visible_message_id
message_bedrock_endpoint = _message_fixtures.message_bedrock_endpoint
_BEDROCK_MODEL = _message_fixtures._BEDROCK_MODEL
_BEDROCK_MAX_TOKENS = _message_fixtures._BEDROCK_MAX_TOKENS


class TestMessageRouter:
    """メッセージ API のテスト。"""

    class TestCreateMessageContent:
        """メッセージコンテンツ作成のテスト"""

        async def test_stream_with_unassigned_assistant_returns_403_without_llm_call(
            self,
            client: AsyncClient,
            session: AsyncSession,
            owner_headers: dict[str, str],
            owned_room: Room,
            messages_tenant: Tenant,
            unassigned_assistant: Assistant,
        ) -> None:
            """使えないアシスタントのメッセージでは403になり、LLMが呼ばれないこと"""
            message = Message(
                tenant_id=messages_tenant.id,
                room_id=owned_room.id,
                assistant_id=unassigned_assistant.id,
            )
            session.add(message)
            await session.commit()
            await session.refresh(message)

            with patch(
                "app.services.message_stream.AzureLlmChatClient.stream_chat"
            ) as mock_stream_chat:
                async with client as c:
                    response = await c.post(
                        "/api/messages/content",
                        files=_content_form(
                            {"messageId": message.id, "userInput": "こんにちは"}
                        ),
                        headers=owner_headers,
                    )

            assert response.status_code == 403
            mock_stream_chat.assert_not_called()

        async def test_stream_with_unassigned_secure_assistant_returns_403(
            self,
            client: AsyncClient,
            session: AsyncSession,
            owner_headers: dict[str, str],
            owned_room: Room,
            messages_tenant: Tenant,
        ) -> None:
            """使えないSECUREアシスタントも、種類の確認より先に403になること"""
            assistant = Assistant(
                tenant_id=messages_tenant.id,
                type=AssistantType.SECURE,
                name="Secure Assistant",
                include_history=False,
            )
            session.add(assistant)
            await session.commit()
            await session.refresh(assistant)
            message = Message(
                tenant_id=messages_tenant.id,
                room_id=owned_room.id,
                assistant_id=assistant.id,
            )
            session.add(message)
            await session.commit()
            await session.refresh(message)

            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form(
                        {"messageId": message.id, "userInput": "こんにちは"}
                    ),
                    headers=owner_headers,
                )

            assert response.status_code == 403

        async def test_streams_sse_and_persists_message_content(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
            message_chat_endpoint: TenantEndpoint,
            engine: AsyncEngine,
        ) -> None:
            """正常系: SSEでtext_delta・message_stop・message_contentイベントを配信すること"""

            async def _stream_chunks(
                *args: Any, **kwargs: Any
            ) -> AsyncIterator[ChatStreamChunk]:
                """LLM のストリーミング応答を模したチャンクを返す"""
                yield ChatStreamChunk(text_delta="こんにちは")
                yield ChatStreamChunk(input_tokens=10, output_tokens=5)

            # ストリーミング完了後の永続化はリクエストのDIスコープ(テスト用の`session`
            # フィクスチャ)とは独立した新規セッションで行われるため、`get_session_maker`
            # もテスト用エンジンにつなぎ替える。
            test_session_maker = sessionmaker(  # type: ignore[call-overload]
                engine, class_=AsyncSession, expire_on_commit=False
            )
            with (
                patch(
                    "app.services.message_stream.AzureLlmChatClient.stream_chat",
                    side_effect=_stream_chunks,
                ),
                patch(
                    "app.services.message_persistence.get_session_maker",
                    return_value=test_session_maker,
                ),
            ):
                async with client as c:
                    response = await c.post(
                        "/api/messages/content",
                        files=_content_form(
                            {
                                "messageId": owned_message.id,
                                "userInput": "こんにちは",
                            }
                        ),
                        headers=owner_headers,
                    )
                    contents_response = await c.post(
                        "/api/messages/contents",
                        json={"messageIds": [owned_message.id]},
                        headers=owner_headers,
                    )

            assert response.status_code == 200
            events = sse_events(response.text, typed_only=True)
            assert [event["type"] for event in events] == [
                "text_delta",
                "message_stop",
                "message_content",
            ]
            assert events[-1]["data"]["messageId"] == owned_message.id
            # クライアントと同じmultipart形式の送信で、質問・回答が保存されること(Issue #182)
            assert [
                (content["question"], content["answer"])
                for content in contents_response.json()
            ] == [("こんにちは", "こんにちは")]

        async def test_returns_404_when_message_not_found(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """存在しないmessageIdを指定すると404になること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form(
                        {"messageId": "nonexistent", "userInput": "こんにちは"}
                    ),
                    headers=owner_headers,
                )

            assert response.status_code == 404

        async def test_returns_403_when_room_not_owned(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            other_users_message: Message,
        ) -> None:
            """他人のルームに属するメッセージIDを指定するとエラーになること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form(
                        {
                            "messageId": other_users_message.id,
                            "userInput": "こんにちは",
                        }
                    ),
                    headers=owner_headers,
                )

            assert response.status_code == 403

        async def test_regenerates_existing_content_and_keeps_question(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message_content: MessageContent,
            message_chat_endpoint: TenantEndpoint,
            engine: AsyncEngine,
        ) -> None:
            """messageContentId指定時、既存の回答が上書きされ質問文は変更されないこと"""

            async def _stream_chunks(
                *args: Any, **kwargs: Any
            ) -> AsyncIterator[ChatStreamChunk]:
                """LLM のストリーミング応答を模したチャンクを返す"""
                yield ChatStreamChunk(text_delta="新しい回答")
                yield ChatStreamChunk(input_tokens=10, output_tokens=5)

            test_session_maker = sessionmaker(  # type: ignore[call-overload]
                engine, class_=AsyncSession, expire_on_commit=False
            )
            with (
                patch(
                    "app.services.message_stream.AzureLlmChatClient.stream_chat",
                    side_effect=_stream_chunks,
                ),
                patch(
                    "app.services.message_persistence.get_session_maker",
                    return_value=test_session_maker,
                ),
            ):
                async with client as c:
                    response = await c.post(
                        "/api/messages/content",
                        files=_content_form(
                            {
                                "messageContentId": owned_message_content.id,
                                "userInput": "もう一度答えて",
                            }
                        ),
                        headers=owner_headers,
                    )

            assert response.status_code == 200
            final_event = sse_events(response.text, typed_only=True)[-1]
            assert final_event["type"] == "message_content"
            assert final_event["data"]["question"] == "質問です"
            assert final_event["data"]["answer"] == "新しい回答"
            assert final_event["data"]["id"] == owned_message_content.id

        async def test_regenerate_returns_404_when_message_content_not_found(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """存在しないmessageContentIdを指定すると404になること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form(
                        {
                            "messageContentId": "nonexistent",
                            "userInput": "もう一度答えて",
                        }
                    ),
                    headers=owner_headers,
                )

            assert response.status_code == 404

        async def test_regenerate_returns_403_when_room_not_owned(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            other_users_message_content: MessageContent,
        ) -> None:
            """他人のルームに属するmessageContentIdを指定するとエラーになること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form(
                        {
                            "messageContentId": other_users_message_content.id,
                            "userInput": "もう一度答えて",
                        }
                    ),
                    headers=owner_headers,
                )

            assert response.status_code == 403

        async def test_returns_400_when_neither_message_id_nor_content_id_given(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """messageId・messageContentIdのいずれも指定しないとバリデーションエラーになること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form({"userInput": "こんにちは"}),
                    headers=owner_headers,
                )

            assert response.status_code == 400
            assert response.json()["message"] == (
                "messageId または messageContentId のいずれかを指定してください"
            )

        async def test_persists_attachment_files_and_returns_them_in_message_content_event(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
            message_chat_endpoint: TenantEndpoint,
            engine: AsyncEngine,
        ) -> None:
            """attachmentFilesをファイルパートで送信した場合、message_filesに永続化されmessage_contentイベントに反映されること"""

            async def _stream_chunks(
                *args: Any, **kwargs: Any
            ) -> AsyncIterator[ChatStreamChunk]:
                """LLM のストリーミング応答を模したチャンクを返す"""
                yield ChatStreamChunk(text_delta="こんにちは")
                yield ChatStreamChunk(input_tokens=10, output_tokens=5)

            test_session_maker = sessionmaker(  # type: ignore[call-overload]
                engine, class_=AsyncSession, expire_on_commit=False
            )
            with (
                patch(
                    "app.services.message_stream.AzureLlmChatClient.stream_chat",
                    side_effect=_stream_chunks,
                ),
                patch(
                    "app.services.message_persistence.get_session_maker",
                    return_value=test_session_maker,
                ),
            ):
                async with client as c:
                    response = await c.post(
                        "/api/messages/content",
                        files=_content_form(
                            {
                                "messageId": owned_message.id,
                                "userInput": "こんにちは",
                            },
                            attachment_files=[
                                ("photo.png", b"binary-image-data", "image/png")
                            ],
                        ),
                        headers=owner_headers,
                    )
                    contents_response = await c.post(
                        "/api/messages/contents",
                        json={"messageIds": [owned_message.id]},
                        headers=owner_headers,
                    )

            assert response.status_code == 200
            final_event = sse_events(response.text, typed_only=True)[-1]
            assert final_event["type"] == "message_content"
            assert [f["name"] for f in final_event["data"]["attachmentFiles"]] == [
                "photo.png"
            ]

            saved_files = [
                f
                for content in contents_response.json()
                for f in content["attachmentFiles"]
            ]
            assert [(f["name"], f["type"]) for f in saved_files] == [
                ("photo.png", "image/png")
            ]
            assert base64.b64decode(saved_files[0]["data"]) == b"binary-image-data"

        async def test_accepts_text_data_as_plain_form_field(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
            message_chat_endpoint: TenantEndpoint,
            engine: AsyncEngine,
        ) -> None:
            """textDataを通常のフォーム値で送っても受け付け、質問・回答が保存されること"""
            with _patched_llm(engine, "フォーム値の回答"):
                async with client as c:
                    response = await c.post(
                        "/api/messages/content",
                        data={
                            "textData": json.dumps(
                                {"messageId": owned_message.id, "userInput": "質問A"}
                            )
                        },
                        headers=owner_headers,
                    )
                    contents_response = await c.post(
                        "/api/messages/contents",
                        json={"messageIds": [owned_message.id]},
                        headers=owner_headers,
                    )

            assert response.status_code == 200
            assert [
                (content["question"], content["answer"])
                for content in contents_response.json()
            ] == [("質問A", "フォーム値の回答")]

        async def test_returns_400_when_text_data_is_not_json(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """textDataがJSONとして解釈できない場合は400になること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=[("textData", ("blob", "not-json", "application/json"))],
                    headers=owner_headers,
                )

            assert response.status_code == 400

        async def test_returns_400_when_text_data_is_not_object(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """textDataがJSONオブジェクトでない場合は400になること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=[("textData", ("blob", "[]", "application/json"))],
                    headers=owner_headers,
                )

            assert response.status_code == 400
            assert response.json()["message"] == "Input should be an object"

        async def test_returns_400_when_text_data_is_not_utf8(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
        ) -> None:
            """textDataがUTF-8でない場合は文字化けしたまま受け付けず400になること"""
            text_data = json.dumps(
                {"messageId": owned_message.id, "userInput": "こんにちは"},
                ensure_ascii=False,
            ).encode("shift_jis")
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=[("textData", ("blob", text_data, "application/json"))],
                    headers=owner_headers,
                )

            assert response.status_code == 400

        async def test_returns_401_before_parsing_text_data_when_unauthenticated(
            self, client: AsyncClient, messages_tenant: Tenant
        ) -> None:
            """未認証の場合、textDataの解析より先に認証エラー(401)になること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=[("textData", ("blob", "not-json", "application/json"))],
                    headers={"X-Tenant-ID": messages_tenant.id},
                )

            assert response.status_code == 401

        async def test_returns_400_when_text_data_is_missing(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """textDataパートがない場合は400になること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=[("attachmentFiles", ("a.png", b"data", "image/png"))],
                    headers=owner_headers,
                )

            assert response.status_code == 400
            assert response.json()["message"] == "Field required"

        async def test_accepts_history_attachment_count_mismatch(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
            message_chat_endpoint: TenantEndpoint,
            engine: AsyncEngine,
        ) -> None:
            """historyAttachmentFilesを送らず履歴のattachmentsCountだけを送っても、移植元と同じく受け付けて質問・回答が保存されること(Issue #245)"""
            with _patched_llm(engine, "回答"):
                async with client as c:
                    response = await c.post(
                        "/api/messages/content",
                        # 移植元クライアントと同じく、attachmentsCountは送るが
                        # historyAttachmentFilesは送らない
                        files=_content_form(
                            {
                                "messageId": owned_message.id,
                                "userInput": "こんにちは",
                                "historyMessages": [
                                    {
                                        "type": "USER",
                                        "content": "過去",
                                        "attachmentsCount": 1,
                                    }
                                ],
                            }
                        ),
                        headers=owner_headers,
                    )
                    contents_response = await c.post(
                        "/api/messages/contents",
                        json={"messageIds": [owned_message.id]},
                        headers=owner_headers,
                    )

            assert response.status_code == 200
            assert (
                sse_events(response.text, typed_only=True)[-1]["type"]
                == "message_content"
            )
            assert [
                (content["question"], content["answer"])
                for content in contents_response.json()
            ] == [("こんにちは", "回答")]

        async def test_returns_400_when_user_input_is_missing(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
        ) -> None:
            """userInputの項目がない場合は400になること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form({"messageId": owned_message.id}),
                    headers=owner_headers,
                )

            assert response.status_code == 400

        async def test_sends_empty_user_input_with_image_and_saves_it(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
            message_chat_endpoint: TenantEndpoint,
            engine: AsyncEngine,
        ) -> None:
            """userInputが空文字でも画像添付と一緒にLLMへ送られ、空文字の質問と回答が保存されること(Issue #245)"""
            sent_messages: list[list[ChatMessage]] = []
            with _patched_llm(engine, "画像の説明", sent_messages=sent_messages):
                async with client as c:
                    response = await c.post(
                        "/api/messages/content",
                        files=_content_form(
                            {"messageId": owned_message.id, "userInput": ""},
                            attachment_files=[
                                ("photo.png", b"image-data", "image/png")
                            ],
                        ),
                        headers=owner_headers,
                    )
                    contents_response = await c.post(
                        "/api/messages/contents",
                        json={"messageIds": [owned_message.id]},
                        headers=owner_headers,
                    )

            assert response.status_code == 200
            assert (
                sse_events(response.text, typed_only=True)[-1]["type"]
                == "message_content"
            )
            last_turn = sent_messages[0][-1]
            assert last_turn.role == "user"
            encoded_image = base64.b64encode(b"image-data").decode("ascii")
            assert last_turn.content == [
                {"type": "text", "text": ""},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{encoded_image}"},
                },
            ]
            assert [
                (content["question"], content["answer"])
                for content in contents_response.json()
            ] == [("", "画像の説明")]

        async def test_next_message_chains_to_previous_after_reloading_room(
            self,
            client: AsyncClient,
            session: AsyncSession,
            owner_headers: dict[str, str],
            owned_room: Room,
            owned_message: Message,
            owned_message_content: MessageContent,
            message_assistant: Assistant,
            message_chat_endpoint: TenantEndpoint,
            engine: AsyncEngine,
        ) -> None:
            """送信後に会話を読み直しても末尾が直前のメッセージになり、次の送信の親が直前のメッセージになること(Issue #182)"""
            with _patched_llm(engine, "Bへの回答"):
                async with client as c:
                    create_b = await c.post(
                        "/api/messages",
                        json={
                            "roomId": owned_room.id,
                            "assistantId": message_assistant.id,
                            "parentMessageId": owned_message.id,
                            "messageText": "質問B",
                        },
                        headers=owner_headers,
                    )
                    message_b_id = create_b.json()["id"]
                    send_b = await c.post(
                        "/api/messages/content",
                        files=_content_form(
                            {
                                "assistantId": message_assistant.id,
                                "messageId": message_b_id,
                                "userInput": "質問B",
                            }
                        ),
                        headers=owner_headers,
                    )

                    # ページを開き直したときと同じく、サーバーから会話を読み直す
                    list_response = await c.get(
                        "/api/messages",
                        params={"roomId": owned_room.id},
                        headers=owner_headers,
                    )
                    records = list_response.json()["messages"]
                    contents_response = await c.post(
                        "/api/messages/contents",
                        json={"messageIds": [record["id"] for record in records]},
                        headers=owner_headers,
                    )
                    parent_for_next = _last_visible_message_id(
                        records, contents_response.json()
                    )

                    create_c = await c.post(
                        "/api/messages",
                        json={
                            "roomId": owned_room.id,
                            "assistantId": message_assistant.id,
                            "parentMessageId": parent_for_next,
                            "messageText": "質問C",
                        },
                        headers=owner_headers,
                    )

            assert send_b.status_code == 200
            assert parent_for_next == message_b_id
            message_c = await session.get(Message, create_c.json()["id"])
            assert message_c is not None
            assert message_c.parent_id == message_b_id

        async def test_edit_and_resend_streams_message_content_with_edited_question(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_room: Room,
            owned_message: Message,
            owned_message_content: MessageContent,
            message_assistant: Assistant,
            message_chat_endpoint: TenantEndpoint,
            engine: AsyncEngine,
        ) -> None:
            """編集・再送信で、編集後の質問文を持つmessage_contentが届き、編集前後が同じ親のバージョンになること(Issue #183)"""
            with _patched_llm(engine, "編集後の回答"):
                async with client as c:
                    # 編集対象: 既存メッセージAに続けて送ったメッセージB（親がA）
                    create_original = await c.post(
                        "/api/messages",
                        json={
                            "roomId": owned_room.id,
                            "assistantId": message_assistant.id,
                            "parentMessageId": owned_message.id,
                            "messageText": "編集前の質問",
                        },
                        headers=owner_headers,
                    )
                    original_message_id = create_original.json()["id"]
                    # secuaigent/clientのeditMessageと同じく、編集前(B)と同じ親(A)で新しい
                    # メッセージB'を作成し、編集後の質問文で送信する
                    create_edited = await c.post(
                        "/api/messages",
                        json={
                            "roomId": owned_room.id,
                            "assistantId": message_assistant.id,
                            "parentMessageId": owned_message.id,
                            "messageText": "編集後の質問",
                        },
                        headers=owner_headers,
                    )
                    edited_message_id = create_edited.json()["id"]
                    resend = await c.post(
                        "/api/messages/content",
                        files=_content_form(
                            {
                                "assistantId": message_assistant.id,
                                "messageId": edited_message_id,
                                "userInput": "編集後の質問",
                            }
                        ),
                        headers=owner_headers,
                    )
                    list_response = await c.get(
                        "/api/messages",
                        params={"roomId": owned_room.id},
                        headers=owner_headers,
                    )

            assert create_original.status_code == 200
            assert create_edited.status_code == 200
            assert resend.status_code == 200
            events = sse_events(resend.text, typed_only=True)
            assert [event["type"] for event in events] == [
                "text_delta",
                "message_stop",
                "message_content",
            ]
            edited_content = events[-1]["data"]
            assert edited_content["messageId"] == edited_message_id
            assert edited_content["question"] == "編集後の質問"
            assert edited_content["answer"] == "編集後の回答"
            assert edited_content["status"] == "OK"

            parent_by_id = {
                record["id"]: record["parentId"]
                for record in list_response.json()["messages"]
            }
            # 編集前(B)と編集後(B')が同じ親(A)を持つ兄弟＝バージョン分岐になること
            assert parent_by_id[original_message_id] == owned_message.id
            assert parent_by_id[edited_message_id] == owned_message.id


class TestFindChatEndpoint:
    """AssistantEndpointRepository.find_chat_endpoint のテスト"""

    async def test_resolves_bedrock_chat_endpoint(
        self,
        session: AsyncSession,
        messages_tenant: Tenant,
        message_assistant: Assistant,
        message_bedrock_endpoint: TenantEndpoint,
    ) -> None:
        """Bedrockのチャット用エンドポイントだけを紐づけたアシスタントでも解決できること"""
        result = await AssistantEndpointRepository.find_chat_endpoint(
            message_assistant.id, messages_tenant.id, session
        )

        assert result is not None
        assistant_endpoint, tenant_endpoint = result
        assert tenant_endpoint.id == message_bedrock_endpoint.id
        assert tenant_endpoint.type == EndpointType.BEDROCK_CHAT
        assert assistant_endpoint.model == _BEDROCK_MODEL

    async def test_prefers_azure_when_both_azure_and_bedrock_are_linked(
        self,
        session: AsyncSession,
        messages_tenant: Tenant,
        message_assistant: Assistant,
    ) -> None:
        """Azure OpenAIとBedrockの両方を紐づけた場合、IDの並びによらずAzure OpenAIを従来どおり選ぶこと"""
        # BedrockのIDのほうが辞書順で小さくなるようにし、ID順ではBedrockが選ばれる状況にする
        bedrock_endpoint = TenantEndpoint(
            id="0" * 32,
            tenant_id=messages_tenant.id,
            type=EndpointType.BEDROCK_CHAT,
            endpoint_name="bedrock",
            endpoint="https://bedrock-mantle.ap-northeast-1.api.aws/anthropic",
            api_key="bedrock-api-key",
        )
        azure_endpoint = TenantEndpoint(
            id="f" * 32,
            tenant_id=messages_tenant.id,
            type=EndpointType.AZURE_OPENAI_CHAT,
            endpoint_name="azure",
            endpoint="https://example.openai.azure.com",
            api_key="api-key",
        )
        session.add_all([bedrock_endpoint, azure_endpoint])
        await session.commit()
        session.add_all(
            [
                AssistantEndpoint(
                    assistant_id=message_assistant.id,
                    endpoint_id=bedrock_endpoint.id,
                    tenant_id=messages_tenant.id,
                    model=_BEDROCK_MODEL,
                ),
                AssistantEndpoint(
                    assistant_id=message_assistant.id,
                    endpoint_id=azure_endpoint.id,
                    tenant_id=messages_tenant.id,
                    model="gpt-4o",
                ),
            ]
        )
        await session.commit()

        result = await AssistantEndpointRepository.find_chat_endpoint(
            message_assistant.id, messages_tenant.id, session
        )

        assert result is not None
        assert result[1].id == azure_endpoint.id
        assert result[0].model == "gpt-4o"

    async def test_returns_none_without_chat_endpoint(
        self,
        session: AsyncSession,
        messages_tenant: Tenant,
        message_assistant: Assistant,
    ) -> None:
        """チャット用以外（埋め込み）のエンドポイントしか紐づいていない場合はNoneになること"""
        embedding_endpoint = TenantEndpoint(
            tenant_id=messages_tenant.id,
            type=EndpointType.AZURE_OPENAI_EMBEDDING,
            endpoint_name="embedding",
            endpoint="https://example.openai.azure.com",
            api_key="api-key",
        )
        session.add(embedding_endpoint)
        await session.commit()
        await session.refresh(embedding_endpoint)
        session.add(
            AssistantEndpoint(
                assistant_id=message_assistant.id,
                endpoint_id=embedding_endpoint.id,
                tenant_id=messages_tenant.id,
                model="text-embedding-ada-002",
            )
        )
        await session.commit()

        result = await AssistantEndpointRepository.find_chat_endpoint(
            message_assistant.id, messages_tenant.id, session
        )

        assert result is None


class TestCreateMessageContentWithBedrock:
    """Bedrockのエンドポイントを紐づけたアシスタントへのメッセージ送信のテスト"""

    async def test_streams_with_bedrock_assistant(
        self,
        client: AsyncClient,
        owner_headers: dict[str, str],
        owned_message: Message,
        message_bedrock_endpoint: TenantEndpoint,
        engine: AsyncEngine,
    ) -> None:
        """Bedrockのアシスタントへ送信するとBedrockクライアントで応答し、使用量がBEDROCK_CHATで記録されること"""
        bedrock_calls: list[tuple[Any, ...]] = []

        async def _stream_chunks(
            *args: Any, **kwargs: Any
        ) -> AsyncIterator[ChatStreamChunk]:
            """LLM のストリーミング応答を模したチャンクを返す"""
            bedrock_calls.append(args)
            yield ChatStreamChunk(input_tokens=10)
            yield ChatStreamChunk(text_delta="Bedrockの回答")
            yield ChatStreamChunk(output_tokens=5)

        test_session_maker = async_sessionmaker(engine, expire_on_commit=False)
        with (
            patch(
                "app.services.message_stream.BedrockLlmChatClient.stream_chat",
                side_effect=_stream_chunks,
            ),
            patch(
                "app.services.message_persistence.get_session_maker",
                return_value=test_session_maker,
            ),
        ):
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form(
                        {"messageId": owned_message.id, "userInput": "質問"}
                    ),
                    headers=owner_headers,
                )

        assert response.status_code == 200
        events = sse_events(response.text, typed_only=True)
        assert [event["type"] for event in events] == [
            "text_delta",
            "message_stop",
            "message_content",
        ]
        assert events[2]["data"]["answer"] == "Bedrockの回答"
        assert len(bedrock_calls) == 1
        # モデルID・APIキーはBedrockのエンドポイントのもの、上限はAIモデルの上限であること
        assert bedrock_calls[0][1] == "bedrock-api-key"
        assert bedrock_calls[0][2] == _BEDROCK_MODEL
        assert bedrock_calls[0][5] == _BEDROCK_MAX_TOKENS

        async with test_session_maker() as verify_session:
            usages = (
                (
                    await verify_session.execute(
                        select(TokenUsage).where(
                            TokenUsage.message_id == owned_message.id  # type: ignore[arg-type]
                        )
                    )
                )
                .scalars()
                .all()
            )
        assert [(u.endpoint_type, u.model) for u in usages] == [
            ("BEDROCK_CHAT", _BEDROCK_MODEL)
        ]

    async def test_returns_400_when_tools_specified_with_bedrock(
        self,
        client: AsyncClient,
        owner_headers: dict[str, str],
        owned_message: Message,
        message_bedrock_endpoint: TenantEndpoint,
    ) -> None:
        """Bedrockのアシスタントでtoolsを指定すると、SSEを始めずに400になりLLMを呼ばないこと"""
        with patch(
            "app.services.message_stream.BedrockLlmChatClient.stream_chat"
        ) as mock_stream:
            async with client as c:
                response = await c.post(
                    "/api/messages/content",
                    files=_content_form(
                        {
                            "messageId": owned_message.id,
                            "userInput": "質問",
                            "tools": [{"name": "web_search"}],
                        }
                    ),
                    headers=owner_headers,
                )

        assert response.status_code == 400
        assert "web_search/mcp" in response.json()["message"]
        mock_stream.assert_not_called()
