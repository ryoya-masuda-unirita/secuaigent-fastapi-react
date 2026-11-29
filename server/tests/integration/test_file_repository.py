from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.file import File, FileStatus
from app.models.assistant import Assistant, AssistantType
from app.models.index import Index, IndexType
from app.models.room import Room
from app.models.tenant import Tenant
from app.models.user import User, UserRole
from app.repositories.file_repository import FileRepository

TENANT_ID = "tenant-file-repository-test"


async def _create_files(session: AsyncSession) -> dict[FileStatus, str]:
    """ステータスごとに1件ずつファイルを作成し、ステータス→ファイルIDを返す。"""
    # リレーションを定義していないモデル同士はINSERT順が保証されないため、
    # 外部キーの参照先から順にコミットする。
    session.add(Tenant(id=TENANT_ID, name="File Repository Test", owner="admin"))
    await session.commit()
    user = User(
        id=uuid4(),
        tenant_id=TENANT_ID,
        login_id="file-repository-admin",
        name="File Repository Admin",
        role=UserRole.ADMIN,
        is_required_password_reset=False,
    )
    index = Index(tenant_id=TENANT_ID, type=IndexType.SAAS_GLOBAL, name="Index")
    session.add_all([user, index])
    await session.commit()

    file_ids: dict[FileStatus, str] = {}
    for file_status in FileStatus:
        file = File(
            tenant_id=TENANT_ID,
            name=f"{file_status.name}.txt",
            status=file_status,
            user_id=user.id,
            index_id=index.id,
        )
        session.add(file)
        file_ids[file_status] = file.id
    await session.commit()
    return file_ids


class TestFileRepository:
    """ファイルリポジトリのテスト。"""

    class TestFindNotDeletedByIdsAndTenantId:
        """ID群とテナントIDによる未削除ファイル検索のテスト。"""

        async def test_find_not_deleted_by_ids_excludes_deleted_files(
            self, session: AsyncSession
        ) -> None:
            """論理削除済みのファイルを除き、学習中・停止中のファイルだけを返すこと"""
            file_ids = await _create_files(session)

            files = await FileRepository.find_not_deleted_by_ids_and_tenant_id(
                list(file_ids.values()), TENANT_ID, session
            )

            assert {f.id for f in files} == {
                file_ids[FileStatus.ENABLE],
                file_ids[FileStatus.DISABLE],
            }

        async def test_find_not_deleted_by_ids_returns_empty_for_empty_ids(
            self, session: AsyncSession
        ) -> None:
            """ファイルID一覧が空なら空の一覧を返すこと"""
            files = await FileRepository.find_not_deleted_by_ids_and_tenant_id(
                [], TENANT_ID, session
            )

            assert files == []


class TestFindLatestLearningFolders:
    """対象ごとの最新の有効な学習先フォルダを引くテスト。"""

    async def _arrange(
        self, session: AsyncSession
    ) -> tuple[list[Room], dict[str, str]]:
        """ルーム3件と学習先フォルダ（old・new・removed・other）を作り、学習ファイルを紐づける。

        ルーム0: old（有効・古い）、new（有効・新しい）、removed（削除済み・最新）
        ルーム1: removed（削除済み）だけ
        ルーム2: 学習ファイルなし
        room_id が NULL の new（有効）も1件作る。他テナントは tenant_id を変えた問い合わせで確かめる

        Parameters
        ----------
        session : AsyncSession
            テスト用の DB セッション。

        Returns
        -------
        tuple[list[Room], dict[str, str]]
            ルーム一覧と、フォルダ名からフォルダ ID への対応。
        """
        session.add(Tenant(id=TENANT_ID, name="File Repository Test", owner="admin"))
        await session.commit()
        user = User(
            id=uuid4(),
            tenant_id=TENANT_ID,
            login_id="file-repository-admin",
            name="File Repository Admin",
            role=UserRole.ADMIN,
            is_required_password_reset=False,
        )
        folders = {
            name: Index(tenant_id=TENANT_ID, type=IndexType.SAAS_GLOBAL, name=name)
            for name in ("old", "new", "removed")
        }
        assistant = Assistant(
            tenant_id=TENANT_ID,
            type=AssistantType.SAAS_CHAT,
            name="Assistant",
            include_history=False,
        )
        session.add_all([user, assistant, *folders.values()])
        await session.commit()
        rooms = [
            Room(
                tenant_id=TENANT_ID,
                user_id=user.id,
                name=f"r{i}",
                default_assistant_id=assistant.id,
            )
            for i in range(3)
        ]
        session.add_all(rooms)
        await session.commit()
        now = datetime.now(timezone.utc)
        for folder, room, status, created_at in [
            ("old", rooms[0], FileStatus.ENABLE, now - timedelta(days=2)),
            ("new", rooms[0], FileStatus.ENABLE, now - timedelta(days=1)),
            ("removed", rooms[0], FileStatus.DELETED, now),
            ("removed", rooms[1], FileStatus.DELETED, now),
            ("new", None, FileStatus.ENABLE, now),
        ]:
            session.add(
                File(
                    tenant_id=TENANT_ID,
                    name="f.txt",
                    status=status,
                    user_id=user.id,
                    index_id=folders[folder].id,
                    room_id=room.id if room else None,
                    created_at=created_at,
                )
            )
        await session.commit()
        return rooms, {name: index.id for name, index in folders.items()}

    async def test_returns_latest_enabled_folder_per_room(
        self, session: AsyncSession
    ) -> None:
        """ルームごとに最新の有効なファイルの学習先を返し、削除済みだけのルームや他テナントは含めないこと"""
        rooms, folders = await self._arrange(session)
        ids = [room.id for room in rooms]

        latest = await FileRepository.find_latest_learning_folders(
            TENANT_ID, ids, True, session
        )
        other_tenant = await FileRepository.find_latest_learning_folders(
            "other-tenant", ids, True, session
        )
        empty = await FileRepository.find_latest_learning_folders(
            TENANT_ID, [], True, session
        )

        assert latest == {rooms[0].id: folders["new"]}
        assert other_tenant == {}
        assert empty == {}

    async def test_finds_subjects_only_by_latest_enabled_folder(
        self, session: AsyncSession
    ) -> None:
        """いまの学習先がそのフォルダである対象だけを返し、過去の学習先や削除済みでは返さないこと"""
        rooms, folders = await self._arrange(session)

        by_new = await FileRepository.find_subjects_with_latest_learning_folder(
            TENANT_ID, folders["new"], True, session
        )
        by_old = await FileRepository.find_subjects_with_latest_learning_folder(
            TENANT_ID, folders["old"], True, session
        )
        by_removed = await FileRepository.find_subjects_with_latest_learning_folder(
            TENANT_ID, folders["removed"], True, session
        )
        by_feedback = await FileRepository.find_subjects_with_latest_learning_folder(
            TENANT_ID, folders["new"], False, session
        )

        assert by_new == [rooms[0].id]
        assert by_old == []
        assert by_removed == []
        assert by_feedback == []
