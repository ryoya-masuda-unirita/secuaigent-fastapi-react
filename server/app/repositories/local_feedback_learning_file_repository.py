from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.local_feedback_learning_file import LocalFeedbackLearningFile


class LocalFeedbackLearningFileRepository:
    """ローカル学習ファイルの参照のDBアクセス（移植元 `FeedbackLearningFileRepository` のローカル分）。"""

    @staticmethod
    async def find_active_index_ids(
        tenant_id: str,
        feedback_id: str | None,
        room_id: str | None,
        session: AsyncSession,
    ) -> list[str]:
        """対象に紐づく未削除の参照の学習先フォルダIDを重複なしで取得する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        feedback_id : str | None
            フィードバックID。`room_id` と排他。
        room_id : str | None
            ルームID。`feedback_id` と排他。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        list[str]
            学習先フォルダID一覧。
        """
        model = LocalFeedbackLearningFile
        subject = (
            model.room_id == room_id
            if room_id is not None
            else model.feedback_id == feedback_id
        )
        stmt = (
            select(model.index_id)
            .where(model.tenant_id == tenant_id, model.deleted.is_(False), subject)
            .distinct()
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def find(
        tenant_id: str, index_id: str, file_id: str, session: AsyncSession
    ) -> LocalFeedbackLearningFile | None:
        """主キーで参照を1件取得する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        index_id : str
            学習先フォルダID。
        file_id : str
            ローカル用サーバーのファイルID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        LocalFeedbackLearningFile | None
            参照。無ければ None。
        """
        return await session.get(
            LocalFeedbackLearningFile, (tenant_id, index_id, file_id)
        )

    @staticmethod
    async def save(reference: LocalFeedbackLearningFile, session: AsyncSession) -> None:
        """参照を保存してコミットする。

        Parameters
        ----------
        reference : LocalFeedbackLearningFile
            保存する参照。
        session : AsyncSession
            非同期DBセッション。
        """
        session.add(reference)
        await session.commit()
