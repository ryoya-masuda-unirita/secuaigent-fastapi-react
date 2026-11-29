from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feedback_learning_operation_guard import (
    FeedbackLearningOperationGuard,
)
from app.models.file import File
from app.models.message import MessageFeedback

CLOSED = "CLOSED"
RETRYABLE = "RETRYABLE"
RUNNING = "RUNNING"
SUCCEEDED = "SUCCEEDED"
UNKNOWN = "UNKNOWN"
CLEANUP_PENDING = "CLEANUP_PENDING"
LEGACY_UNKNOWN = "LEGACY_UNKNOWN"

# テーブル名はモデルから取り、モデルを metadata に登録する（テストの create_all が作るため）
_TABLE = FeedbackLearningOperationGuard.__tablename__
_SELECT = """
    SELECT tenant_id, operation_id, index_id, feedback_id, room_id, state,
      cleanup_storage_url, cleanup_vector_ids, cleanup_vdb_endpoint_id,
      cleanup_vdb_endpoint_url
    FROM feedback_learning_operation_guards
    WHERE tenant_id = :tenant_id AND operation_id = :operation_id
"""
_CLEAR_CLEANUP = """
    cleanup_storage_url = NULL, cleanup_vector_ids = NULL,
    cleanup_vdb_endpoint_id = NULL, cleanup_vdb_endpoint_url = NULL
"""


class OperationStateNotSavedError(RuntimeError):
    """操作の状態を期待どおりに更新できなかったことを表す（移植元の `IllegalStateException`）。"""


@dataclass(frozen=True)
class LearningOperation:
    """追加学習の操作ガードの 1 行（移植元 `FeedbackLearningOperationRegistry.Operation`）。"""

    tenant_id: str
    operation_id: str
    index_id: str | None
    feedback_id: str | None
    room_id: str | None
    state: str
    cleanup_storage_url: str | None
    cleanup_vector_ids: list[str]
    cleanup_vdb_endpoint_id: str | None
    cleanup_vdb_endpoint_url: str | None

    def is_bound_to(
        self, index_id: str | None, feedback_id: str | None, room_id: str | None
    ) -> bool:
        """操作が指定の学習先・対象に結びついているかを返す。

        Parameters
        ----------
        index_id : str | None
            学習先フォルダID。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。

        Returns
        -------
        bool
            学習先・フィードバック・ルームがすべて一致すれば True。
        """
        return (
            self.index_id == index_id
            and self.feedback_id == feedback_id
            and self.room_id == room_id
        )


Cleanup = Callable[[LearningOperation], Awaitable[None]]


class FeedbackLearningOperationGuardRepository:
    """追加学習の操作ガードの DB アクセス（移植元 `FeedbackLearningOperationRegistry`）。

    移植元は状態の更新を学習処理とは別のトランザクション（REQUIRES_NEW）で行う。
    こちらは各メソッドが自分でコミットし、学習処理が失敗しても状態が残るようにする。
    """

    @staticmethod
    async def find(
        tenant_id: str, operation_id: str, session: AsyncSession
    ) -> LearningOperation | None:
        """操作を取得する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        LearningOperation | None
            操作。無ければ None。
        """
        operation = await FeedbackLearningOperationGuardRepository._find_record(
            tenant_id, operation_id, False, session
        )
        # 読み取りでもトランザクションを閉じ、次の更新が古いスナップショットを見ないようにする
        await session.commit()
        return operation

    @staticmethod
    async def claim_for_execution(
        tenant_id: str,
        operation_id: str,
        index_id: str,
        feedback_id: str | None,
        room_id: str | None,
        session: AsyncSession,
    ) -> bool:
        """操作の実行権を取る。新しい操作か、同じ対象の再試行可能な操作なら取れる。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        index_id : str
            学習先フォルダID。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        bool
            実行権を取れたら True。
        """
        # 同時要求でも 1 行の INSERT/UPDATE で判定するため、実行権を取れるのは 1 件だけになる
        result = await session.execute(
            text(
                """
                INSERT INTO feedback_learning_operation_guards AS existing
                  (tenant_id, operation_id, index_id, feedback_id, room_id, state)
                VALUES (:tenant_id, :operation_id, :index_id, :feedback_id, :room_id,
                  :running)
                ON CONFLICT (tenant_id, operation_id) DO UPDATE
                SET state = EXCLUDED.state
                WHERE existing.state = :retryable
                  AND existing.index_id IS NOT DISTINCT FROM EXCLUDED.index_id
                  AND existing.feedback_id IS NOT DISTINCT FROM EXCLUDED.feedback_id
                  AND existing.room_id IS NOT DISTINCT FROM EXCLUDED.room_id
                """
            ),
            {
                "tenant_id": tenant_id,
                "operation_id": operation_id,
                "index_id": index_id,
                "feedback_id": feedback_id,
                "room_id": room_id,
                "running": RUNNING,
                "retryable": RETRYABLE,
            },
        )
        await session.commit()
        return result.rowcount == 1  # type: ignore[attr-defined]

    @staticmethod
    async def save_manifest(
        tenant_id: str, operation_id: str, storage_url: str, session: AsyncSession
    ) -> None:
        """実行中の操作に、失敗したときに消す実体の URL を保存する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        storage_url : str
            保存した実体の URL。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        OperationStateNotSavedError
            実行中の操作が無い場合。
        """
        await FeedbackLearningOperationGuardRepository._update_running(
            tenant_id,
            operation_id,
            "cleanup_storage_url = :storage_url",
            {"storage_url": storage_url},
            "追加学習の補償情報を保存できませんでした。",
            session,
        )

    @staticmethod
    async def mark_cleanup_pending(
        tenant_id: str,
        operation_id: str,
        storage_url: str | None,
        session: AsyncSession,
    ) -> None:
        """実行中の操作を、後片付けが要る状態にする。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        storage_url : str | None
            後片付けで消す実体の URL。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        OperationStateNotSavedError
            実行中の操作が無い場合。
        """
        await FeedbackLearningOperationGuardRepository._update_running(
            tenant_id,
            operation_id,
            "state = :next_state, cleanup_storage_url = :storage_url",
            {"next_state": CLEANUP_PENDING, "storage_url": storage_url},
            "追加学習の補償状態を保存できませんでした。",
            session,
        )

    @staticmethod
    async def mark_unknown(
        tenant_id: str, operation_id: str, session: AsyncSession
    ) -> None:
        """実行中の操作を、結果が分からない状態にする。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        OperationStateNotSavedError
            実行中の操作が無い場合。
        """
        await FeedbackLearningOperationGuardRepository._update_running(
            tenant_id,
            operation_id,
            "state = :next_state",
            {"next_state": UNKNOWN},
            "追加学習の結果不明状態を保存できませんでした。",
            session,
        )

    @staticmethod
    async def save_succeeded_file(
        file: File,
        feedback_id: str | None,
        tenant_id: str,
        operation_id: str,
        session: AsyncSession,
    ) -> File:
        """学習ファイルの記録と操作の成功を、一つのコミットで保存する。

        移植元は `FileService.additionalLearning` の `@Transactional` の中で、ファイルの保存・
        フィードバックの学習先の更新・成功状態の更新を行う。どれかだけが残らないように、
        こちらも一つのトランザクションにまとめる。

        Parameters
        ----------
        file : File
            記録する学習ファイル。
        feedback_id : str | None
            学習先を記録するフィードバックのID。ルームの学習なら None。
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            記録した学習ファイル。

        Raises
        ------
        OperationStateNotSavedError
            実行中の操作が無い場合（何もコミットしない）。
        """
        session.add(file)
        await session.flush()
        if feedback_id is not None:
            await session.execute(
                update(MessageFeedback)
                .where(
                    MessageFeedback.id == feedback_id,  # type: ignore[arg-type]
                    MessageFeedback.tenant_id == tenant_id,  # type: ignore[arg-type]
                )
                .values(index_id=file.index_id)
            )
        result = await session.execute(
            text(
                f"""
                UPDATE feedback_learning_operation_guards SET state = :next_state,
                  {_CLEAR_CLEANUP}
                WHERE tenant_id = :tenant_id AND operation_id = :operation_id
                  AND state = :running
                """
            ),
            {
                "next_state": SUCCEEDED,
                "tenant_id": tenant_id,
                "operation_id": operation_id,
                "running": RUNNING,
            },
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            await session.rollback()
            raise OperationStateNotSavedError(
                "追加学習の成功状態を保存できませんでした。"
            )
        await session.commit()
        await session.refresh(file)
        return file

    @staticmethod
    async def cleanup_and_finish(
        tenant_id: str, operation_id: str, cleanup: Cleanup, session: AsyncSession
    ) -> bool:
        """後片付けが要る操作を押さえて後片付けし、再試行できる状態にする。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        cleanup : Cleanup
            外部データを消す処理。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        bool
            後片付けをしたら True。後片付けが要る状態でなければ False。

        Raises
        ------
        Exception
            後片付けに失敗した場合（状態は変えない）。
        """
        try:
            operation = await FeedbackLearningOperationGuardRepository._find_record(
                tenant_id, operation_id, True, session
            )
            if operation is None or operation.state != CLEANUP_PENDING:
                await session.commit()
                return False
            await cleanup(operation)
            await FeedbackLearningOperationGuardRepository._update_after_cleanup(
                operation, RETRYABLE, session
            )
            await session.commit()
            return True
        except BaseException:
            await session.rollback()
            raise

    @staticmethod
    async def close(
        expected: LearningOperation, cleanup: Cleanup, session: AsyncSession
    ) -> str | None:
        """操作を押さえて、必要なら後片付けし、閉じる。

        Parameters
        ----------
        expected : LearningOperation
            閉じる操作（学習対象の照合に使う）。
        cleanup : Cleanup
            外部データを消す処理。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        str | None
            閉じたら `CLOSED`、閉じられない状態ならその状態。操作が無いか対象が違えば None。

        Raises
        ------
        Exception
            後片付けに失敗した場合（状態は変えない）。
        """
        try:
            operation = await FeedbackLearningOperationGuardRepository._find_record(
                expected.tenant_id, expected.operation_id, True, session
            )
            if operation is None or not operation.is_bound_to(
                expected.index_id, expected.feedback_id, expected.room_id
            ):
                await session.commit()
                return None
            if operation.state == CLEANUP_PENDING:
                await cleanup(operation)
            elif operation.state != RETRYABLE:
                await session.commit()
                return operation.state
            await FeedbackLearningOperationGuardRepository._update_after_cleanup(
                operation, CLOSED, session
            )
            await session.commit()
            return CLOSED
        except BaseException:
            await session.rollback()
            raise

    @staticmethod
    async def _find_record(
        tenant_id: str, operation_id: str, lock: bool, session: AsyncSession
    ) -> LearningOperation | None:
        """操作の行を読む。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        lock : bool
            True なら行ロック（`FOR UPDATE`）を取る。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        LearningOperation | None
            操作。無ければ None。
        """
        # SQLite（テストの DB）は行ロックの構文を持たず、書き込みは DB 全体で直列になる
        use_lock = lock and session.bind.dialect.name == "postgresql"
        sql = _SELECT + (" FOR UPDATE" if use_lock else "")
        result = await session.execute(
            text(sql), {"tenant_id": tenant_id, "operation_id": operation_id}
        )
        row = result.mappings().first()
        if row is None:
            return None
        raw_ids = row["cleanup_vector_ids"]
        ids = raw_ids.split(",") if raw_ids and raw_ids.strip() else []
        return LearningOperation(
            tenant_id=row["tenant_id"],
            operation_id=row["operation_id"],
            index_id=row["index_id"],
            feedback_id=row["feedback_id"],
            room_id=row["room_id"],
            state=row["state"],
            cleanup_storage_url=row["cleanup_storage_url"],
            cleanup_vector_ids=ids,
            cleanup_vdb_endpoint_id=row["cleanup_vdb_endpoint_id"],
            cleanup_vdb_endpoint_url=row["cleanup_vdb_endpoint_url"],
        )

    @staticmethod
    async def _update_running(
        tenant_id: str,
        operation_id: str,
        assignments: str,
        params: dict[str, str | None],
        error_message: str,
        session: AsyncSession,
    ) -> None:
        """実行中の操作の列を更新してコミットする。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        assignments : str
            `SET` 句（固定の列名とバインド変数だけを渡す）。
        params : dict[str, str | None]
            `assignments` のバインド変数。
        error_message : str
            更新できなかったときの例外の文言。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        OperationStateNotSavedError
            実行中の操作が無い場合。
        """
        result = await session.execute(
            text(
                f"""
                UPDATE feedback_learning_operation_guards SET {assignments}
                WHERE tenant_id = :tenant_id AND operation_id = :operation_id
                  AND state = :running
                """
            ),
            {
                **params,
                "tenant_id": tenant_id,
                "operation_id": operation_id,
                "running": RUNNING,
            },
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            await session.rollback()
            raise OperationStateNotSavedError(error_message)
        await session.commit()

    @staticmethod
    async def _update_after_cleanup(
        operation: LearningOperation, next_state: str, session: AsyncSession
    ) -> None:
        """後片付けの後、状態を進めて後片付けの情報を消す（コミットは呼び出し側）。

        Parameters
        ----------
        operation : LearningOperation
            押さえた操作。
        next_state : str
            次の状態。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        OperationStateNotSavedError
            押さえたときの状態から変わっていた場合。
        """
        result = await session.execute(
            text(
                f"""
                UPDATE feedback_learning_operation_guards SET state = :next_state,
                  {_CLEAR_CLEANUP}
                WHERE tenant_id = :tenant_id AND operation_id = :operation_id
                  AND state = :current_state
                """
            ),
            {
                "next_state": next_state,
                "tenant_id": operation.tenant_id,
                "operation_id": operation.operation_id,
                "current_state": operation.state,
            },
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise OperationStateNotSavedError(
                "追加学習の処理結果を保存できませんでした。"
            )
