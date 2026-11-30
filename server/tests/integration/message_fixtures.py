import inspect
import json
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any
from unittest.mock import patch
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from app.core.llm_client import AzureLlmChatClient, ChatMessage, ChatStreamChunk
from app.models.ai_model import AIModel, AIModelEndpointType
from app.models.assistant import (
    Assistant,
    AssistantEndpoint,
    AssistantType,
    GroupAssistant,
)
from app.models.group import Group, GroupUser
from app.models.message import (
    Message,
    MessageContent,
    MessageContentStatus,
    MessageFile,
)
from app.models.room import Room
from app.models.share import Share, ShareRoom
from app.models.tenant import Tenant
from app.models.tenant_endpoint import EndpointType, TenantEndpoint
from app.models.user import User
from tests.integration.factories import (
    auth_headers,
    create_tenant,
    create_user,
)


@pytest.fixture
async def messages_tenant(session: AsyncSession) -> Tenant:
    """テスト用テナント"""
    return await create_tenant(session, "tenant-messages-test")


@pytest.fixture
async def other_tenant(session: AsyncSession) -> Tenant:
    """別テナント（テナント分離の確認用）"""
    return await create_tenant(session, "tenant-messages-other")


@pytest.fixture
async def message_owner_user(session: AsyncSession, messages_tenant: Tenant) -> User:
    """メッセージを所有するユーザー"""
    return await create_user(
        session, messages_tenant.id, "message-owner", "Message Owner"
    )


@pytest.fixture
async def other_user_same_tenant(
    session: AsyncSession, messages_tenant: Tenant
) -> User:
    """同じテナントの別ユーザー"""
    return await create_user(session, messages_tenant.id, "message-other", "Other User")


async def _add_group(
    session: AsyncSession,
    tenant: Tenant,
    name: str,
    users: list[User],
    assistants: list[Assistant],
) -> Group:
    """グループを作り、ユーザーの所属とアシスタントの割り当てを足す"""
    group = Group(tenant_id=tenant.id, name=name)
    session.add(group)
    await session.commit()
    await session.refresh(group)
    for user in users:
        session.add(
            GroupUser(
                group_id=group.id,
                tenant_id=tenant.id,
                user_id=user.id,
                is_admin=False,
            )
        )
    for assistant in assistants:
        session.add(
            GroupAssistant(
                group_id=group.id, tenant_id=tenant.id, assistant_id=assistant.id
            )
        )
    await session.commit()
    return group


def _assistant(tenant: Tenant, name: str) -> Assistant:
    """メッセージ送信先にするアシスタントを作る（まだ保存しない）"""
    return Assistant(
        tenant_id=tenant.id,
        type=AssistantType.SAAS_CHAT,
        name=name,
        include_history=False,
    )


@pytest.fixture
async def message_assistant(
    session: AsyncSession,
    messages_tenant: Tenant,
    message_owner_user: User,
    other_user_same_tenant: User,
) -> Assistant:
    """メッセージ送信先のアシスタント（所有者・別ユーザーの所属チームに割り当て済み）"""
    assistant = _assistant(messages_tenant, "Message Assistant")
    session.add(assistant)
    await session.commit()
    await session.refresh(assistant)
    await _add_group(
        session,
        messages_tenant,
        "Message Assistant Group",
        [message_owner_user, other_user_same_tenant],
        [assistant],
    )
    return assistant


@pytest.fixture
async def unassigned_assistant(
    session: AsyncSession, messages_tenant: Tenant
) -> Assistant:
    """どのチームにも割り当てられていないアシスタント"""
    assistant = _assistant(messages_tenant, "Unassigned Assistant")
    session.add(assistant)
    await session.commit()
    await session.refresh(assistant)
    return assistant


@pytest.fixture
async def other_group_assistant(
    session: AsyncSession,
    messages_tenant: Tenant,
    other_user_same_tenant: User,
) -> Assistant:
    """所有者が所属しない別のチームにだけ割り当てられたアシスタント"""
    assistant = _assistant(messages_tenant, "Other Group Assistant")
    session.add(assistant)
    await session.commit()
    await session.refresh(assistant)
    await _add_group(
        session,
        messages_tenant,
        "Other Group",
        [other_user_same_tenant],
        [assistant],
    )
    return assistant


@pytest.fixture
async def multi_group_assistant(
    session: AsyncSession, messages_tenant: Tenant, message_owner_user: User
) -> Assistant:
    """所有者が所属する 2 つのチームのうち、片方にだけ割り当てられたアシスタント"""
    assistant = _assistant(messages_tenant, "Multi Group Assistant")
    session.add(assistant)
    await session.commit()
    await session.refresh(assistant)
    await _add_group(
        session, messages_tenant, "Owner Group A", [message_owner_user], []
    )
    await _add_group(
        session, messages_tenant, "Owner Group B", [message_owner_user], [assistant]
    )
    return assistant


@pytest.fixture
async def message_chat_endpoint(
    session: AsyncSession, messages_tenant: Tenant, message_assistant: Assistant
) -> TenantEndpoint:
    """メッセージ送信(SSE)テスト用のAzure OpenAI Chatエンドポイント・AIモデル一式"""
    tenant_endpoint = TenantEndpoint(
        tenant_id=messages_tenant.id,
        type=EndpointType.AZURE_OPENAI_CHAT,
        endpoint_name="azure",
        endpoint="https://example.openai.azure.com",
        api_key="api-key",
    )
    session.add(tenant_endpoint)
    await session.commit()
    await session.refresh(tenant_endpoint)

    session.add(
        AssistantEndpoint(
            assistant_id=message_assistant.id,
            endpoint_id=tenant_endpoint.id,
            tenant_id=messages_tenant.id,
            model="gpt-4o",
        )
    )
    session.add(
        AIModel(
            endpoint_type=AIModelEndpointType.AZURE_OPENAI_CHAT,
            name="gpt-4o",
            max_tokens=4096,
            token_weight=Decimal("1.0"),
        )
    )
    await session.commit()
    return tenant_endpoint


@pytest.fixture
async def owned_room(
    session: AsyncSession,
    messages_tenant: Tenant,
    message_owner_user: User,
    message_assistant: Assistant,
) -> Room:
    """ユーザー自身のルーム"""
    room = Room(
        tenant_id=messages_tenant.id,
        name="Owner Room",
        default_assistant_id=message_assistant.id,
        user_id=message_owner_user.id,
    )
    session.add(room)
    await session.commit()
    await session.refresh(room)
    return room


@pytest.fixture
async def other_users_room(
    session: AsyncSession,
    messages_tenant: Tenant,
    other_user_same_tenant: User,
    message_assistant: Assistant,
) -> Room:
    """別ユーザーのルーム"""
    room = Room(
        tenant_id=messages_tenant.id,
        name="Other User Room",
        default_assistant_id=message_assistant.id,
        user_id=other_user_same_tenant.id,
    )
    session.add(room)
    await session.commit()
    await session.refresh(room)
    return room


@pytest.fixture
async def owned_message(
    session: AsyncSession,
    messages_tenant: Tenant,
    owned_room: Room,
    message_assistant: Assistant,
) -> Message:
    """ユーザー自身のメッセージ"""
    message = Message(
        tenant_id=messages_tenant.id,
        room_id=owned_room.id,
        assistant_id=message_assistant.id,
    )
    session.add(message)
    await session.commit()
    await session.refresh(message)
    return message


@pytest.fixture
async def other_users_message(
    session: AsyncSession,
    messages_tenant: Tenant,
    other_users_room: Room,
    message_assistant: Assistant,
) -> Message:
    """別ユーザーのメッセージ"""
    message = Message(
        tenant_id=messages_tenant.id,
        room_id=other_users_room.id,
        assistant_id=message_assistant.id,
    )
    session.add(message)
    await session.commit()
    await session.refresh(message)
    return message


@pytest.fixture
async def share_target_group(
    session: AsyncSession, messages_tenant: Tenant, other_user_same_tenant: User
) -> Group:
    """other_user_same_tenantが所属する共有先グループ"""
    group = Group(tenant_id=messages_tenant.id, name="Share Target Group")
    session.add(group)
    await session.commit()
    await session.refresh(group)
    session.add(
        GroupUser(
            group_id=group.id,
            tenant_id=messages_tenant.id,
            user_id=other_user_same_tenant.id,
            is_admin=False,
        )
    )
    await session.commit()
    return group


@pytest.fixture
async def shared_room_share(
    session: AsyncSession,
    messages_tenant: Tenant,
    owned_room: Room,
    share_target_group: Group,
) -> Share:
    """owned_roomをshare_target_groupに共有する共有リンク"""
    share = Share(tenant_id=messages_tenant.id, room_id=owned_room.id)
    session.add(share)
    await session.commit()
    await session.refresh(share)
    session.add(
        ShareRoom(
            tenant_id=messages_tenant.id,
            share_id=share.id,
            room_id=owned_room.id,
            group_id=share_target_group.id,
        )
    )
    await session.commit()
    return share


@pytest.fixture
async def owned_message_content(
    session: AsyncSession, messages_tenant: Tenant, owned_message: Message
) -> MessageContent:
    """ユーザー自身のメッセージコンテンツ"""
    content = MessageContent(
        tenant_id=messages_tenant.id,
        message_id=owned_message.id,
        status=MessageContentStatus.OK,
        question="質問です",
        answer="回答です",
        file_paths="path/a.txt, path/b.txt",
    )
    session.add(content)
    await session.commit()
    await session.refresh(content)
    session.add(
        MessageFile(
            tenant_id=messages_tenant.id,
            name="file.txt",
            type="text/plain",
            data=b"hello",
            message_id=content.id,
        )
    )
    await session.commit()
    return content


@pytest.fixture
async def other_users_message_content(
    session: AsyncSession, messages_tenant: Tenant, other_users_message: Message
) -> MessageContent:
    """別ユーザーのメッセージコンテンツ"""
    content = MessageContent(
        tenant_id=messages_tenant.id,
        message_id=other_users_message.id,
        status=MessageContentStatus.OK,
        question="他人の質問です",
        answer="他人の回答です",
    )
    session.add(content)
    await session.commit()
    await session.refresh(content)
    return content


@pytest.fixture
def owner_headers(message_owner_user: User, messages_tenant: Tenant) -> dict[str, str]:
    """メッセージ所有者の認証ヘッダー"""
    return auth_headers(message_owner_user.login_id, messages_tenant.id)


@pytest.fixture
def other_user_headers(
    other_user_same_tenant: User, messages_tenant: Tenant
) -> dict[str, str]:
    """別ユーザーの認証ヘッダー"""
    return auth_headers(other_user_same_tenant.login_id, messages_tenant.id)


def _content_form(
    text_data: dict[str, Any],
    attachment_files: list[tuple[str, bytes, str]] | None = None,
    history_attachment_files: list[tuple[str, bytes, str]] | None = None,
) -> list[tuple[str, tuple[str, str | bytes, str]]]:
    """メッセージ送信APIへ送るmultipartパートを組み立てる。

    移植元クライアント(secuaigent/client)の`buildMessageContentFormData`と同じく、`textData`を
    `application/json`のBlob（ファイル名`blob`）として送る。

    Parameters
    ----------
    text_data : dict[str, Any]
        `textData`パートに入れるリクエスト本体。
    attachment_files : list[tuple[str, bytes, str]] | None
        `attachmentFiles`パート（ファイル名・内容・Content-Type）。
    history_attachment_files : list[tuple[str, bytes, str]] | None
        `historyAttachmentFiles`パート（同上）。

    Returns
    -------
    list[tuple[str, tuple[str, str | bytes, str]]]
        httpxの`files`引数に渡すmultipartパートの一覧。
    """
    parts: list[tuple[str, tuple[str, str | bytes, str]]] = [
        ("textData", ("blob", json.dumps(text_data), "application/json"))
    ]
    for name, data, content_type in attachment_files or []:
        parts.append(("attachmentFiles", (name, data, content_type)))
    for name, data, content_type in history_attachment_files or []:
        parts.append(("historyAttachmentFiles", (name, data, content_type)))
    return parts


@contextmanager
def _patched_llm(
    engine: AsyncEngine,
    answer: str,
    sent_messages: list[list[ChatMessage]] | None = None,
) -> Iterator[None]:
    """LLM呼び出しを固定回答に差し替え、ストリーミング後の永続化先をテスト用DBにする。

    Parameters
    ----------
    engine : AsyncEngine
        テスト用DBエンジン。
    answer : str
        LLMが返す回答テキスト。
    sent_messages : list[list[ChatMessage]] | None
        指定した場合、LLMへ渡された会話履歴を呼び出しごとに追記する。

    Yields
    ------
    Iterator[None]
        差し替えが有効な間の制御を呼び出し元へ渡す。
    """
    # 呼び出し側が会話履歴を位置引数・キーワード引数のどちらで渡しても取り出せるよう、
    # 差し替え前の本物のシグネチャで引数を束縛する。
    stream_chat_signature = inspect.signature(AzureLlmChatClient.stream_chat)

    async def _stream_chunks(
        *args: Any, **kwargs: Any
    ) -> AsyncIterator[ChatStreamChunk]:
        """LLM のストリーミング応答を模したチャンクを返す"""
        if sent_messages is not None:
            bound = stream_chat_signature.bind(*args, **kwargs)
            sent_messages.append(bound.arguments["messages"])
        yield ChatStreamChunk(text_delta=answer)
        yield ChatStreamChunk(input_tokens=10, output_tokens=5)

    # 本番の`get_session_maker`と同じ`async_sessionmaker`を使う（同期版の`sessionmaker`は
    # `AsyncEngine`を受け取る型定義がなく、mypyでエラーになるため）。
    test_session_maker = async_sessionmaker(engine, expire_on_commit=False)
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
        yield


def _last_visible_message_id(
    records: list[dict[str, Any]], contents: list[dict[str, Any]]
) -> str | None:
    """読み直した会話から、移植元クライアント(secuaigent/client)が次の送信の親にするメッセージIDを求める。

    移植元クライアント(secuaigent/client)の`buildVisibleThread`/`getLastActiveRecordId`と同じく、親なしの
    メッセージから各階層の最後の兄弟を辿り、本文があるメッセージのうち最後のものを返す。

    Parameters
    ----------
    records : list[dict[str, Any]]
        メッセージ一覧取得APIの`messages`。
    contents : list[dict[str, Any]]
        メッセージ内容一覧取得APIの結果。

    Returns
    -------
    str | None
        次の送信の親になるメッセージID。本文を持つメッセージがなければNone。
    """
    messages_with_content = {content["messageId"] for content in contents}
    last_visible: str | None = None
    parent_id: str | None = None
    while True:
        siblings = [record for record in records if record["parentId"] == parent_id]
        if not siblings:
            return last_visible
        active = siblings[-1]
        if active["id"] in messages_with_content:
            last_visible = active["id"]
        parent_id = active["id"]


_BEDROCK_MODEL = "anthropic.claude-sonnet-5"


_BEDROCK_MAX_TOKENS = 8192


@pytest.fixture
async def message_bedrock_endpoint(
    session: AsyncSession, messages_tenant: Tenant, message_assistant: Assistant
) -> TenantEndpoint:
    """メッセージ送信(SSE)テスト用のBedrockチャットエンドポイント・AIモデル一式"""
    tenant_endpoint = TenantEndpoint(
        tenant_id=messages_tenant.id,
        type=EndpointType.BEDROCK_CHAT,
        endpoint_name="bedrock",
        endpoint="https://bedrock-mantle.ap-northeast-1.api.aws/anthropic",
        api_key="bedrock-api-key",
    )
    session.add(tenant_endpoint)
    await session.commit()
    await session.refresh(tenant_endpoint)

    session.add(
        AssistantEndpoint(
            assistant_id=message_assistant.id,
            endpoint_id=tenant_endpoint.id,
            tenant_id=messages_tenant.id,
            model=_BEDROCK_MODEL,
        )
    )
    session.add(
        AIModel(
            endpoint_type=AIModelEndpointType.BEDROCK_CHAT,
            name=_BEDROCK_MODEL,
            max_tokens=_BEDROCK_MAX_TOKENS,
            token_weight=Decimal("1.0"),
        )
    )
    await session.commit()
    return tenant_endpoint
