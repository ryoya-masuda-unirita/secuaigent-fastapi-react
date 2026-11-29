from sqlalchemy import and_, case, func, select
from sqlalchemy.engine import Row
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.sort import enum_as_string
from app.models.assistant import Assistant
from app.models.index import Index
from app.models.message import Message, MessageContent, MessageFeedback
from app.models.room import Room, RoomRating
from app.models.user import User
from app.repositories.file_repository import FileRepository

_RESPONSE_STATUS_HAS_RESPONSE = "has_response"
_RESPONSE_STATUS_NO_RESPONSE = "no_response"
_SATISFACTION_COLUMN_BY_STAR = {
    "star5": "excellent",
    "star4": "very_good",
    "star3": "good",
    "star2": "average",
    "star1": "poor",
}


def _count_rooms_rated(rating: RoomRating) -> ColumnElement[int]:
    """指定した満足度のルーム数を、結合で重複した行を除いて数える式を返す。

    `message_feedbacks`と`rooms`を同じユーザーに`LEFT JOIN`すると、ルームの行が
    回答精度の評価の数だけ増える。`rooms.id`の`DISTINCT`で数え、水増しを防ぐ（NAW-1461）。

    Parameters
    ----------
    rating : RoomRating
        数える満足度。

    Returns
    -------
    ColumnElement[int]
        満足度が`rating`のルームの件数を表す集計式。
    """
    return func.count(func.distinct(case((Room.rating == rating, Room.id))))


class MessageFeedbackRepository:
    """メッセージへのフィードバックのDBアクセスをまとめたリポジトリ。"""

    @staticmethod
    async def find_by_id_and_tenant_id(
        feedback_id: str, tenant_id: str, session: AsyncSession
    ) -> MessageFeedback | None:
        """フィードバックIDとテナントIDでフィードバックを1件取得する。

        移植元`MessageFeedbackRepository.findById`（JPA標準メソッド）相当。テナント分離の
        規約に沿い、`tenant_id`も条件に加える。

        Parameters
        ----------
        feedback_id : str
            フィードバックID。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        MessageFeedback | None
            該当するフィードバック。存在しない場合はNone。
        """
        stmt = select(MessageFeedback).where(
            MessageFeedback.id == feedback_id,
            MessageFeedback.tenant_id == tenant_id,
        )
        result = await session.execute(stmt)
        return result.scalars().first()

    @staticmethod
    async def find_by_ids_and_tenant_id(
        feedback_ids: list[str], tenant_id: str, session: AsyncSession
    ) -> list[MessageFeedback]:
        """フィードバックID一覧とテナントIDでフィードバック一覧を取得する。"""
        if not feedback_ids:
            return []
        stmt = select(MessageFeedback).where(
            MessageFeedback.id.in_(feedback_ids),
            MessageFeedback.tenant_id == tenant_id,
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def find_by_tenant_id_and_message_id(
        tenant_id: str, message_id: str, session: AsyncSession
    ) -> MessageFeedback | None:
        """メッセージIDとテナントIDでフィードバックを取得する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        message_id : str
            対象のメッセージID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        MessageFeedback | None
            該当するフィードバック。存在しない場合はNone。
        """
        stmt = select(MessageFeedback).where(
            MessageFeedback.tenant_id == tenant_id,
            MessageFeedback.message_id == message_id,
        )
        result = await session.execute(stmt)
        return result.scalars().first()

    @staticmethod
    async def find_message_ids_with_feedback(
        message_ids: list[str], tenant_id: str, session: AsyncSession
    ) -> set[str]:
        """フィードバックが登録済みのメッセージID集合を1クエリで取得する。

        Parameters
        ----------
        message_ids : list[str]
            判定対象のメッセージID一覧。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        set[str]
            フィードバックが登録済みのメッセージID集合。
        """
        if not message_ids:
            return set()
        stmt = select(MessageFeedback.message_id).where(
            MessageFeedback.message_id.in_(message_ids),
            MessageFeedback.tenant_id == tenant_id,
        )
        result = await session.execute(stmt)
        return set(result.scalars().all())

    @staticmethod
    async def find_feedback_messages(
        tenant_id: str,
        assistant_id: str | None,
        rating: str | None,
        folder_id: str | None,
        sort_column: str,
        sort_desc: bool,
        page: int,
        size: int,
        session: AsyncSession,
    ) -> tuple[list[Row], int]:
        """フィードバックメッセージ一覧を取得する。

        学習先フォルダは、移植元（NAW-1416）と同じく最新の有効な学習ファイルから決め、
        表示・絞り込み・並べ替えのすべてをその値でそろえる。
        """
        # フィードバック自身の index_id は学習の解除・削除で更新されず古い値が残るため使わない
        latest = FileRepository.latest_learning_folders_subquery(
            tenant_id, by_room=False
        )
        stmt = (
            select(
                MessageFeedback.id.label("feedback_id"),
                MessageFeedback.tenant_id.label("tenant_id"),
                MessageFeedback.user_id.label("user_id"),
                MessageFeedback.message_id.label("message_id"),
                Message.assistant_id.label("assistant_id"),
                MessageContent.question.label("question"),
                MessageContent.answer.label("answer"),
                MessageFeedback.rating.label("rating"),
                latest.c.index_id.label("index_id"),
                MessageFeedback.created_at.label("created_at"),
                MessageFeedback.updated_at.label("updated_at"),
            )
            .select_from(MessageFeedback)
            .outerjoin(latest, latest.c.subject_id == MessageFeedback.id)
            .outerjoin(
                Message,
                and_(
                    Message.id == MessageFeedback.message_id,
                    Message.tenant_id == tenant_id,
                ),
            )
            .outerjoin(
                MessageContent,
                and_(
                    MessageContent.message_id == Message.id,
                    MessageContent.tenant_id == tenant_id,
                ),
            )
            .where(MessageFeedback.tenant_id == tenant_id)
        )

        if assistant_id is not None:
            stmt = stmt.where(Message.assistant_id == assistant_id)
        if rating is not None:
            stmt = stmt.where(MessageFeedback.rating == rating)
        if folder_id is not None:
            stmt = stmt.where(latest.c.index_id == folder_id)

        total = (
            await session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar() or 0

        if sort_column == "assistant_name":
            # 画面に出すのは表示名なので、内部 ID ではなく表示名で並べる。
            # 外部結合なので、アシスタントが削除された行も一覧に残る。
            # 移植元（message.assistant.name）に合わせ、小文字化せず照合順序に従う
            # （チャット満足度は移植元が小文字化して比べるので、そちらは lower を使う）
            stmt = stmt.outerjoin(
                Assistant,
                and_(
                    Assistant.id == Message.assistant_id,
                    Assistant.tenant_id == tenant_id,
                ),
            )
            order_col = Assistant.name
        elif sort_column == "folder_name":
            # 画面に出すのは学習先フォルダ名なので、内部 ID ではなく名前で並べる。
            # 外部結合なので、フォルダが無い・削除された行も一覧に残る
            stmt = stmt.outerjoin(
                Index,
                and_(
                    Index.id == latest.c.index_id,
                    Index.tenant_id == tenant_id,
                ),
            )
            order_col = Index.name
        elif sort_column == "rating":
            # 移植元は評価を varchar で持つため、宣言順ではなく文字列順で並べる
            order_col = enum_as_string(MessageFeedback.rating)
        elif sort_column == "index_id":
            order_col = latest.c.index_id
        else:
            order_col = MessageFeedback.updated_at

        stmt = stmt.order_by(
            order_col.desc() if sort_desc else order_col.asc(), MessageFeedback.id.asc()
        )
        stmt = stmt.offset(page * size).limit(size)
        result = await session.execute(stmt)
        return list(result.all()), total

    @staticmethod
    async def find_feedback_users(
        tenant_id: str,
        response_status: str | None,
        satisfaction: str | None,
        sort_column: str,
        sort_desc: bool,
        page: int,
        size: int,
        session: AsyncSession,
    ) -> tuple[list[Row], int]:
        """テナント内の全ユーザーについて、フィードバック件数とルーム満足度別件数を集計する。

        `message_feedbacks`（メッセージへの評価）と`rooms`（ルームの満足度評価）は
        それぞれユーザーに対する独立した`LEFT JOIN`であり、集計前の行数は両者の直積になる。
        同じルームが回答精度の評価の数だけ重複するため、満足度別件数は
        `COUNT(DISTINCT CASE ... THEN rooms.id END)`でルーム単位に数える（NAW-1461）。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        response_status : str | None
            `has_response`/`no_response`のいずれか、または絞り込みなしのNone。
        satisfaction : str | None
            `star1`〜`star5`のいずれか、または絞り込みなしのNone。
        sort_column : str
            ソート対象カラム名（`display_name`/`feedback_message_count`/
            `latest_updated_at`/`excellent`/`very_good`/`good`/`average`/`poor`のいずれか）。
        sort_desc : bool
            降順ならTrue。
        page : int
            ページ番号（0始まり）。
        size : int
            1ページあたりの件数。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        tuple[list[Row], int]
            (集計結果の行一覧, 絞り込み後の総件数) のタプル。
        """
        stats = (
            select(
                User.id.label("user_id"),
                User.login_id.label("login_id"),
                User.name.label("display_name"),
                func.count(func.distinct(MessageFeedback.id)).label(
                    "feedback_message_count"
                ),
                func.coalesce(
                    func.max(MessageFeedback.updated_at), User.updated_at
                ).label("latest_updated_at"),
                _count_rooms_rated(RoomRating.EXCELLENT).label("excellent"),
                _count_rooms_rated(RoomRating.VERY_GOOD).label("very_good"),
                _count_rooms_rated(RoomRating.GOOD).label("good"),
                _count_rooms_rated(RoomRating.AVERAGE).label("average"),
                _count_rooms_rated(RoomRating.POOR).label("poor"),
            )
            .select_from(User)
            .outerjoin(
                MessageFeedback,
                and_(
                    MessageFeedback.user_id == User.id,
                    MessageFeedback.tenant_id == tenant_id,
                ),
            )
            .outerjoin(Room, and_(Room.user_id == User.id, Room.tenant_id == tenant_id))
            .where(User.tenant_id == tenant_id)
            .group_by(User.id, User.login_id, User.name, User.updated_at)
            .cte("feedback_user_stats")
        )

        filters = []
        if response_status == _RESPONSE_STATUS_HAS_RESPONSE:
            filters.append(stats.c.feedback_message_count > 0)
        elif response_status == _RESPONSE_STATUS_NO_RESPONSE:
            filters.append(stats.c.feedback_message_count == 0)
        if satisfaction is not None:
            satisfaction_column = getattr(
                stats.c, _SATISFACTION_COLUMN_BY_STAR[satisfaction]
            )
            filters.append(satisfaction_column > 0)

        filtered_stmt = select(stats).where(*filters)
        total = (
            await session.execute(
                select(func.count()).select_from(filtered_stmt.subquery())
            )
        ).scalar() or 0

        order_column = getattr(stats.c, sort_column)
        rows_stmt = (
            filtered_stmt.order_by(
                order_column.desc() if sort_desc else order_column.asc(),
                stats.c.user_id.asc(),
            )
            .offset(page * size)
            .limit(size)
        )
        result = await session.execute(rows_stmt)
        return list(result.all()), total

    @staticmethod
    async def save(feedback: MessageFeedback, session: AsyncSession) -> MessageFeedback:
        """フィードバックを新規作成または更新する。

        Parameters
        ----------
        feedback : MessageFeedback
            保存対象のフィードバック（新規または既存インスタンス）。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        MessageFeedback
            保存後のフィードバック。
        """
        session.add(feedback)
        await session.commit()
        await session.refresh(feedback)
        return feedback
