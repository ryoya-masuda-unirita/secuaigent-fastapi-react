"""メッセージ生成結果の永続化。"""

import logging
from datetime import datetime, timezone
from uuid import UUID
from app.core.config import LlmCreditSettings
from app.core.database import get_session_maker
from app.core.token_usage_credit import (
    embedding_credits as calc_embedding_credits,
    input_credits,
    output_credits,
)
from app.models.ai_model import AIModelEndpointType
from app.models.library import Library
from app.models.message import (
    MessageContent,
    MessageContentStatus,
    MessageFile,
)
from app.models.token_usage import TokenUsage
from app.repositories.library_repository import LibraryRepository
from app.repositories.message_content_repository import MessageContentRepository
from app.repositories.room_repository import RoomRepository
from app.schemas.attachment import AttachmentFile
from app.schemas.message import (
    MessageContentAttachmentFileResponse,
    MessageContentResponse,
)

logger = logging.getLogger(__name__)


async def _persist_message_content(
    *,
    tenant_id: str,
    message_id: str,
    room_id: str,
    question: str,
    answer: str,
    content_status: MessageContentStatus,
    attachment_files: list[AttachmentFile],
    context: str | None = None,
    reference_paths: list[str] | None = None,
    existing_content_id: str | None = None,
) -> MessageContentResponse:
    """ストリーミング完了後、回答内容を新規セッションで永続化し、ルームの更新日時を進める。

    `existing_content_id`が指定されている場合は、新規作成ではなく既存の
    `MessageContent`を再生成結果で上書きする（`question`は変更しない）。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    message_id : str
        紐づくメッセージID。
    room_id : str
        紐づくルームID(更新日時を進める対象)。
    question : str
        質問本文(再生成時は元の質問文をそのまま渡すこと)。
    answer : str
        回答本文(エラー時は例外メッセージ)。
    content_status : MessageContentStatus
        永続化するステータス(`OK`/`ERROR`)。
    attachment_files : list[AttachmentFile]
        今回のユーザー発話に添付されたファイル一覧。
    context : str | None
        RAG検索で構築したコンテキスト文字列(SAAS_CHATの場合はNone)。
    reference_paths : list[str] | None
        参照ファイルパス一覧(SAAS_CHATの場合は空)。
    existing_content_id : str | None
        再生成対象の既存メッセージ内容ID。新規作成の
        場合はNone。

    Returns
    -------
    MessageContentResponse
        永続化した内容を表す`message_content`イベント用のレスポンス。

    Raises
    ------
    ValueError
        `existing_content_id`指定時、対象がストリーミング中に
        削除される等の稀な競合で見つからない場合。
    """
    reference_paths = reference_paths or []
    file_paths = ",".join(reference_paths) or None
    session_maker = get_session_maker()
    async with session_maker() as new_session:
        if existing_content_id is not None:
            existing = await MessageContentRepository.find_by_id_and_tenant_id(
                existing_content_id, tenant_id, new_session
            )
            if existing is None:
                # ストリーミング開始時点では存在確認済みのため、通常は到達しない
                # （ストリーミング中に対象が削除された等の競合時のみ）。移植元
                # (`persistMessageContent`)も同様にここでは救済せず例外を送出する。
                raise ValueError(
                    f"Message content not found for regeneration: {existing_content_id}"
                )
            content = await MessageContentRepository.update_answer(
                existing,
                status=content_status,
                answer=answer,
                context=context,
                file_paths=file_paths,
                session=new_session,
            )
        else:
            content = await MessageContentRepository.save(
                MessageContent(
                    tenant_id=tenant_id,
                    message_id=message_id,
                    status=content_status,
                    question=question,
                    answer=answer,
                    context=context,
                    file_paths=file_paths,
                ),
                new_session,
            )

        saved_files: list[MessageFile] = []
        if attachment_files:
            # ここで例外を握り潰さず伝播させると、呼び出し元(event_streamの
            # finally節)でトークン使用量の永続化・message_contentイベント送出まで
            # 巻き込んで失敗してしまう(既にAzureへの課金が発生済みのトークンの
            # 記録が失われる)。添付ファイルの保存失敗は本体の回答永続化とは
            # 独立した問題として扱い、ログに残したうえで後続処理を継続する。
            try:
                saved_files = await MessageContentRepository.save_attachment_files(
                    [
                        MessageFile(
                            tenant_id=tenant_id,
                            name=file.name,
                            type=file.type,
                            data=file.data,
                            message_id=content.id,
                        )
                        for file in attachment_files
                    ],
                    new_session,
                )
            except Exception:
                logger.exception("添付ファイルの永続化に失敗しました")
                await new_session.rollback()

        room = await RoomRepository.find_by_id_and_tenant_id(
            room_id, tenant_id, new_session
        )
        if room is not None:
            room.updated_at = datetime.now(timezone.utc)
            new_session.add(room)
            await new_session.commit()

        return MessageContentResponse(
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
                for file in saved_files
            ],
            referencePaths=reference_paths,
            isRated=False,
        )


async def _persist_library(
    *,
    tenant_id: str,
    message_id: str,
    user_id: UUID,
    title: str,
    content: str,
) -> None:
    """生成したライブラリを新規セッションで永続化する（移植元`persistLibrary`相当）。

    `llm_chat_service.LlmChatService._persist_library`と同等のロジックだが、
    「serviceが別serviceを呼ばない」規約により複製している。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    message_id : str
        紐づくメッセージID。
    user_id : UUID
        生成したユーザーのID。
    title : str
        確定したタイトル(255文字以内に切り詰め済み)。
    content : str
        確定した本文(md)。
    """
    session_maker = get_session_maker()
    async with session_maker() as new_session:
        await LibraryRepository.create_with_content(
            Library(
                tenant_id=tenant_id,
                message_id=message_id,
                user_id=user_id,
                title=title,
            ),
            content,
            new_session,
        )


async def _persist_token_usage(
    *,
    tenant_id: str,
    user_id: UUID,
    room_id: str | None,
    message_id: str | None,
    model_name: str,
    endpoint_type: AIModelEndpointType,
    token_weight: float,
    input_tokens: int,
    output_tokens: int,
    credit_settings: LlmCreditSettings,
    embedding_tokens: int = 0,
    embedding_token_weight: float = 1.0,
) -> None:
    """メッセージ送信のトークン使用量を新規セッションで永続化する。

    `llm_chat_service.LlmChatService._persist_token_usage`と同等のロジックだが、
    「serviceが別serviceを呼ばない」規約により複製している。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    user_id : UUID
        呼び出したユーザーのID。
    room_id : str | None
        紐づくルームID。
    message_id : str | None
        紐づくメッセージID。
    model_name : str
        呼び出したAIモデル名。
    endpoint_type : AIModelEndpointType
        実際に呼び出したプロバイダのエンドポイント種別。
    token_weight : float
        呼び出したAIモデルの重み係数。
    input_tokens : int
        入力トークン数。
    output_tokens : int
        出力トークン数。
    credit_settings : LlmCreditSettings
        クレジット換算設定。
    embedding_tokens : int
        RAG検索用に消費した埋め込みトークン数(SAAS_CHATの場合は0)。
    embedding_token_weight : float
        埋め込みモデルの重み係数。
    """
    if input_tokens <= 0 and output_tokens <= 0 and embedding_tokens <= 0:
        return

    token_usage = TokenUsage(
        tenant_id=tenant_id,
        user_id=user_id,
        room_id=room_id,
        message_id=message_id,
        endpoint_type=endpoint_type.value,
        model=model_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        input_credits=input_credits(
            input_tokens,
            credit_settings.tokens_per_credit,
            credit_settings.input_credit_weight,
            token_weight,
        ),
        output_credits=output_credits(
            output_tokens, credit_settings.tokens_per_credit, token_weight
        ),
        embedding_tokens=embedding_tokens,
        embedding_credits=calc_embedding_credits(
            embedding_tokens,
            credit_settings.tokens_per_credit,
            embedding_token_weight,
        ),
    )
    session_maker = get_session_maker()
    async with session_maker() as new_session:
        new_session.add(token_usage)
        await new_session.commit()
