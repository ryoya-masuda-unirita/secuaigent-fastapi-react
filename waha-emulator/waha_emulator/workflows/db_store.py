"""ノードと線で組んだワークフローを、PostgreSQL に保存する（#644）。

表は 3 つ（スキーマは設定で決める。onprem では `waha`）。

- `workflows`: ワークフロー 1 つに 1 行。定義は jsonb。版（revision）は更新ごとに増える
- `workflow_service_ids`: サービス ID 1 つに 1 行。主キーで、別のワークフローとの重複を DB が弾く
- `workflow_history`: 作成・更新・削除のたびに 1 行足す。ワークフローを消しても残す

ワークフローの保存先は DB だけ（#652）。単体テストは、同じ形（`WorkflowStore`）のメモリ上の
偽物を使う。検証用の道具で量が少ないため、接続は操作ごとに開いて閉じる（プールは持たない）。
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from typing import Any, Protocol

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from waha_emulator.workflows.validation import GRAPH_ID_PATTERN

logger = logging.getLogger(__name__)

FIRST_REVISION = 1
# DB が応答しないとき、保存の API（と、同じロックを待つ処理）が長く止まらないように
CONNECT_TIMEOUT_SECONDS = 5
WORKFLOWS_PRIMARY_KEY = "workflows_pkey"

# {schema} は sql.Identifier で埋める（スキーマ名は設定の検証も通している）
_DDL = (
    "CREATE SCHEMA IF NOT EXISTS {schema}",
    """
    CREATE TABLE IF NOT EXISTS {schema}.workflows (
        id text PRIMARY KEY,
        name text NOT NULL,
        revision integer NOT NULL,
        definition jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {schema}.workflow_service_ids (
        service_id text PRIMARY KEY,
        workflow_id text NOT NULL
            REFERENCES {schema}.workflows (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {schema}.workflow_history (
        history_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        workflow_id text NOT NULL,
        revision integer NOT NULL,
        action text NOT NULL
            CHECK (action IN ('create', 'update', 'delete', 'import')),
        definition jsonb NOT NULL,
        changed_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS workflow_history_workflow_id_idx
        ON {schema}.workflow_history (workflow_id, history_id)
    """,
)


class ChangeAction(StrEnum):
    """変更履歴に残す操作。"""

    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class WorkflowStore(Protocol):
    """ワークフローの保存場所の形（DB と、テストのメモリ上の偽物）。"""

    def exists(self, graph_id: str) -> bool:
        """保存されているかを返す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。

        Returns
        -------
        bool
            保存されていれば True。
        """
        ...

    def load_all(self) -> list[tuple[str, Any]]:
        """保存されているワークフローを、ID の順にすべて読む。

        Returns
        -------
        list[tuple[str, Any]]
            （ワークフローの ID、定義の JSON の値）。
        """
        ...

    def load_one(self, graph_id: str) -> Any | None:
        """指定された定義を再取得する。存在しなければ None。"""
        ...

    def load_one_with_revision(self, graph_id: str) -> tuple[Any, int] | None:
        """指定された定義と現在のrevisionを再取得する。"""
        ...

    def migrate_if_unchanged(
        self, graph_id: str, expected: dict[str, Any], migrated: dict[str, Any]
    ) -> bool:
        """元定義が一致するときだけ、移行結果と履歴を一括保存する。"""
        ...

    def write(
        self,
        graph_id: str,
        data: dict[str, Any],
        expected_revision: int | None = None,
    ) -> int:
        """ワークフローを保存する（なければ作成・あれば更新）。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        data : dict[str, Any]
            保存する定義（検証済み）。
        expected_revision : int | None
            更新時に一致を要求するrevision。Noneは作成または内部の無条件更新。

        Returns
        -------
        int
            保存後のrevision。

        Raises
        ------
        ServiceIdConflictError
            サービス ID が別のワークフローと重なるとき。
        RevisionConflictError
            期待revisionと現在値が一致しないとき。
        """
        ...

    def delete(self, graph_id: str) -> None:
        """ワークフローの保存を消す。なければ何もしない。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        """
        ...


class ServiceIdConflictError(ValueError):
    """サービス ID かワークフローの id が、他と重なっている（DB の一意制約で弾いた）。"""


class StoreDataError(ValueError):
    """定義の値を DB に入れられない（jsonb に入らない文字など）。"""


class RevisionConflictError(ValueError):
    """期待revisionと保存済みrevisionが一致せず、更新できなかった。"""


def _service_ids(data: dict[str, Any]) -> list[str]:
    """定義からサービス ID を取り出す（定義は検証済み）。

    Parameters
    ----------
    data : dict[str, Any]
        定義。

    Returns
    -------
    list[str]
        サービス ID。
    """
    return [str(service_id) for service_id in data.get("serviceIds", [])]


class DbGraphStore:
    """PostgreSQL のスキーマの表に、ワークフローを読み書きする。"""

    def __init__(self, database_url: str, schema: str) -> None:
        """接続先とスキーマを受け取り、表がなければ作る。

        Parameters
        ----------
        database_url : str
            接続先（`postgresql://user:pass@host:port/db`）。ログには出さない。
        schema : str
            表を置くスキーマ（設定で検証済み）。

        Raises
        ------
        psycopg.Error
            DB につながらない・表を作れないとき（保存できないまま動かさない）。
        """
        self._database_url = database_url
        self._schema_name = schema
        self._schema = sql.Identifier(schema)
        self.ensure_schema()

    def __repr__(self) -> str:
        """接続先（パスワードを含む）を出さない表現を返す。

        Returns
        -------
        str
            スキーマ名だけの表現。
        """
        return f"DbGraphStore(schema={self._schema_name})"

    @contextmanager
    def _connect(self) -> Iterator[psycopg.Connection[Any]]:
        """接続を開き、抜けるときに確定して閉じる（例外なら取り消す）。

        Yields
        ------
        psycopg.Connection[Any]
            接続。
        """
        with psycopg.connect(
            self._database_url, connect_timeout=CONNECT_TIMEOUT_SECONDS
        ) as conn:
            yield conn

    def _query(self, template: str) -> sql.Composed:
        """スキーマ名を埋めた SQL を作る。

        Parameters
        ----------
        template : str
            `{schema}` を含む SQL。

        Returns
        -------
        sql.Composed
            スキーマ名を識別子として埋めた SQL。
        """
        return sql.SQL(template).format(schema=self._schema)

    def ensure_schema(self) -> None:
        """スキーマと表がなければ作る（あれば何もしない）。"""
        with self._connect() as conn:
            for statement in _DDL:
                conn.execute(self._query(statement))

    def exists(self, graph_id: str) -> bool:
        """保存されているかを返す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。

        Returns
        -------
        bool
            保存されていれば True。
        """
        with self._connect() as conn:
            row = conn.execute(
                self._query("SELECT 1 FROM {schema}.workflows WHERE id = %s"),
                (graph_id,),
            ).fetchone()
        return row is not None

    def load_all(self) -> list[tuple[str, Any]]:
        """保存されているワークフローを、ID の順にすべて読む。

        Returns
        -------
        list[tuple[str, Any]]
            （ワークフローの ID、定義の JSON の値）。
        """
        with self._connect() as conn:
            rows = conn.execute(
                self._query("SELECT id, definition FROM {schema}.workflows ORDER BY id")
            ).fetchall()
        return [(str(graph_id), definition) for graph_id, definition in rows]

    def load_one(self, graph_id: str) -> Any | None:
        """競合後に、現在の定義を保存先から読み直す。"""
        with self._connect() as conn:
            row = conn.execute(
                self._query("SELECT definition FROM {schema}.workflows WHERE id = %s"),
                (graph_id,),
            ).fetchone()
        return None if row is None else row[0]

    def load_one_with_revision(self, graph_id: str) -> tuple[Any, int] | None:
        """現在の定義とrevisionを一つの読み取りで返す。"""
        with self._connect() as conn:
            row = conn.execute(
                self._query(
                    "SELECT definition, revision FROM {schema}.workflows WHERE id = %s"
                ),
                (graph_id,),
            ).fetchone()
        return None if row is None else (row[0], int(row[1]))

    def migrate_if_unchanged(
        self, graph_id: str, expected: dict[str, Any], migrated: dict[str, Any]
    ) -> bool:
        """元定義と一致する場合だけ、版4と履歴を一つのトランザクションで保存する。"""
        if (
            expected.get("id") != graph_id
            or migrated.get("id") != graph_id
            or expected.get("name") != migrated.get("name")
            or expected.get("serviceIds") != migrated.get("serviceIds")
        ):
            raise ValueError("移行時に id・名前・サービス ID は変更できません")
        with self._connect() as conn:
            row = conn.execute(
                self._query(
                    "UPDATE {schema}.workflows SET revision = revision + 1,"
                    " definition = %s, updated_at = now()"
                    " WHERE id = %s AND definition = %s RETURNING revision"
                ),
                (Jsonb(migrated), graph_id, Jsonb(expected)),
            ).fetchone()
            if row is None:
                return False
            self._add_history(
                conn, graph_id, int(row[0]), ChangeAction.UPDATE, migrated
            )
        return True

    def write(
        self,
        graph_id: str,
        data: dict[str, Any],
        expected_revision: int | None = None,
    ) -> int:
        """ワークフロー・サービス ID・変更履歴を、1 つのトランザクションで書く。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        data : dict[str, Any]
            保存する定義（検証済み）。変更履歴には、なければ作成・あれば更新と残す。
        expected_revision : int | None
            更新時に一致を要求するrevision。Noneは作成または内部の無条件更新。

        Returns
        -------
        int
            保存後のrevision。

        Raises
        ------
        ValueError
            ID が安全な形でないとき。
        ServiceIdConflictError
            サービス ID が別のワークフローと重なるとき、同じ id の作成が競合したとき
            （何も書かない）。
        StoreDataError
            定義の値を DB に入れられないとき（何も書かない）。
        RevisionConflictError
            期待revisionと現在値が一致しないとき（何も書かない）。
        """
        if GRAPH_ID_PATTERN.fullmatch(graph_id) is None:
            raise ValueError(f"ワークフローの id が不正です: {graph_id}")
        name = str(data.get("name", ""))
        try:
            with self._connect() as conn:
                current = None
                if expected_revision is None:
                    current = conn.execute(
                        self._query(
                            "SELECT revision FROM {schema}.workflows"
                            " WHERE id = %s FOR UPDATE"
                        ),
                        (graph_id,),
                    ).fetchone()
                if expected_revision is None and current is None:
                    revision = FIRST_REVISION
                    conn.execute(
                        self._query(
                            "INSERT INTO {schema}.workflows (id, name, revision, definition)"
                            " VALUES (%s, %s, %s, %s)"
                        ),
                        (graph_id, name, revision, Jsonb(data)),
                    )
                    action = ChangeAction.CREATE
                elif expected_revision is None:
                    assert current is not None
                    revision = int(current[0]) + 1
                    conn.execute(
                        self._query(
                            "UPDATE {schema}.workflows SET name = %s, revision = %s,"
                            " definition = %s, updated_at = now() WHERE id = %s"
                        ),
                        (name, revision, Jsonb(data), graph_id),
                    )
                    action = ChangeAction.UPDATE
                else:
                    updated = conn.execute(
                        self._query(
                            "UPDATE {schema}.workflows SET name = %s,"
                            " revision = revision + 1, definition = %s, updated_at = now()"
                            " WHERE id = %s AND revision = %s RETURNING revision"
                        ),
                        (name, Jsonb(data), graph_id, expected_revision),
                    ).fetchone()
                    if updated is None:
                        raise RevisionConflictError(graph_id)
                    revision = int(updated[0])
                    action = ChangeAction.UPDATE
                conn.execute(
                    self._query(
                        "DELETE FROM {schema}.workflow_service_ids WHERE workflow_id = %s"
                    ),
                    (graph_id,),
                )
                for service_id in _service_ids(data):
                    conn.execute(
                        self._query(
                            "INSERT INTO {schema}.workflow_service_ids"
                            " (service_id, workflow_id) VALUES (%s, %s)"
                        ),
                        (service_id, graph_id),
                    )
                self._add_history(conn, graph_id, revision, action, data)
        except psycopg.errors.UniqueViolation as e:
            if e.diag.constraint_name == WORKFLOWS_PRIMARY_KEY:
                raise ServiceIdConflictError(
                    f"id「{graph_id}」は、すでにあります"
                ) from e
            raise ServiceIdConflictError(
                f"サービス ID {_service_ids(data)} のどれかを、別のワークフローが使っています"
            ) from e
        except psycopg.DataError as e:
            raise StoreDataError(f"定義を DB に保存できません: {e.sqlstate}") from e
        return revision

    def delete(self, graph_id: str) -> None:
        """変更履歴を残してから、ワークフローを消す（サービス ID も消える）。

        なければ何もしない。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        """
        with self._connect() as conn:
            current = conn.execute(
                self._query(
                    "SELECT revision, definition FROM {schema}.workflows"
                    " WHERE id = %s FOR UPDATE"
                ),
                (graph_id,),
            ).fetchone()
            if current is None:
                return
            revision, definition = current
            self._add_history(
                conn, graph_id, int(revision), ChangeAction.DELETE, definition
            )
            conn.execute(
                self._query("DELETE FROM {schema}.workflows WHERE id = %s"),
                (graph_id,),
            )

    def _add_history(
        self,
        conn: psycopg.Connection[Any],
        graph_id: str,
        revision: int,
        action: ChangeAction,
        definition: Any,
    ) -> None:
        """変更履歴を 1 行足す。

        Parameters
        ----------
        conn : psycopg.Connection[Any]
            トランザクション中の接続。
        graph_id : str
            ワークフローの ID。
        revision : int
            その時点の版。
        action : ChangeAction
            操作。
        definition : Any
            その時点の定義。
        """
        conn.execute(
            self._query(
                "INSERT INTO {schema}.workflow_history"
                " (workflow_id, revision, action, definition) VALUES (%s, %s, %s, %s)"
            ),
            (graph_id, revision, action.value, Jsonb(definition)),
        )
