from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql import Subquery

from app.core.search import escape_like_pattern
from app.core.sort import SortOrder, build_order_by
from app.models.file import File, FileStatus
from app.models.local_feedback_learning_file import LocalFeedbackLearningFile

# 移植元は`Pageable`でエンティティの項目名をそのまま並べ替えキーにするため、`userId`は
# ユーザー名ではなく`user_id`列、`status`は序数（ENABLE→DISABLE→DELETED）で並べ替える。
_ORDER_BY_COLUMNS: dict[str, InstrumentedAttribute] = {
    "displayName": File.display_name,
    "updatedAt": File.updated_at,
    "userId": File.user_id,
    "status": File.status,
}


class FileRepository:
    """ファイルのDBアクセス。"""

    @staticmethod
    def latest_learning_folders_subquery(tenant_id: str, by_room: bool) -> Subquery:
        """対象ごとに、最新の有効な学習ファイルの学習先フォルダを1件ずつ返す副問い合わせを作る。

        移植元 `FileRepository.LATEST_LEARNING_FOLDER` と同じく、削除・無効化したファイルは
        候補から外し、ローカル学習の未削除の参照も候補に含めて、作成日時が新しい順（同時刻ならIDの大きい順）の先頭を採る。移植元の
        `DISTINCT ON` は PostgreSQL 専用のため、SQLite でも動くようウィンドウ関数で選ぶ。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        by_room : bool
            True ならルーム（`room_id`）、False ならフィードバック（`feedback_id`）ごとに選ぶ。

        Returns
        -------
        Subquery
            `subject_id`（ルームIDまたはフィードバックID）と `index_id` の列を持つ副問い合わせ。
        """
        subject = File.room_id if by_room else File.feedback_id
        local = LocalFeedbackLearningFile
        local_subject = local.room_id if by_room else local.feedback_id
        # 移植元 `ENABLED_LEARNING_FILES` と同じく、クラウドの有効なファイルとローカルの
        # 未削除の参照（NAW-1415）を合わせた中から最新を採る
        learning_files = union_all(
            select(
                subject.label("subject_id"),
                File.index_id.label("index_id"),
                File.created_at.label("created_at"),
                File.id.label("id"),
            ).where(File.tenant_id == tenant_id, File.status == FileStatus.ENABLE),
            select(
                local_subject.label("subject_id"),
                local.index_id.label("index_id"),
                local.created_at.label("created_at"),
                local.id.label("id"),
            ).where(local.tenant_id == tenant_id, local.deleted.is_(False)),
        ).subquery("learning_files")
        ranked = (
            select(
                learning_files.c.subject_id,
                learning_files.c.index_id,
                func.row_number()
                .over(
                    partition_by=learning_files.c.subject_id,
                    order_by=(
                        learning_files.c.created_at.desc(),
                        learning_files.c.id.desc(),
                    ),
                )
                .label("rank"),
            )
            .where(learning_files.c.subject_id.is_not(None))
            .subquery("ranked_learning_files")
        )
        return (
            select(ranked.c.subject_id, ranked.c.index_id)
            .where(ranked.c.rank == 1)
            .subquery("latest_learning_folders")
        )

    @staticmethod
    async def find_latest_learning_folders(
        tenant_id: str,
        subject_ids: Sequence[str],
        by_room: bool,
        session: AsyncSession,
    ) -> dict[str, str]:
        """対象ごとの最新の有効な学習先フォルダを1クエリで取得する。

        移植元 `FileRepository.findLatestLearningFolders` に対応する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        subject_ids : Sequence[str]
            対象（ルームまたはフィードバック）のID一覧。
        by_room : bool
            True ならルーム、False ならフィードバックを対象にする。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        dict[str, str]
            対象ID -> 学習先フォルダID。有効な学習ファイルが無い対象は含まれない。
        """
        if not subject_ids:
            return {}
        latest = FileRepository.latest_learning_folders_subquery(tenant_id, by_room)
        stmt = select(latest.c.subject_id, latest.c.index_id).where(
            latest.c.subject_id.in_(subject_ids)
        )
        result = await session.execute(stmt)
        return {subject_id: index_id for subject_id, index_id in result.all()}

    @staticmethod
    async def find_subjects_with_latest_learning_folder(
        tenant_id: str, index_id: str, by_room: bool, session: AsyncSession
    ) -> list[str]:
        """最新の有効な学習先が指定のフォルダである対象のIDを取得する。

        移植元 `FileRepository.findSubjectsWithLatestLearningFolder` に対応する。
        過去にそのフォルダで学習していても、いまの学習先が別なら含めない。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        index_id : str
            学習先フォルダ（インデックス）のID。
        by_room : bool
            True ならルーム、False ならフィードバックを対象にする。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        list[str]
            対象ID一覧。該当がなければ空リスト。
        """
        latest = FileRepository.latest_learning_folders_subquery(tenant_id, by_room)
        stmt = select(latest.c.subject_id).where(latest.c.index_id == index_id)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def find_feedback_learning_files(
        tenant_id: str,
        feedback_id: str | None,
        room_id: str | None,
        session: AsyncSession,
    ) -> list[File]:
        """対象に紐づく未削除のクラウド学習ファイルを新しい順に取得する。

        移植元 `FeedbackLearningFileRepository.findCloudFiles` に対応する。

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
        list[File]
            学習ファイル一覧。作成日時の新しい順（同時刻はIDの大きい順）。
        """
        subject = (
            File.room_id == room_id
            if room_id is not None
            else File.feedback_id == feedback_id
        )
        stmt = (
            select(File)
            .where(
                File.tenant_id == tenant_id,
                File.status != FileStatus.DELETED,
                subject,
            )
            .order_by(File.created_at.desc(), File.id.desc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def find_by_id_and_tenant_id(
        file_id: str, tenant_id: str, session: AsyncSession
    ) -> File | None:
        """ファイルIDとテナントIDでファイルを取得する。

        Parameters
        ----------
        file_id : str
            ファイルID。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File | None
            該当する File。存在しない場合は None。
        """
        stmt = select(File).where(File.id == file_id, File.tenant_id == tenant_id)
        result = await session.execute(stmt)
        return result.scalars().first()

    @staticmethod
    async def find_by_index_id_and_tenant_id(
        index_id: str, tenant_id: str, session: AsyncSession
    ) -> list[File]:
        """インデックスに属するファイルを、状態にかかわらずすべて取得する。

        Parameters
        ----------
        index_id : str
            インデックスID。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        list[File]
            該当するファイル。順序は ID の昇順（処理順を決めるため）。
        """
        stmt = (
            select(File)
            .where(File.index_id == index_id, File.tenant_id == tenant_id)
            .order_by(File.id.asc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def find_not_deleted_by_ids_and_tenant_id(
        file_ids: list[str], tenant_id: str, session: AsyncSession
    ) -> list[File]:
        """ファイルID一覧とテナントIDで、論理削除済み以外のファイルをまとめて取得する。

        RAGのベクトル検索結果に対応するファイルを解決する際、結果件数分の
        個別クエリ（N+1）を発行しないよう、対象ファイルID一覧を1クエリでまとめて取得する。

        削除時にベクトルも消す（`core/file_deletion`）が、ベクトルの削除はファイルの
        削除の後に行い、失敗しても記録して続けるため、削除済みのファイルのチャンクが
        残ることがある（pgvector 以外のベクトルストアでは、そもそも消さない）。解決
        できなかった検索結果は呼び出し側で捨てるため、ここで削除済みを除けば、削除済みの
        ファイルが回答の文脈・参照先に使われなくなる。

        Parameters
        ----------
        file_ids : list[str]
            取得対象のファイルID一覧。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        list[File]
            該当するファイルのうち、論理削除済み（DELETED）以外の一覧。
        """
        if not file_ids:
            return []
        stmt = select(File).where(
            File.id.in_(file_ids),
            File.tenant_id == tenant_id,
            File.status != FileStatus.DELETED,
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    def _apply_name_filter(
        stmt: sa.Select, display_name: str | None, file_name: str | None
    ) -> sa.Select:
        """`displayName`/`fileName`による絞り込みを組み立てる。

        移植元（Spring Boot）`FileService.searchFiles`と同様、両方が指定され同一文字列
        の場合は`name`/`displayName`のいずれかに部分一致するものをOR結合で検索し、
        それ以外は個別条件（`displayName`は`display_name`列、`fileName`は`name`/
        `display_name`列へのOR部分一致）として扱う。

        Parameters
        ----------
        stmt : sa.Select
            組み立て対象のクエリ。
        display_name : str | None
            表示名の部分一致検索文字列。
        file_name : str | None
            ファイル名の部分一致検索文字列。

        Returns
        -------
        sa.Select
            絞り込み条件を追加したクエリ。
        """
        if display_name and file_name and display_name == file_name:
            pattern = escape_like_pattern(display_name.lower())
            return stmt.where(
                func.lower(File.name).like(pattern, escape="\\")
                | func.lower(File.display_name).like(pattern, escape="\\")
            )

        if display_name:
            pattern = escape_like_pattern(display_name.lower())
            stmt = stmt.where(func.lower(File.display_name).like(pattern, escape="\\"))
        if file_name:
            pattern = escape_like_pattern(file_name.lower())
            stmt = stmt.where(
                func.lower(File.name).like(pattern, escape="\\")
                | func.lower(File.display_name).like(pattern, escape="\\")
            )
        return stmt

    @staticmethod
    async def find_page(
        index_id: str,
        tenant_id: str,
        display_name: str | None,
        file_name: str | None,
        user_id: object | None,
        status: FileStatus | None,
        updated_at_from: datetime | None,
        updated_at_to: datetime | None,
        sort: Sequence[SortOrder],
        page: int,
        size: int,
        session: AsyncSession,
    ) -> tuple[list[File], int]:
        """ファイル一覧をページネーションで取得する（移植元`FileService.searchFiles`相当）。

        Parameters
        ----------
        index_id : str
            インデックスID。
        tenant_id : str
            テナントID。
        display_name : str | None
            表示名の部分一致検索文字列。
        file_name : str | None
            ファイル名の部分一致検索文字列。
        user_id : object | None
            絞り込み対象のユーザーID（解決済みUUID）。Noneなら絞り込まない。
        status : FileStatus | None
            絞り込み対象のステータス。Noneなら論理削除済み（DELETED）以外。
        updated_at_from : datetime | None
            更新日時の範囲開始（この値以上）。
        updated_at_to : datetime | None
            更新日時の範囲終了（この値より前）。
        sort : Sequence[SortOrder]
            並べ替え指定の並び（キーは"displayName"・"updatedAt"・"userId"・"status"）。
            未知のキーは"updatedAt"として扱う。
        page : int
            ページ番号（0始まり）。
        size : int
            1ページあたりの件数。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        tuple[list[File], int]
            (ファイル一覧, 総件数) のタプル。
        """
        stmt = select(File).where(
            File.tenant_id == tenant_id, File.index_id == index_id
        )
        stmt = FileRepository._apply_name_filter(stmt, display_name, file_name)
        if user_id is not None:
            stmt = stmt.where(File.user_id == user_id)
        if status is not None:
            stmt = stmt.where(File.status == status)
        else:
            # 削除は状態をDELETEDにするだけ（論理削除）のため、指定が無いときは一覧から除く
            # （移植元 NAW-1332 と同じ）。
            stmt = stmt.where(File.status != FileStatus.DELETED)
        if updated_at_from is not None:
            stmt = stmt.where(File.updated_at >= updated_at_from)
        if updated_at_to is not None:
            # 画面は「終了日の翌日 0:00」を送るため、その時刻ちょうどは含めない
            # （移植元 NAW-1334 と同じ）。
            stmt = stmt.where(File.updated_at < updated_at_to)

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = (await session.execute(count_stmt)).scalar() or 0

        # `status`・`userId`は値の重複が多く、同順位の並びが不定だとOFFSET/LIMITの
        # ページ間で行が重複・欠落するため、`id`を最終キーにして順序を確定させる
        # （#175 で決めた常に昇順の挙動を維持する）。
        stmt = stmt.order_by(
            *build_order_by(
                sort,
                _ORDER_BY_COLUMNS,
                fallback=File.updated_at,
                tie_breaker=File.id,
                tie_breaker_ascending=True,
            )
        )
        stmt = stmt.offset(page * size).limit(size)

        files = (await session.execute(stmt)).scalars().all()
        return list(files), total

    @staticmethod
    async def create(file: File, session: AsyncSession) -> File:
        """ファイルを新規作成する。

        Parameters
        ----------
        file : File
            保存対象の File。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            保存後の File。
        """
        session.add(file)
        await session.commit()
        await session.refresh(file)
        return file

    @staticmethod
    async def save(file: File, session: AsyncSession) -> File:
        """ファイルの変更を永続化する。

        Parameters
        ----------
        file : File
            更新対象の File（属性は呼び出し側で変更済み）。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            更新後の File。
        """
        session.add(file)
        await session.commit()
        await session.refresh(file)
        return file

    @staticmethod
    async def delete(file: File, session: AsyncSession) -> None:
        """ファイルを物理削除する。

        Parameters
        ----------
        file : File
            削除対象の File。
        session : AsyncSession
            非同期DBセッション。
        """
        await session.delete(file)
        await session.commit()
