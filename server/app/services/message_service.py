import json
import logging
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.attachment_media import build_user_content
from app.core.credit_quota import enforce_within_quota
from app.core.llm_client import (
    ChatMessage,
)
from app.core.room_access import (
    can_view_room,
    require_owned_room,
    require_viewable_room,
)
from app.models.assistant import AssistantType
from app.models.message import (
    Message,
    MessageFeedback,
)
from app.models.room import Room
from app.models.tenant_endpoint import EndpointType
from app.models.user import User
from app.repositories.assistant_endpoint_repository import AssistantEndpointRepository
from app.repositories.assistant_repository import AssistantRepository
from app.repositories.group_assistant_repository import GroupAssistantRepository
from app.repositories.message_content_repository import MessageContentRepository
from app.repositories.message_feedback_repository import MessageFeedbackRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.room_repository import RoomRepository
from app.schemas.attachment import AttachmentFile
from app.schemas.message import (
    AssistantResponse,
    EndpointResponse,
    GetMessagesResponse,
    MessageContentAttachmentFileResponse,
    MessageContentResponse,
    MessageCreateRequest,
    MessageCreateResponse,
    MessageFeedbackCreateRequest,
    MessageFeedbackResponse,
    MessageItemResponse,
    ToolConfig,
)

from app.services import message_persistence, message_rag, message_stream

logger = logging.getLogger(__name__)

# RAG の質問の埋め込みに使える接続先の種別。Azure OpenAI に加えて、Bedrock（Titan）も使える
_EMBEDDING_ENDPOINT_TYPES = message_rag._EMBEDDING_ENDPOINT_TYPES

# SAAS_RAGのチャット応答クレジット計算に使うtoken_weight。移植元`buildRagContext`が
# 返す`StreamMessageContentContext.tokenWeight`は、SAAS_CHATと異なりAIモデルの
# token_weightを使わず固定値1.0のため、その挙動をそのまま踏襲する。
RAG_CHAT_TOKEN_WEIGHT = message_stream.RAG_CHAT_TOKEN_WEIGHT


# メッセージ内容の永続化に失敗した場合にerrorイベントで返す文言
# （移植元`sendSseError`で例外メッセージがない場合の既定文言と同じ）。
_PERSIST_ERROR_MESSAGE = message_stream._PERSIST_ERROR_MESSAGE


def _apply_attachment_files(
    messages: list[ChatMessage], files: list[AttachmentFile]
) -> list[ChatMessage]:
    """末尾から見て最後の"user"ロール発話に添付ファイルを付与する。

    `llm_chat_service.LlmChatService._apply_attachment_files`と同等のロジックだが、
    「serviceが別serviceを呼ばない」規約により複製している。移植元Java版はターンごとに
    ファイル名で紐付けるが、本ポートでは複雑さ低減のため`attachmentFiles`は常に最後の
    ユーザー発話（今回のユーザー入力）に一括で適用する（`docs/issue-97/01_要件定義.md`参照）。

    Parameters
    ----------
    messages : list[ChatMessage]
        会話履歴（`apply_additional_prompt`適用後を想定）。
    files : list[AttachmentFile]
        添付ファイル一覧。

    Returns
    -------
    list[ChatMessage]
        添付ファイル適用後の会話履歴。`files`が空、またはuser発話が存在しない場合は
        そのまま返す。
    """
    if not files:
        return messages
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].role.lower() == "user":
            updated = list(messages)
            content = messages[index].content
            # additionalPrompt適用直後はcontentが常にstrであることを前提とする
            # (このメソッドはapply_additional_promptの直後にのみ呼ばれる)。
            assert isinstance(content, str)
            updated[index] = ChatMessage(
                role=messages[index].role,
                content=build_user_content(content, files),
            )
            return updated
    return messages


def _serialize_tools(tools: list[ToolConfig] | None) -> str | None:
    """toolsをJSON文字列に変換する。

    authorization/headersは秘密情報のため含めない（ToolConfig側でexclude指定済み）。

    Parameters
    ----------
    tools : list[ToolConfig] | None
        チャット送信時に指定されたツール設定一覧。

    Returns
    -------
    str | None
        JSON文字列。toolsが空またはNoneの場合はNone。
    """
    if not tools:
        return None
    return json.dumps([tool.model_dump(exclude_none=True) for tool in tools])


def _deserialize_tools(tools_json: str | None) -> list[ToolConfig] | None:
    """toolsのJSON文字列をToolConfigのリストへ変換する。

    Parameters
    ----------
    tools_json : str | None
        `_serialize_tools`で保存したJSON文字列。

    Returns
    -------
    list[ToolConfig] | None
        ToolConfigのリスト。tools_jsonが空またはNoneの場合はNone。
    """
    if not tools_json:
        return None
    return [ToolConfig(**item) for item in json.loads(tools_json)]


def _split_reference_paths(file_paths: str | None) -> list[str]:
    """参照ファイルパスのカンマ区切り文字列をリストへ変換する。

    Parameters
    ----------
    file_paths : str | None
        カンマ区切りの参照ファイルパス文字列。

    Returns
    -------
    list[str]
        参照ファイルパスのリスト。file_pathsが空またはNoneの場合は空リスト。
    """
    if not file_paths:
        return []
    return [path.strip() for path in file_paths.split(",")]


class MessageService:
    """メッセージの作成・取得・評価と、メッセージ内容の生成の業務ロジック。"""

    @staticmethod
    async def _resolve_room(
        tenant_id: str,
        current_user: User,
        req: MessageCreateRequest,
        session: AsyncSession,
    ) -> Room:
        """roomId未指定なら新規ルームを作成し、指定時は所有ルームを解決する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        req : MessageCreateRequest
            メッセージ作成リクエスト。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        Room
            紐づくルーム。

        Raises
        ------
        HTTPException
            roomId指定時、ルームが存在しない場合は404、所有者でない場合は403。
        """
        if req.roomId is None:
            room = Room(
                tenant_id=tenant_id,
                name=(req.messageText or "")[:255] or None,
                default_assistant_id=req.assistantId,
                user_id=current_user.id,
            )
            session.add(room)
            # 後続のMessage挿入がroom_idの複合外部キーを参照できるよう、ここで確定させる。
            await session.flush()
            return room

        return await require_owned_room(tenant_id, current_user, req.roomId, session)

    @staticmethod
    async def _require_assistant_available(
        tenant_id: str,
        current_user: User,
        assistant_id: str,
        session: AsyncSession,
    ) -> None:
        """アシスタントがログインユーザーの所属Groupで使えなければ403にする。

        アシスタント一覧は所属Groupで絞り込むため、一覧に出ないアシスタントでの
        メッセージ作成・回答生成を拒否して、一覧と食い違わないようにする。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        assistant_id : str
            確認するアシスタントID（テナントに存在することは確認済み）。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            使えないアシスタントの場合は403。
        """
        if not await GroupAssistantRepository.exists_available_to_user(
            assistant_id, current_user.id, tenant_id, session
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Access Denied"
            )

    @staticmethod
    async def create_message(
        tenant_id: str,
        current_user: User,
        req: MessageCreateRequest,
        session: AsyncSession,
    ) -> MessageCreateResponse:
        """メッセージ（質問スレッド）を作成する。roomId未指定なら新規ルームも作成する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        req : MessageCreateRequest
            メッセージ作成リクエスト。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        MessageCreateResponse
            作成したメッセージのID。

        Raises
        ------
        HTTPException
            アシスタントIDが不正な場合は400、所属Groupで使えないアシスタントの場合は403、
            roomId指定時にルームが存在しない場合は404、所有者でない場合は403、
            当月のクレジット利用量が上限に達している場合は429。
        """
        # 移植元 MessageService.createMessage と同じく、アシスタントやルームの検証より先に
        # 上限を判定し、上限到達中はルームもメッセージも作らない
        await enforce_within_quota(tenant_id, session)
        assistant = await AssistantRepository.find_by_id_and_tenant_id(
            req.assistantId, tenant_id, session
        )
        if assistant is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid assistant id"
            )
        await MessageService._require_assistant_available(
            tenant_id, current_user, assistant.id, session
        )

        room = await MessageService._resolve_room(tenant_id, current_user, req, session)

        parent_id = None
        if req.parentMessageId:
            parent_exists = await MessageRepository.exists_by_tenant_id_and_id(
                tenant_id, req.parentMessageId, session
            )
            parent_id = req.parentMessageId if parent_exists else None

        message = Message(
            tenant_id=tenant_id,
            room_id=room.id,
            assistant_id=req.assistantId,
            parent_id=parent_id,
            tools=_serialize_tools(req.tools),
            prompt_template_content=req.promptTemplateContent,
            is_create_library=bool(req.isCreateLibrary),
        )
        session.add(message)

        room.updated_at = datetime.now(timezone.utc)
        session.add(room)

        await session.commit()
        await session.refresh(message)
        return MessageCreateResponse(id=message.id)

    @staticmethod
    async def get_messages_and_assistants(
        tenant_id: str, current_user: User, room_id: str, session: AsyncSession
    ) -> GetMessagesResponse:
        """指定ルームのメッセージ一覧と、参照アシスタント一覧を取得する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        room_id : str
            対象ルームID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        GetMessagesResponse
            メッセージ一覧と参照アシスタント一覧。

        Raises
        ------
        HTTPException
            ルームが存在しない場合は404、閲覧権限がない場合は403。
        """
        await require_viewable_room(tenant_id, current_user, room_id, session)

        rows = await MessageRepository.find_by_tenant_id_and_room_id_with_feedback(
            tenant_id, room_id, session
        )

        assistant_ids = sorted({m.assistant_id for m, _ in rows if m.assistant_id})
        assistants = await AssistantRepository.find_by_ids_and_tenant_id(
            assistant_ids, tenant_id, session
        )
        endpoints_map = await AssistantEndpointRepository.find_tenant_endpoints_grouped_by_assistant_id(
            assistant_ids, tenant_id, session
        )

        models = await AssistantEndpointRepository.find_models_by_assistant_id(
            assistant_ids, tenant_id, session
        )

        assistant_responses = [
            AssistantResponse(
                id=assistant.id,
                type=assistant.type.value,
                includeHistory=assistant.include_history,
                model=models.get(assistant.id),
                endpoints=[
                    EndpointResponse(
                        type=tenant_endpoint.type.value,
                        destination=tenant_endpoint.endpoint,
                        apiKey=(
                            tenant_endpoint.api_key
                            if assistant.type == AssistantType.SECURE
                            and tenant_endpoint.type == EndpointType.LOCAL_SERVER
                            else ""
                        ),
                    )
                    for tenant_endpoint in endpoints_map.get(assistant.id, [])
                ],
            )
            for assistant in assistants
        ]

        message_responses = [
            MessageItemResponse(
                id=message.id,
                roomId=message.room_id,
                assistantId=message.assistant_id,
                parentId=message.parent_id,
                isRated=feedback is not None,
                tools=_deserialize_tools(message.tools),
                promptTemplateContent=message.prompt_template_content,
                isCreateLibrary=message.is_create_library,
                rating=feedback.rating if feedback else None,
            )
            for message, feedback in rows
        ]

        return GetMessagesResponse(
            assistants=assistant_responses, messages=message_responses
        )

    @staticmethod
    async def get_message_contents(
        tenant_id: str,
        current_user: User,
        message_ids: list[str],
        session: AsyncSession,
    ) -> list[MessageContentResponse]:
        """メッセージID群に対応するメッセージ内容一覧を取得する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        message_ids : list[str]
            取得対象のメッセージID一覧。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        list[MessageContentResponse]
            メッセージ内容一覧。該当するメッセージ内容が存在しない場合は空リスト。

        Raises
        ------
        HTTPException
            対象メッセージが属するルームが存在しない場合は404、
            閲覧権限がない場合は403。
        """
        contents = await MessageContentRepository.find_by_message_id_in(
            message_ids, tenant_id, session
        )
        if not contents:
            return []

        referenced_message_ids = sorted({content.message_id for content in contents})
        messages = await MessageRepository.find_by_tenant_id_and_ids(
            tenant_id, referenced_message_ids, session
        )
        room_ids = sorted({message.room_id for message in messages})
        rooms = await RoomRepository.find_by_ids_and_tenant_id(
            room_ids, tenant_id, session
        )
        rooms_by_id = {room.id: room for room in rooms}
        for room_id in room_ids:
            room = rooms_by_id.get(room_id)
            if room is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Room not found"
                )
            if not await can_view_room(tenant_id, current_user, room, session):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN, detail="Access Denied"
                )

        rated_message_ids = (
            await MessageFeedbackRepository.find_message_ids_with_feedback(
                referenced_message_ids, tenant_id, session
            )
        )
        content_ids = [content.id for content in contents]
        files_map = (
            await MessageContentRepository.find_attachment_files_grouped_by_content_ids(
                content_ids, tenant_id, session
            )
        )

        return [
            MessageContentResponse(
                id=content.id,
                messageId=content.message_id,
                status=content.status,
                question=content.question,
                answer=content.answer,
                context=content.context,
                attachmentFiles=[
                    MessageContentAttachmentFileResponse(
                        name=file.name, type=file.type, data=file.data
                    )
                    for file in files_map.get(content.id, [])
                ],
                referencePaths=_split_reference_paths(content.file_paths),
                isRated=content.message_id in rated_message_ids,
            )
            for content in contents
        ]

    @staticmethod
    async def _delete_message_if_found(
        tenant_id: str,
        current_user: User,
        message: Message | None,
        session: AsyncSession,
    ) -> None:
        """解決済みのメッセージを、所有権チェックのうえ削除する。

        メッセージが見つからない場合は移植元と同様に何もせず成功する（冪等な仕様）。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        message : Message | None
            削除対象のメッセージ（未解決ならNone）。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            メッセージが所属するルームの所有者でない場合は403。
        """
        if message is None:
            return
        await require_owned_room(tenant_id, current_user, message.room_id, session)
        await MessageRepository.delete(message, session)

    @staticmethod
    async def delete_message(
        tenant_id: str, current_user: User, message_id: str, session: AsyncSession
    ) -> None:
        """メッセージを削除する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        message_id : str
            削除対象のメッセージID。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            メッセージが所属するルームの所有者でない場合は403。
        """
        message = await MessageRepository.find_by_tenant_id_and_id(
            tenant_id, message_id, session
        )
        await MessageService._delete_message_if_found(
            tenant_id, current_user, message, session
        )

    @staticmethod
    async def delete_message_by_content_id(
        tenant_id: str,
        current_user: User,
        message_content_id: str,
        session: AsyncSession,
    ) -> None:
        """メッセージ内容IDを指定してメッセージを削除する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        message_content_id : str
            削除対象のメッセージ内容ID。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            メッセージが所属するルームの所有者でない場合は403。
        """
        message = await MessageRepository.find_by_tenant_id_and_content_id(
            tenant_id, message_content_id, session
        )
        await MessageService._delete_message_if_found(
            tenant_id, current_user, message, session
        )

    @staticmethod
    async def feedback_message(
        tenant_id: str,
        current_user: User,
        message_id: str,
        req: MessageFeedbackCreateRequest,
        session: AsyncSession,
    ) -> MessageFeedbackResponse:
        """メッセージへの評価を登録・更新する。既存があれば上書きする。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        message_id : str
            評価対象のメッセージID。
        req : MessageFeedbackCreateRequest
            評価内容（rating）。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        MessageFeedbackResponse
            登録・更新したフィードバック。

        Raises
        ------
        HTTPException
            メッセージが存在しない場合は404、ルームの所有者でない場合は403。
        """
        message = await MessageRepository.find_by_tenant_id_and_id(
            tenant_id, message_id, session
        )
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Message not found"
            )
        await require_owned_room(tenant_id, current_user, message.room_id, session)

        existing = await MessageFeedbackRepository.find_by_tenant_id_and_message_id(
            tenant_id, message_id, session
        )
        if existing is not None:
            existing.rating = req.rating
            feedback = await MessageFeedbackRepository.save(existing, session)
        else:
            feedback = await MessageFeedbackRepository.save(
                MessageFeedback(
                    tenant_id=tenant_id,
                    user_id=current_user.id,
                    message_id=message_id,
                    rating=req.rating,
                ),
                session,
            )

        return MessageFeedbackResponse(
            id=feedback.id,
            tenantId=feedback.tenant_id,
            userId=str(feedback.user_id),
            messageId=feedback.message_id,
            rating=feedback.rating,
            indexId=feedback.index_id,
            createdAt=feedback.created_at,
            updatedAt=feedback.updated_at,
        )

    stream_message_content = staticmethod(message_stream.stream_message_content)

    _build_rag_context = staticmethod(message_rag._build_rag_context)

    _persist_message_content = staticmethod(
        message_persistence._persist_message_content
    )

    _persist_library = staticmethod(message_persistence._persist_library)

    _persist_token_usage = staticmethod(message_persistence._persist_token_usage)
