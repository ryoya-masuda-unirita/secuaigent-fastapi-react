from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.assistant import (
    Assistant,
    AssistantType,
)
from app.models.message import (
    Message,
    MessageContent,
    MessageFeedback,
    MessageRating,
)
from app.models.room import Room
from app.models.tenant import Tenant
from app.models.user import User
from tests.integration.factories import (
    build_user,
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

    class TestDeleteMessage:
        """メッセージ削除のテスト"""

        async def test_delete_message_removes_message(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
        ) -> None:
            """メッセージが削除されること"""
            async with client as c:
                response = await c.delete(
                    f"/api/messages/{owned_message.id}", headers=owner_headers
                )

            assert response.status_code == 204

        async def test_delete_other_users_message_returns_403(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            other_users_message: Message,
        ) -> None:
            """他人のメッセージを削除しようとするとエラーになること"""
            async with client as c:
                response = await c.delete(
                    f"/api/messages/{other_users_message.id}", headers=owner_headers
                )

            assert response.status_code == 403

        async def test_delete_nonexistent_message_succeeds_idempotently(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """存在しないmessageIdを指定しても何もせず成功すること"""
            async with client as c:
                response = await c.delete(
                    "/api/messages/nonexistent", headers=owner_headers
                )

            assert response.status_code == 204

    class TestDeleteMessageByContentId:
        """コンテンツ ID 指定のメッセージ削除のテスト"""

        async def test_delete_by_content_id_removes_message(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message_content: MessageContent,
        ) -> None:
            """メッセージ内容IDを指定してメッセージを削除できること"""
            async with client as c:
                response = await c.delete(
                    f"/api/messages/content/{owned_message_content.id}",
                    headers=owner_headers,
                )

            assert response.status_code == 204

    class TestFeedbackMessage:
        """メッセージへのフィードバックのテスト"""

        async def test_feedback_message_creates_new_feedback(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_message: Message,
        ) -> None:
            """未評価のメッセージにフィードバックを新規作成できること"""
            async with client as c:
                response = await c.post(
                    f"/api/messages/{owned_message.id}/feedback",
                    json={"rating": "GOOD"},
                    headers=owner_headers,
                )

            assert response.status_code == 200
            assert response.json()["rating"] == "GOOD"

        async def test_feedback_message_updates_existing_rating(
            self,
            client: AsyncClient,
            session: AsyncSession,
            messages_tenant: Tenant,
            message_owner_user: User,
            owner_headers: dict[str, str],
            owned_message: Message,
        ) -> None:
            """既存フィードバックのratingが上書きされ新規作成されないこと"""
            existing = MessageFeedback(
                tenant_id=messages_tenant.id,
                user_id=message_owner_user.id,
                message_id=owned_message.id,
                rating=MessageRating.BAD,
            )
            session.add(existing)
            await session.commit()
            await session.refresh(existing)

            async with client as c:
                response = await c.post(
                    f"/api/messages/{owned_message.id}/feedback",
                    json={"rating": "GOOD"},
                    headers=owner_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert body["id"] == existing.id
            assert body["rating"] == "GOOD"

        async def test_feedback_other_users_message_returns_403(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            other_users_message: Message,
        ) -> None:
            """他人のメッセージにフィードバックしようとするとエラーになること"""
            async with client as c:
                response = await c.post(
                    f"/api/messages/{other_users_message.id}/feedback",
                    json={"rating": "GOOD"},
                    headers=owner_headers,
                )

            assert response.status_code == 403

    class TestTenantIsolation:
        """テナント分離のテスト"""

        async def test_get_messages_on_other_tenant_room_returns_404(
            self,
            client: AsyncClient,
            session: AsyncSession,
            other_tenant: Tenant,
            owner_headers: dict[str, str],
        ) -> None:
            """別テナントのルームIDを指定した操作が404になること"""
            other_tenant_user = build_user(
                other_tenant.id, "other-tenant-owner", "Other Tenant Owner"
            )
            session.add(other_tenant_user)
            await session.commit()
            await session.refresh(other_tenant_user)

            other_tenant_assistant = Assistant(
                tenant_id=other_tenant.id,
                type=AssistantType.SAAS_CHAT,
                name="Other Tenant Assistant",
                include_history=False,
            )
            session.add(other_tenant_assistant)
            await session.commit()
            await session.refresh(other_tenant_assistant)

            other_tenant_room = Room(
                tenant_id=other_tenant.id,
                name="Other Tenant Room",
                default_assistant_id=other_tenant_assistant.id,
                user_id=other_tenant_user.id,
            )
            session.add(other_tenant_room)
            await session.commit()
            await session.refresh(other_tenant_room)

            async with client as c:
                response = await c.get(
                    "/api/messages",
                    params={"roomId": other_tenant_room.id},
                    headers=owner_headers,
                )

            assert response.status_code == 404
