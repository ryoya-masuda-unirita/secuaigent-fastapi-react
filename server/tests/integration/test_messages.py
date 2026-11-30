from datetime import UTC, datetime, timedelta
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col
from app.core.credit_quota import CREDIT_QUOTA_EXCEEDED_MESSAGE
from app.models.assistant import (
    Assistant,
)
from app.models.message import (
    Message,
    MessageContent,
    MessageContentStatus,
)
from app.models.room import Room
from app.models.share import Share
from app.models.tenant import Tenant
from app.models.tenant_endpoint import TenantEndpoint
from tests.integration.factories import (
    exceed_credit_quota,
)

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

    class TestCreateMessage:
        """メッセージ作成のテスト"""

        async def test_create_message_without_room_id_creates_new_room(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            message_assistant: Assistant,
        ) -> None:
            """roomId未指定でメッセージを作成すると新規ルームも作成されること"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "assistantId": message_assistant.id,
                        "messageText": "こんにちは",
                    },
                    headers=owner_headers,
                )

            assert response.status_code == 200
            assert "id" in response.json()

        async def test_create_message_with_existing_room_id(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_room: Room,
            message_assistant: Assistant,
        ) -> None:
            """既存の自分のルームIDを指定してメッセージを作成できること"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={"roomId": owned_room.id, "assistantId": message_assistant.id},
                    headers=owner_headers,
                )

            assert response.status_code == 200

        async def test_create_message_returns_429_when_quota_exceeded(
            self,
            client: AsyncClient,
            session: AsyncSession,
            owner_headers: dict[str, str],
            messages_tenant: Tenant,
            message_assistant: Assistant,
        ) -> None:
            """当月のクレジット上限に達したテナントではルームもメッセージも作らず429になること"""
            await exceed_credit_quota(session, messages_tenant.id)
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "assistantId": message_assistant.id,
                        "messageText": "こんにちは",
                    },
                    headers=owner_headers,
                )

            assert response.status_code == 429
            assert response.json()["message"] == CREDIT_QUOTA_EXCEEDED_MESSAGE
            message_count = await session.scalar(
                select(func.count())
                .select_from(Message)
                .where(col(Message.tenant_id) == messages_tenant.id)
            )
            room_count = await session.scalar(
                select(func.count())
                .select_from(Room)
                .where(col(Room.tenant_id) == messages_tenant.id)
            )
            assert message_count == 0
            assert room_count == 0

        async def test_create_message_with_invalid_assistant_id_returns_400(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """存在しないアシスタントIDを指定すると400エラーになること"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={"assistantId": "nonexistent"},
                    headers=owner_headers,
                )

            assert response.status_code == 400

        async def test_create_message_with_unassigned_assistant_returns_403(
            self,
            client: AsyncClient,
            session: AsyncSession,
            owner_headers: dict[str, str],
            unassigned_assistant: Assistant,
        ) -> None:
            """どのチームにも割り当てられていないアシスタントでは403になり、メッセージが作られないこと"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "assistantId": unassigned_assistant.id,
                        "messageText": "こんにちは",
                    },
                    headers=owner_headers,
                )

            assert response.status_code == 403
            count = await session.scalar(select(func.count()).select_from(Message))
            assert count == 0

        async def test_create_message_with_other_group_assistant_returns_403(
            self,
            client: AsyncClient,
            session: AsyncSession,
            owner_headers: dict[str, str],
            other_group_assistant: Assistant,
        ) -> None:
            """他のチームにだけ割り当てられたアシスタントでは403になり、メッセージが作られないこと"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "assistantId": other_group_assistant.id,
                        "messageText": "こんにちは",
                    },
                    headers=owner_headers,
                )

            assert response.status_code == 403
            count = await session.scalar(select(func.count()).select_from(Message))
            assert count == 0

        async def test_create_message_with_multi_group_assistant_returns_200(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            multi_group_assistant: Assistant,
        ) -> None:
            """複数のチームに所属し、そのうち1つに割り当てられていれば作成できること"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "assistantId": multi_group_assistant.id,
                        "messageText": "こんにちは",
                    },
                    headers=owner_headers,
                )

            assert response.status_code == 200

        async def test_create_message_with_other_users_room_returns_403(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            other_users_room: Room,
            message_assistant: Assistant,
        ) -> None:
            """他人が所有するルームIDを指定するとエラーになること"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "roomId": other_users_room.id,
                        "assistantId": message_assistant.id,
                    },
                    headers=owner_headers,
                )

            assert response.status_code == 403

        async def test_create_message_with_shared_group_member_returns_403(
            self,
            client: AsyncClient,
            other_user_headers: dict[str, str],
            owned_room: Room,
            shared_room_share: Share,
            message_assistant: Assistant,
        ) -> None:
            """共有先グループのメンバーは書き込み系（メッセージ送信）を行えず
            403になること（書き込み系は引き続き所有者限定のため）"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "roomId": owned_room.id,
                        "assistantId": message_assistant.id,
                    },
                    headers=other_user_headers,
                )

            assert response.status_code == 403

        async def test_create_message_with_nonexistent_parent_id_sets_null(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_room: Room,
            message_assistant: Assistant,
        ) -> None:
            """存在しない親メッセージIDを指定するとparentIdがnullになること"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "roomId": owned_room.id,
                        "assistantId": message_assistant.id,
                        "parentMessageId": "nonexistent",
                    },
                    headers=owner_headers,
                )
                message_id = response.json()["id"]
                get_response = await c.get(
                    "/api/messages",
                    params={"roomId": owned_room.id},
                    headers=owner_headers,
                )

            created = next(
                m for m in get_response.json()["messages"] if m["id"] == message_id
            )
            assert created["parentId"] is None

        async def test_create_message_persists_tools_and_library_flag(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_room: Room,
            message_assistant: Assistant,
        ) -> None:
            """tools・promptTemplateContent・isCreateLibraryが保存され一覧取得で復元できること"""
            async with client as c:
                response = await c.post(
                    "/api/messages",
                    json={
                        "roomId": owned_room.id,
                        "assistantId": message_assistant.id,
                        "tools": [{"name": "web_search"}],
                        "promptTemplateContent": "テンプレ本文",
                        "isCreateLibrary": True,
                    },
                    headers=owner_headers,
                )
                message_id = response.json()["id"]
                get_response = await c.get(
                    "/api/messages",
                    params={"roomId": owned_room.id},
                    headers=owner_headers,
                )

            created = next(
                m for m in get_response.json()["messages"] if m["id"] == message_id
            )
            assert len(created["tools"]) == 1
            assert created["tools"][0]["name"] == "web_search"
            assert created["promptTemplateContent"] == "テンプレ本文"
            assert created["isCreateLibrary"] is True

    class TestGetMessages:
        """メッセージ一覧取得のテスト"""

        async def test_get_messages_returns_list_and_assistants(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_room: Room,
            owned_message: Message,
            message_assistant: Assistant,
        ) -> None:
            """自分のルームのメッセージ一覧と参照アシスタント一覧が取得できること"""
            async with client as c:
                response = await c.get(
                    "/api/messages",
                    params={"roomId": owned_room.id},
                    headers=owner_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert [m["id"] for m in body["messages"]] == [owned_message.id]
            assert [a["id"] for a in body["assistants"]] == [message_assistant.id]

        async def test_messages_are_ordered_by_content_created_at_ascending(
            self,
            session: AsyncSession,
            client: AsyncClient,
            owner_headers: dict[str, str],
            messages_tenant: Tenant,
            owned_room: Room,
            message_assistant: Assistant,
        ) -> None:
            """内容の作成日時の昇順で返り、内容のないメッセージは末尾、同順位はidの昇順になること"""
            newer_id, older_id, same_a_id, same_b_id, empty_id = (
                "m-order-newer",
                "m-order-older",
                "m-order-same-a",
                "m-order-same-b",
                "m-order-empty",
            )
            base = datetime(2026, 6, 10, 12, 0, tzinfo=UTC)
            # 入れる順（新しい版を先）と、返す順（古い版が先）が逆になるようにする。
            # 同順位の2件は、idの昇順と入れる順が逆になるようにb→aの順で入れる。
            created_at_by_message = [
                (newer_id, base + timedelta(minutes=10)),
                (older_id, base),
                (same_b_id, base + timedelta(minutes=5)),
                (same_a_id, base + timedelta(minutes=5)),
            ]
            for message_id in [newer_id, older_id, same_b_id, same_a_id, empty_id]:
                session.add(
                    Message(
                        id=message_id,
                        tenant_id=messages_tenant.id,
                        room_id=owned_room.id,
                        assistant_id=message_assistant.id,
                    )
                )
            await session.commit()
            for message_id, created_at in created_at_by_message:
                session.add(
                    MessageContent(
                        tenant_id=messages_tenant.id,
                        message_id=message_id,
                        status=MessageContentStatus.OK,
                        question="質問",
                        answer="回答",
                        created_at=created_at,
                    )
                )
            await session.commit()

            async with client as c:
                response = await c.get(
                    "/api/messages",
                    params={"roomId": owned_room.id},
                    headers=owner_headers,
                )

            assert response.status_code == 200
            assert [m["id"] for m in response.json()["messages"]] == [
                older_id,
                same_a_id,
                same_b_id,
                newer_id,
                empty_id,
            ]

        async def test_assistants_include_history_and_model(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_room: Room,
            owned_message: Message,
            message_assistant: Assistant,
            message_chat_endpoint: TenantEndpoint,
        ) -> None:
            """assistants に includeHistory と model（紐づくエンドポイントの model）が入ること（Issue #309）"""
            async with client as c:
                response = await c.get(
                    "/api/messages",
                    params={"roomId": owned_room.id},
                    headers=owner_headers,
                )

            assert response.status_code == 200
            assistant = response.json()["assistants"][0]
            assert assistant["includeHistory"] is False
            assert assistant["model"] == "gpt-4o"
            # 移植元は endpoints[] に model を持たせない（assistant 直下だけ）
            assert all("model" not in e for e in assistant["endpoints"])

        async def test_assistant_model_is_null_without_endpoints(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_room: Room,
            owned_message: Message,
            message_assistant: Assistant,
        ) -> None:
            """エンドポイントが無いアシスタントの model は null になること（キーは出る）"""
            async with client as c:
                response = await c.get(
                    "/api/messages",
                    params={"roomId": owned_room.id},
                    headers=owner_headers,
                )

            assistant = response.json()["assistants"][0]
            assert assistant["model"] is None
            assert assistant["endpoints"] == []

        async def test_get_messages_with_shared_group_member_returns_200(
            self,
            client: AsyncClient,
            other_user_headers: dict[str, str],
            owned_room: Room,
            owned_message: Message,
            shared_room_share: Share,
        ) -> None:
            """共有リンクを持つ共有先グループのメンバーはメッセージ一覧を
            取得できること"""
            async with client as c:
                response = await c.get(
                    "/api/messages",
                    params={"roomId": owned_room.id},
                    headers=other_user_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert [m["id"] for m in body["messages"]] == [owned_message.id]

        async def test_get_messages_with_other_users_room_returns_403(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            other_users_room: Room,
        ) -> None:
            """他人のルームを指定するとエラーになること"""
            async with client as c:
                response = await c.get(
                    "/api/messages",
                    params={"roomId": other_users_room.id},
                    headers=owner_headers,
                )

            assert response.status_code == 403

        async def test_get_messages_with_nonexistent_room_returns_404(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """存在しないルームIDを指定すると404になること"""
            async with client as c:
                response = await c.get(
                    "/api/messages",
                    params={"roomId": "nonexistent"},
                    headers=owner_headers,
                )

            assert response.status_code == 404

    class TestGetMessageContents:
        """メッセージコンテンツ取得のテスト"""

        async def test_get_message_contents_returns_attachment_and_reference_paths(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
            owned_message_content: MessageContent,
        ) -> None:
            """メッセージ内容一覧に添付ファイルと参照パスが含まれること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/contents",
                    json={"messageIds": [owned_message.id]},
                    headers=owner_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert len(body) == 1
            assert body[0]["referencePaths"] == ["path/a.txt", "path/b.txt"]
            assert [f["name"] for f in body[0]["attachmentFiles"]] == ["file.txt"]

        async def test_get_message_contents_with_shared_group_member_returns_200(
            self,
            client: AsyncClient,
            other_user_headers: dict[str, str],
            owned_message: Message,
            owned_message_content: MessageContent,
            shared_room_share: Share,
        ) -> None:
            """共有リンクを持つ共有先グループのメンバーはメッセージ内容一覧を
            取得できること"""
            async with client as c:
                response = await c.post(
                    "/api/messages/contents",
                    json={"messageIds": [owned_message.id]},
                    headers=other_user_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert len(body) == 1

        async def test_get_message_contents_with_other_users_message_returns_403(
            self,
            client: AsyncClient,
            session: AsyncSession,
            messages_tenant: Tenant,
            owner_headers: dict[str, str],
            other_users_message: Message,
        ) -> None:
            """他人のルームに属するメッセージIDが混在するとエラーになること"""
            session.add(
                MessageContent(
                    tenant_id=messages_tenant.id,
                    message_id=other_users_message.id,
                    status=MessageContentStatus.OK,
                    question="質問です",
                    answer="回答です",
                )
            )
            await session.commit()

            async with client as c:
                response = await c.post(
                    "/api/messages/contents",
                    json={"messageIds": [other_users_message.id]},
                    headers=owner_headers,
                )

            assert response.status_code == 403
