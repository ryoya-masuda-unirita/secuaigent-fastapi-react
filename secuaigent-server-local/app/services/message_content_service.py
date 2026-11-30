import logging
from http import HTTPStatus
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.waha_client import SLOT_OUTPUT, WahaClient
from app.core.errors import BadRequestError, EntityNotFoundError, ResponseStatusError
from app.core.ids import create_unique_id
from app.models import MessageContent, MessageContentFile, MessageContentStatus
from app.repositories import message_content_repository
from app.schemas.message import (
    CreateMessageContentCommand,
    RetrievalAnswer,
    UploadedFile,
    create_message_content_response,
    get_message_contents_response,
)
from app.services.waha_inputs import upload_question_history_and_attachment
from app.services.waha_session import waha_session

logger = logging.getLogger(__name__)

# 添付ファイルの Content-Type が不明な場合の値（type 列は NOT NULL のため）
UNKNOWN_CONTENT_TYPE = "application/octet-stream"
UNKNOWN_FILENAME = ""
# 重複した messageId の 409 の理由（ログ用。応答本文は Spring 既定の形で、理由は出さない）
DUPLICATE_MESSAGE_ID_MESSAGE = (
    "同じメッセージ ID のメッセージ内容がすでに登録されています"
)


def _duplicate_message_id_error(message_id: str) -> ResponseStatusError:
    """重複した messageId を警告ログに出し、409 の例外を作る。

    呼び出し側の要求の誤りのため、スタックは出さず警告 1 行にする。

    Parameters
    ----------
    message_id : str
        重複したメッセージ ID。

    Returns
    -------
    ResponseStatusError
        ステータス 409 の例外。
    """
    logger.warning("%s: messageId=%s", DUPLICATE_MESSAGE_ID_MESSAGE, message_id)
    return ResponseStatusError(HTTPStatus.CONFLICT, DUPLICATE_MESSAGE_ID_MESSAGE)


async def ensure_message_id_available(session: AsyncSession, message_id: str) -> None:
    """新しい質問のメッセージ ID が未登録であることを確かめる。

    メッセージ ID は一意のため、登録済みなら保存できない。移植元は確かめずに登録して
    一意制約違反の 500 になるが、ここでは Waha! を呼ぶ前に 409 で返す（#637）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    message_id : str
        新しく登録するメッセージ ID。

    Raises
    ------
    ResponseStatusError
        同じメッセージ ID のメッセージ内容が登録済みの場合（409）。
    """
    if await message_content_repository.exists_by_message_id(session, message_id):
        raise _duplicate_message_id_error(message_id)


async def add_new_message_content(
    session: AsyncSession, content: MessageContent
) -> None:
    """新しいメッセージ内容をセッションに追加し、DB へ書き出す（コミットはしない）。

    事前の確認のあとに、同じメッセージ ID のリクエストが先に登録した場合（同時送信）は
    一意制約違反になる。そのときは変更を取り消し、メッセージ ID の重複と確かめられれば
    409 にする。別の原因の制約違反は、そのまま伝える。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    content : MessageContent
        登録するメッセージ内容。

    Raises
    ------
    ResponseStatusError
        同じメッセージ ID のメッセージ内容が登録済みの場合（409）。
    IntegrityError
        メッセージ ID の重複以外の制約違反の場合。
    """
    session.add(content)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        if await message_content_repository.exists_by_message_id(
            session, content.message_id
        ):
            # 要求の誤りなので、制約違反の例外（スタック）はつながない
            raise _duplicate_message_id_error(content.message_id) from None
        raise


def validate_target(command: CreateMessageContentCommand) -> None:
    """生成要求に対象（メッセージ ID かメッセージ内容 ID）が指定されているかを検証する。

    新規質問・質問の再生成ではメッセージ ID、回答の再生成ではメッセージ内容 ID を
    指定する。どちらもなければ保存先が決まらないため 400 にする。

    Parameters
    ----------
    command : CreateMessageContentCommand
        メッセージ内容の生成要求。

    Raises
    ------
    BadRequestError
        メッセージ ID とメッセージ内容 ID のどちらも指定されていない場合。
    """
    # 新規質問・質問再生成: messageId のみ / 回答再生成: messageContentId のみ
    if command.message_id is None and command.message_content_id is None:
        raise BadRequestError("対象データが指定されていません")


async def save_attachment_files(
    session: AsyncSession, message_content_id: str, files: list[UploadedFile]
) -> list[MessageContentFile]:
    """質問の添付ファイルをメッセージ内容に紐づけてセッションに追加する。

    ID は既存と重ならないものを採番する。ファイル名・Content-Type が不明な場合は、
    列が NOT NULL のため空文字列・`application/octet-stream` で保存する。
    コミットは呼び出し側で行う。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    message_content_id : str
        紐づけるメッセージ内容 ID。
    files : list[UploadedFile]
        アップロードされた添付ファイル。

    Returns
    -------
    list[MessageContentFile]
        追加した添付ファイルのエンティティ（渡した順）。
    """
    saved: list[MessageContentFile] = []
    for file in files:
        file_id = await create_unique_id(
            lambda candidate: message_content_repository.file_exists_by_id(
                session, candidate
            )
        )
        entity = MessageContentFile(
            id=file_id,
            message_content_id=message_content_id,
            name=file.filename or UNKNOWN_FILENAME,
            type=file.content_type or UNKNOWN_CONTENT_TYPE,
            data=file.data,
        )
        session.add(entity)
        saved.append(entity)
    return saved


async def post_message_content(
    session: AsyncSession, waha: WahaClient, command: CreateMessageContentCommand
) -> dict[str, Any]:
    """移植元 MessageContentService.postMessageContent（content/sync）。

    Waha! のセッションで回答を同期的に生成し、結果をメッセージ内容として保存する。
    メッセージ内容 ID の指定があれば既存のレコードを上書きし（回答の再生成）、
    なければ新しく登録して添付ファイルも保存する。移植元どおり、セッション開始後の
    ジョブ（アップロード・実行・結果取得・出力の取得）の失敗は例外にせず、エラー内容を
    回答にして `ERROR` 状態で保存して返す。一方、セッションの開始と終了の失敗は
    この保護の外にあり、そのまま例外として伝わる（終了の失敗は生成結果を保存する前に
    起きるため、結果も保存されない）。セッションはジョブの成否に関わらず終了する。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    command : CreateMessageContentCommand
        メッセージ内容の生成要求。

    Returns
    -------
    dict[str, Any]
        保存したメッセージ内容のレスポンス（添付ファイルを含む）。

    Raises
    ------
    BadRequestError
        生成の対象が指定されていない場合。
    EntityNotFoundError
        指定したメッセージ内容 ID のレコードがない場合。
    ResponseStatusError
        新しい質問のメッセージ ID が登録済みの場合（409）。Waha! は呼ばない。
    ExternalServiceError
        Waha! のセッションの開始または終了に失敗した場合。
    """
    validate_target(command)
    message_id = command.message_id
    existing: MessageContent | None = None
    if command.message_content_id is not None:
        existing = await message_content_repository.find_by_id(
            session, command.message_content_id
        )
        if existing is None:
            raise EntityNotFoundError("対象データが見つかりません")
        message_id = existing.message_id
    else:
        # 保存できない回答のために Waha! のジョブを走らせないよう、先に確かめる
        await ensure_message_id_available(session, message_id or "")

    answer_text: str | None
    context: str | None = None
    reference_paths: list[str] | None = []
    status = MessageContentStatus.OK

    execution_succeeded = False
    try:
        async with waha_session(waha, "旧チャット") as handle:
            session_id = handle.id
            await upload_question_history_and_attachment(waha, command, session_id)
            await waha.execute(session_id, command.assistant_id or "")
            await waha.get_results(session_id)
            response = await waha.download_file(session_id, SLOT_OUTPUT)
            answer = RetrievalAnswer.from_output_file(response)
            answer_text = answer.answer
            if answer.references:
                context = answer.context_text()
                reference_paths = answer.filepaths
            execution_succeeded = True
    except Exception as e:
        if execution_succeeded:
            # 回答を得たあとのセッション終了の失敗は、回答の失敗として保存せず、そのまま伝える
            raise
        # 移植元どおり、Waha! 側の失敗（完了未確認を含む）は例外にせず ERROR 状態で保存して返す
        logger.warning("Waha job failed: %s", e)
        answer_text = str(e)
        status = MessageContentStatus.ERROR

    if existing is not None:
        existing.status = status.value
        existing.answer = answer_text or ""
        existing.context = context
        existing.set_reference_file_paths(reference_paths)
        existing.touch()
        await session.commit()
        files_by_id = await message_content_repository.find_files_by_content_ids(
            session, [existing.id]
        )
        return create_message_content_response(existing, files_by_id[existing.id])

    content_id = await create_unique_id(
        lambda candidate: message_content_repository.exists_by_id(session, candidate)
    )
    content = MessageContent(
        id=content_id,
        message_id=message_id or "",
        status=status.value,
        question=command.user_input or "",
        answer=answer_text or "",
        context=context,
    )
    content.set_reference_file_paths(reference_paths)
    await add_new_message_content(session, content)
    files = await save_attachment_files(session, content.id, command.attachment_files)
    await session.commit()
    return create_message_content_response(content, files)


async def get_message_contents_by_message_ids(
    session: AsyncSession, message_ids: list[str]
) -> list[dict[str, Any]]:
    """複数のメッセージ ID に対応するメッセージ内容を、添付ファイル付きで取得する。

    添付ファイルは N+1 にならないよう一括で取得して組み合わせる。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    message_ids : list[str]
        メッセージ ID の一覧。

    Returns
    -------
    list[dict[str, Any]]
        メッセージ内容のレスポンスの一覧。対応するレコードがない ID は含まない。
    """
    contents = await message_content_repository.find_by_message_ids(
        session, message_ids
    )
    files_by_id = await message_content_repository.find_files_by_content_ids(
        session, [c.id for c in contents]
    )
    return [get_message_contents_response(c, files_by_id[c.id]) for c in contents]


async def delete_message_content(session: AsyncSession, message_id: str) -> None:
    """メッセージ ID に対応するメッセージ内容と添付ファイルを削除してコミットする。

    対応するレコードがなくてもエラーにしない。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    message_id : str
        メッセージ ID。
    """
    await message_content_repository.delete_by_message_id(session, message_id)
    await session.commit()
