"""Waha! の servicerun API。

パス・パラメータ・応答は server-local の `app/clients/waha_client.py` に合わせる。
"""

import asyncio
import hmac
import logging
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import PlainTextResponse

from waha_emulator.config import Settings
from waha_emulator.errors import EmulatorError
from waha_emulator.servicerun.executions import ExecutionLog
from waha_emulator.servicerun.jobs import start_job
from waha_emulator.servicerun.sessions import INPUT_SLOTS, SessionStore, SlotFile
from waha_emulator.workflows.service import StudioService
from waha_emulator.workflows.service_ids import MatchSource, call_kind

logger = logging.getLogger(__name__)

SERVICE_RUN_PATH = "/WahaServer/servicerun/api"
SESSION_ID_PARAM = "sessionid"
OK_TEXT = "OK"
UPLOAD_FALLBACK_FILENAME = "upload"
UPLOAD_CHUNK_BYTES = 64 * 1024

router = APIRouter(prefix=SERVICE_RUN_PATH, default_response_class=PlainTextResponse)

SessionIdQuery = Annotated[str, Query(alias=SESSION_ID_PARAM)]


async def _read_upload(
    file: UploadFile,
    *,
    max_file_bytes: int,
    session_bytes_without_slot: int,
    max_session_bytes: int,
) -> bytes:
    """Content-Lengthに依存せず、固定チャンクで上限までアップロードを読む。"""
    data = bytearray()
    while chunk := await file.read(UPLOAD_CHUNK_BYTES):
        data.extend(chunk)
        if len(data) > max_file_bytes:
            raise EmulatorError(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"ファイルサイズの上限（{max_file_bytes} bytes）を超えています",
            )
        if session_bytes_without_slot + len(data) > max_session_bytes:
            raise EmulatorError(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"セッションのアップロード合計上限（{max_session_bytes} bytes）を超えています",
            )
    return bytes(data)


def _settings(request: Request) -> Settings:
    """アプリの設定を取り出す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    Settings
        アプリの状態に載せた設定。
    """
    settings: Settings = request.app.state.settings
    return settings


def _store(request: Request) -> SessionStore:
    """セッションの置き場を取り出す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    SessionStore
        アプリの状態に載せたセッションの置き場。
    """
    store: SessionStore = request.app.state.session_store
    return store


def _studio(request: Request) -> StudioService:
    """ワークフローの管理（サービス ID → ワークフロー）を取り出す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    StudioService
        アプリの状態に載せたワークフローの管理。
    """
    studio: StudioService = request.app.state.studio
    return studio


@router.get("/startsession")
async def start_session(
    request: Request, authkey: Annotated[str, Query()]
) -> PlainTextResponse:
    """セッションを開始する。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    authkey : str
        認証キー。

    Returns
    -------
    PlainTextResponse
        新しいセッション ID。

    Raises
    ------
    EmulatorError
        認証キーが正しくないとき（401）。
    """
    expected = _settings(request).authkey
    if not hmac.compare_digest(authkey.encode("utf-8"), expected.encode("utf-8")):
        # 本文・ログに受け取った authkey を出さない
        logger.warning("startsession rejected: invalid authkey")
        raise EmulatorError(HTTPStatus.UNAUTHORIZED, "authkey が正しくありません")
    session = _store(request).create()
    logger.info("Session started: sessionId=%s", session.id)
    return PlainTextResponse(session.id)


@router.get("/endsession")
async def end_session(
    request: Request, session_id: SessionIdQuery
) -> PlainTextResponse:
    """セッションを終了する。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    session_id : str
        セッション ID。

    Returns
    -------
    PlainTextResponse
        `OK`。

    Raises
    ------
    EmulatorError
        セッションがないとき（404）。
    """
    _store(request).end(session_id)
    logger.info("Session ended: sessionId=%s", session_id)
    return PlainTextResponse(OK_TEXT)


@router.post("/upload/{slot}")
async def upload(
    request: Request,
    slot: str,
    session_id: SessionIdQuery,
    file: Annotated[UploadFile, File()],
) -> PlainTextResponse:
    """入力スロットにファイルをアップロードする。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    slot : str
        スロット名。
    session_id : str
        セッション ID。
    file : UploadFile
        アップロードされたファイル。

    Returns
    -------
    PlainTextResponse
        `OK`。

    Raises
    ------
    EmulatorError
        セッションがないとき（404）、入力スロットでないとき（400）。
    """
    session = _store(request).get(session_id)
    if slot not in INPUT_SLOTS:
        raise EmulatorError(
            HTTPStatus.BAD_REQUEST, f"入力スロットではありません: {slot}"
        )
    async with session.upload_lock:
        previous = session.slots.get(slot)
        session_bytes_without_slot = session.uploaded_bytes - (
            len(previous.data) if previous is not None else 0
        )
        settings = _settings(request)
        data = await _read_upload(
            file,
            max_file_bytes=settings.upload_max_file_bytes,
            session_bytes_without_slot=session_bytes_without_slot,
            max_session_bytes=settings.upload_max_session_bytes,
        )
        session.slots[slot] = SlotFile(
            filename=file.filename or UPLOAD_FALLBACK_FILENAME,
            content_type=file.content_type,
            data=data,
        )
    logger.info(
        "File uploaded: sessionId=%s, slot=%s, filename=%s, size=%d",
        session_id,
        slot,
        file.filename,
        len(data),
    )
    return PlainTextResponse(OK_TEXT)


@router.get("/execute/{service_id}")
@router.post("/execute/{service_id}")
async def execute(
    request: Request, service_id: str, session_id: SessionIdQuery
) -> PlainTextResponse:
    """サービス ID のワークフローを実行する。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    service_id : str
        サービス ID。
    session_id : str
        セッション ID。

    Returns
    -------
    PlainTextResponse
        `OK`、または完了待ちの設定なら結果。

    Raises
    ------
    EmulatorError
        セッションがない、ジョブを実行中などのとき。
    """
    return await _execute(request, service_id, session_id)


@router.get("/execute/")
@router.post("/execute/")
async def execute_without_service_id(
    request: Request, session_id: SessionIdQuery
) -> PlainTextResponse:
    """サービス ID が空の execute を受ける。

    server-local はアシスタント ID・サービス名が未指定だと空文字列で呼ぶ
    （`/execute/`）。パスの引数には空文字列がマッチしないため、別に受ける。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    session_id : str
        セッション ID。

    Returns
    -------
    PlainTextResponse
        `OK`、または完了待ちの設定なら結果。

    Raises
    ------
    EmulatorError
        セッションがない、ジョブを実行中などのとき。
    """
    return await _execute(request, "", session_id)


async def _execute(
    request: Request, service_id: str, session_id: str
) -> PlainTextResponse:
    """ワークフローを解決してジョブを開始する。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    service_id : str
        サービス ID（空文字列もありうる）。
    session_id : str
        セッション ID。

    Returns
    -------
    PlainTextResponse
        `OK`、または完了待ちの設定ならジョブの結果。

    Raises
    ------
    EmulatorError
        セッションがない、ジョブを実行中のとき。
    asyncio.CancelledError
        このリクエスト自体がキャンセルされたとき。
    """
    session = _store(request).get(session_id)
    if session.job_running:
        raise EmulatorError(HTTPStatus.CONFLICT, "ジョブを実行中です")
    params = {k: v for k, v in request.query_params.items() if k != SESSION_ID_PARAM}
    kind = call_kind(params, session.slots)
    workflow, resolution = _studio(request).resolve(service_id, kind)
    settings = _settings(request)
    info = resolution.info
    logger.info(
        "Execute: sessionId=%s, serviceId=%s, kind=%s, source=%s, pattern=%s, "
        "workflowId=%s, params=%s",
        session_id,
        service_id,
        kind.value,
        resolution.source.value,
        resolution.pattern,
        info.workflow_id if info else None,
        params,
    )
    if resolution.error is not None:
        # 登録がない・種類が違う。ジョブを失敗にして、/result に理由を出す
        logger.warning(
            "Execute will fail: serviceId=%s, kind=%s, reason=%s",
            service_id,
            kind.value,
            resolution.error,
        )
    elif resolution.source == MatchSource.CATCH_ALL:
        # 受け皿で動くと、サービス ID の打ち間違いに気づきにくいため、知らせる
        logger.warning(
            "Service ID not registered; running the catch-all workflow: "
            "serviceId=%s, workflowId=%s",
            service_id,
            info.workflow_id if info else None,
        )
    execution_log: ExecutionLog = request.app.state.execution_log
    execution_log.record(resolution, kind)
    job = start_job(
        session,
        workflow,
        service_id=service_id,
        params=params,
        stream_allowed_dir=settings.stream_allowed_dir,
    )
    if not settings.execute_wait_for_completion:
        return PlainTextResponse(OK_TEXT)
    try:
        # 呼び出し元が切断して、このリクエストがキャンセルされてもジョブは続ける
        await asyncio.shield(job.task)
    except asyncio.CancelledError:
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            raise
        # endsession でジョブが止められた。失敗（中断）として結果を返す
    return PlainTextResponse(session.result_text())


@router.get("/result")
async def result(request: Request, session_id: SessionIdQuery) -> PlainTextResponse:
    """ジョブの結果を返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    session_id : str
        セッション ID。

    Returns
    -------
    PlainTextResponse
        `RUNNING`・`SUCCESS`・`FAILURE: 理由` のいずれか。

    Raises
    ------
    EmulatorError
        セッションがないとき（404）。
    """
    return PlainTextResponse(_store(request).get(session_id).result_text())


@router.get("/download/{slot}")
async def download(
    request: Request, slot: str, session_id: SessionIdQuery
) -> PlainTextResponse:
    """スロットのファイルをテキストとして返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    slot : str
        スロット名。
    session_id : str
        セッション ID。

    Returns
    -------
    PlainTextResponse
        ファイルの内容（UTF-8 として復号）。

    Raises
    ------
    EmulatorError
        セッションまたはスロットのファイルがないとき（404）。
    """
    stored = _store(request).get(session_id).slots.get(slot)
    if stored is None:
        raise EmulatorError(
            HTTPStatus.NOT_FOUND, f"スロットにファイルがありません: {slot}"
        )
    return PlainTextResponse(stored.data.decode("utf-8", errors="replace"))
