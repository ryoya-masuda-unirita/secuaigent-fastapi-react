"""エミュレーターのアプリの組み立て。

| フォルダ | 役割 |
|---|---|
| `servicerun/` | Waha! の servicerun API（server-local が呼ぶ） |
| `admin/` | 管理用 API（ワークフローエディターの画面が呼ぶ） |
| `workflows/` | ワークフローの定義・保存・移行・実行 |
| `nodes/` | 個別ノードの設定・入出力・処理 |
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

from embedding_adapter.domain import VectorDBConfig
from fastapi import Depends, FastAPI
from generative_ai_adapter.core_mappers import ChatRuntimeFactory
from generative_ai_core.media import shutdown_tika
from generative_ai_core.retrieval.runtime import CoreRetrievalRuntime

from waha_emulator.admin import router as admin
from waha_emulator.admin.auth import require_admin_auth
from waha_emulator.config import Settings, get_settings
from waha_emulator.errors import register_exception_handlers
from waha_emulator.servicerun import router as servicerun
from waha_emulator.servicerun.executions import ExecutionLog
from waha_emulator.servicerun.sessions import SessionStore
from waha_emulator.workflows.context import RuntimeDeps
from waha_emulator.workflows.db_store import DbGraphStore, WorkflowStore
from waha_emulator.workflows.service import StudioService

# httpx（生成AIアダプタが LLM を呼ぶのに使う）は INFO でリクエストの URL を
# ログに出すため抑える
HTTPX_LOG_LEVEL = logging.WARNING
DATABASE_URL_REQUIRED_MESSAGE = (
    "WAHA_STUDIO_DATABASE_URL が必要です（ワークフローは DB だけに保存します。"
    "onprem の compose の secuaigent-onprem-db を使ってください）"
)


def create_app(
    settings: Settings | None = None,
    *,
    store: WorkflowStore | None = None,
    chat_runtime_factory: ChatRuntimeFactory | None = None,
    retrieval_runtime_factory: Callable[[], CoreRetrievalRuntime] | None = None,
    connection_opener: Callable[[VectorDBConfig], Any] | None = None,
) -> FastAPI:
    """アプリを組み立てる。

    テストでは、保存場所（メモリ上の偽物）や、アダプタが使うプロバイダ・ベクトル DB を
    差し替えて使う。

    Parameters
    ----------
    settings : Settings | None
        設定。None なら環境変数から読む。
    store : WorkflowStore | None
        ワークフローの保存場所。None なら設定の DB（WAHA_STUDIO_DATABASE_URL）。
    chat_runtime_factory : ChatRuntimeFactory | None
        core の chat を作る処理（テストでプロバイダを差し替える）。
    retrieval_runtime_factory : Callable[[], CoreRetrievalRuntime] | None
        core の検索を作る処理（テストで DB・プロバイダを差し替える）。
    connection_opener : Callable[[VectorDBConfig], Any] | None
        埋め込みの削除・同期で、ベクトル DB への接続を開く関数（テストで差し替える）。

    Returns
    -------
    FastAPI
        アプリ。

    Raises
    ------
    ValueError
        保存場所も DB の接続先もないとき。
    psycopg.Error
        DB につながらない・表を作れないとき（保存できないまま起動させない）。
    """
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s [%(name)s] %(levelname)s - %(message)s",
    )
    logging.getLogger("httpx").setLevel(HTTPX_LOG_LEVEL)

    if store is None:
        if settings.studio_database_url is None:
            raise ValueError(DATABASE_URL_REQUIRED_MESSAGE)
        store = DbGraphStore(
            settings.studio_database_url,
            settings.studio_db_schema,
            lock_timeout_ms=settings.workflow_db_lock_timeout_ms,
            statement_timeout_ms=settings.workflow_db_statement_timeout_ms,
        )
    deps = RuntimeDeps(
        chat_runtime_factory=chat_runtime_factory,
        retrieval_runtime_factory=retrieval_runtime_factory,
        source_allowed_dir=settings.source_allowed_dir,
    )
    if connection_opener is not None:
        deps = replace(deps, connection_opener=connection_opener)
    studio = StudioService(
        store,
        deps,
        origin=f"エディター（オンプレの DB の {settings.studio_db_schema} スキーマ）",
    )
    studio.load()
    session_store = SessionStore(
        idle_timeout_seconds=settings.session_idle_timeout_seconds
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """終了時に実行中のジョブと、起動した Tika を止める。

        Parameters
        ----------
        app : FastAPI
            アプリ。

        Yields
        ------
        None
            起動中。
        """
        cleanup_task = asyncio.create_task(
            session_store.discard_idle_periodically(),
            name="discard-idle-waha-sessions",
        )
        app.state.session_cleanup_task = cleanup_task
        try:
            yield
        finally:
            cleanup_task.cancel()
            await asyncio.gather(cleanup_task, return_exceptions=True)
            try:
                await session_store.close()
            finally:
                # Tika は同じコンテナの子プロセスとして起動している。止めるのは同期の処理
                # （終了を待つ）なので、イベントループを止めないよう別スレッドで行う
                await asyncio.to_thread(shutdown_tika)

    app = FastAPI(title="secuaigent-waha-emulator", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_store = session_store
    app.state.session_cleanup_task = None
    app.state.studio = studio
    app.state.execution_log = ExecutionLog()
    register_exception_handlers(app)
    app.include_router(servicerun.router)
    admin_dependencies = [Depends(require_admin_auth)]
    app.include_router(admin.router, dependencies=admin_dependencies)
    app.include_router(admin.catalog_router, dependencies=admin_dependencies)
    app.include_router(admin.service_router, dependencies=admin_dependencies)
    return app


def app_factory() -> FastAPI:
    """uvicorn の `--factory` 用。import 時に設定を読まないようにするため関数にする。

    Returns
    -------
    FastAPI
        アプリ。
    """
    return create_app()
