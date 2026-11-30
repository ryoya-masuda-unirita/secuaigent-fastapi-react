"""unit と integration の両方で使うテストの部品。

マイグレーションの読み込み・実行、SSE の本文の分解、例外ハンドラを登録した検証用アプリを、
テストファイルごとに書き写さずに済むよう、ここにまとめる。
"""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.errors import register_exception_handlers

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_SSE_DATA_PREFIX = "data:"


def load_migration(file_name: str) -> ModuleType:
    """マイグレーションのファイルを、Alembic を通さずモジュールとして読み込む。

    Parameters
    ----------
    file_name : str
        `alembic/versions` 配下のファイル名。

    Returns
    -------
    ModuleType
        読み込んだマイグレーションのモジュール。
    """
    path = MIGRATIONS_DIR / file_name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_migration(connection: sa.Connection, file_name: str, direction: str) -> None:
    """マイグレーションの `upgrade()` か `downgrade()` を、渡した接続で実行する。

    Parameters
    ----------
    connection : sa.Connection
        マイグレーションを実行する DB 接続。
    file_name : str
        `alembic/versions` 配下のファイル名。
    direction : str
        `"upgrade"` か `"downgrade"`。
    """
    migration = load_migration(file_name)
    with Operations.context(MigrationContext.configure(connection)):
        getattr(migration, direction)()


def index_columns(connection: sa.Connection, table: str) -> dict[str, list[str | None]]:
    """表の索引ごとの列名を取り出す。

    Parameters
    ----------
    connection : sa.Connection
        DB 接続。
    table : str
        表の名前。

    Returns
    -------
    dict[str, list[str | None]]
        索引名と、その索引の列名のリスト。
    """
    inspector = sa.inspect(connection)
    return {
        index["name"]: list(index["column_names"])
        for index in inspector.get_indexes(table)
        if index["name"] is not None
    }


def sse_events(body: str, *, typed_only: bool = False) -> list[dict[str, Any]]:
    """SSE の本文の `data:` 行を JSON として取り出す。

    Parameters
    ----------
    body : str
        SSE のレスポンス本文。
    typed_only : bool
        True なら `type` を持つイベントだけを返す（チャットの差分のような、種類のない
        データ行を除く）。

    Returns
    -------
    list[dict[str, Any]]
        送られた順のイベント。
    """
    events: list[dict[str, Any]] = []
    for line in body.splitlines():
        if not line.startswith(_SSE_DATA_PREFIX):
            continue
        event = json.loads(line[len(_SSE_DATA_PREFIX) :].strip())
        if typed_only and "type" not in event:
            continue
        events.append(event)
    return events


def create_exception_test_app() -> FastAPI:
    """アプリと同じ例外ハンドラを登録した、空の検証用アプリを作る。

    Returns
    -------
    FastAPI
        ルートを持たない検証用アプリ。呼び出し元がルートを足す。
    """
    test_app = FastAPI()
    register_exception_handlers(test_app)
    return test_app


def asgi_client(app: FastAPI) -> AsyncClient:
    """アプリにネットワークを通さず接続する HTTP クライアントを作る。

    Parameters
    ----------
    app : FastAPI
        接続先のアプリ。

    Returns
    -------
    AsyncClient
        `http://test` をベース URL にしたクライアント。
    """
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
