"""`/api/admin/feedback-learning-files` の結合テスト（移植元 `FeedbackLearningFilesIT`）。"""

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.file_storage import FileStorage, LocalFileStorage, get_file_storage
from app.core.security import create_access_token
from app.main import app
from app.models.assistant import Assistant, AssistantType
from app.models.file import File, FileStatus
from app.models.group import Group, GroupUser
from app.models.index import Index, IndexGroup, IndexType
from app.models.local_feedback_learning_file import LocalFeedbackLearningFile
from app.models.message import Message, MessageFeedback, MessageRating
from app.models.room import Room, RoomRating
from app.models.tenant import Tenant
from app.models.user import User, UserRole

BASE_URL = "/api/admin/feedback-learning-files"
TENANT_ID = "tenant-fblf"
OTHER_TENANT_ID = "tenant-fblf-other"
LOCAL_CREATED_AT = "2026-11-01T12:00:00Z"


def _tenant(tenant_id: str) -> Tenant:
    """テスト用のテナントを作る。

    Parameters
    ----------
    tenant_id : str
        テナントID（名前にも同じ値を使う）。

    Returns
    -------
    Tenant
        未保存のテナント。
    """
    return Tenant(
        id=tenant_id,
        name=tenant_id,
        owner="admin",
        pw_policy_min_length=8,
        pw_policy_use_uppercase=True,
        pw_policy_use_lowercase=True,
        pw_policy_use_digits=True,
        pw_policy_use_symbols=True,
        pw_policy_valid_symbols="!@#$",
        pw_validity_period_days=90,
        pw_histories_limit=3,
    )


def _headers(login_id: str, tenant_id: str = TENANT_ID) -> dict[str, str]:
    """認証済みリクエスト用のヘッダーを作る。

    Parameters
    ----------
    login_id : str
        ログインID。
    tenant_id : str
        テナントID。

    Returns
    -------
    dict[str, str]
        Authorization と X-Tenant-ID を含むヘッダー。
    """
    token = create_access_token(login_id, tenant_id)
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


class Fixture:
    """テストデータを作る道具（移植元の `arrange*` / `createIndex` / `addFile` 相当）。"""

    def __init__(self, session: AsyncSession, users: dict[str, User]) -> None:
        """セッションとユーザーを保持する。

        Parameters
        ----------
        session : AsyncSession
            非同期DBセッション。
        users : dict[str, User]
            役割名 -> ユーザー。
        """
        self.session = session
        self.users = users
        self._assistants: dict[str, Assistant] = {}

    async def _assistant(self, tenant_id: str) -> Assistant:
        """テナントのアシスタントを（無ければ作って）返す。

        Parameters
        ----------
        tenant_id : str
            テナントID。

        Returns
        -------
        Assistant
            アシスタント。
        """
        if tenant_id not in self._assistants:
            assistant = Assistant(
                tenant_id=tenant_id,
                type=AssistantType.SAAS_CHAT,
                name=f"assistant-{tenant_id}",
                include_history=False,
            )
            self.session.add(assistant)
            await self.session.commit()
            self._assistants[tenant_id] = assistant
        return self._assistants[tenant_id]

    async def room(self, tenant_id: str = TENANT_ID) -> str:
        """満足度を付けたルームを作る。

        Parameters
        ----------
        tenant_id : str
            テナントID。

        Returns
        -------
        str
            ルームID。
        """
        assistant = await self._assistant(tenant_id)
        owner = self.users["admin" if tenant_id == TENANT_ID else "other"]
        room = Room(
            tenant_id=tenant_id,
            name="room",
            default_assistant_id=assistant.id,
            user_id=owner.id,
            rating=RoomRating.GOOD,
        )
        self.session.add(room)
        await self.session.commit()
        return room.id

    async def feedback(self, tenant_id: str = TENANT_ID) -> str:
        """回答精度のフィードバックを作る。

        Parameters
        ----------
        tenant_id : str
            テナントID。

        Returns
        -------
        str
            フィードバックID。
        """
        room_id = await self.room(tenant_id)
        assistant = await self._assistant(tenant_id)
        message = Message(
            tenant_id=tenant_id, room_id=room_id, assistant_id=assistant.id
        )
        self.session.add(message)
        await self.session.commit()
        owner = self.users["admin" if tenant_id == TENANT_ID else "other"]
        feedback = MessageFeedback(
            tenant_id=tenant_id,
            user_id=owner.id,
            message_id=message.id,
            rating=MessageRating.GOOD,
        )
        self.session.add(feedback)
        await self.session.commit()
        return feedback.id

    async def index(
        self,
        index_type: IndexType = IndexType.SAAS_GLOBAL,
        tenant_id: str = TENANT_ID,
        group_id: str | None = None,
    ) -> str:
        """学習先フォルダを作る。

        Parameters
        ----------
        index_type : IndexType
            フォルダの種類。
        tenant_id : str
            テナントID。
        group_id : str | None
            紐づけるグループID。

        Returns
        -------
        str
            フォルダID。
        """
        index = Index(tenant_id=tenant_id, type=index_type, name=f"index-{uuid4().hex}")
        self.session.add(index)
        await self.session.commit()
        if group_id is not None:
            self.session.add(
                IndexGroup(index_id=index.id, tenant_id=tenant_id, group_id=group_id)
            )
            await self.session.commit()
        return index.id

    async def file(
        self,
        index_id: str,
        feedback_id: str | None,
        room_id: str | None,
        status: FileStatus,
        tenant_id: str = TENANT_ID,
        created_at: datetime | None = None,
    ) -> str:
        """クラウドの学習ファイルを作る。

        Parameters
        ----------
        index_id : str
            学習先フォルダID。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        status : FileStatus
            ファイルの状態。
        tenant_id : str
            テナントID。
        created_at : datetime | None
            作成日時。None なら現在時刻。

        Returns
        -------
        str
            ファイルID。
        """
        owner = self.users["admin" if tenant_id == TENANT_ID else "other"]
        file = File(
            tenant_id=tenant_id,
            name="learn.md",
            status=status,
            user_id=owner.id,
            index_id=index_id,
            feedback_id=feedback_id,
            room_id=room_id,
            created_at=created_at or datetime.now(timezone.utc),
        )
        self.session.add(file)
        await self.session.commit()
        return file.id

    async def file_status(self, file_id: str) -> FileStatus:
        """ファイルの状態をDBから読み直す。

        Parameters
        ----------
        file_id : str
            ファイルID。

        Returns
        -------
        FileStatus
            状態。
        """
        self.session.expire_all()
        file = await self.session.get(File, file_id)
        assert file is not None
        return file.status

    async def local_refs(
        self, index_id: str, file_id: str
    ) -> list[LocalFeedbackLearningFile]:
        """ローカル学習の参照をDBから読み直す。

        Parameters
        ----------
        index_id : str
            学習先フォルダID。
        file_id : str
            ファイルID。

        Returns
        -------
        list[LocalFeedbackLearningFile]
            参照（テナントを問わない）。
        """
        self.session.expire_all()
        model = LocalFeedbackLearningFile
        result = await self.session.execute(
            select(model).where(model.index_id == index_id, model.id == file_id)  # type: ignore[arg-type]
        )
        return list(result.scalars().all())


@pytest.fixture
async def data(session: AsyncSession) -> Fixture:
    """テナント・ユーザー・グループを用意する。"""
    session.add_all([_tenant(TENANT_ID), _tenant(OTHER_TENANT_ID)])
    await session.commit()
    users = {
        "admin": User(
            id=uuid4(),
            tenant_id=TENANT_ID,
            login_id="fblf-admin",
            name="admin",
            role=UserRole.ADMIN,
            is_required_password_reset=False,
        ),
        "group_admin": User(
            id=uuid4(),
            tenant_id=TENANT_ID,
            login_id="fblf-group-admin",
            name="group admin",
            role=UserRole.USER,
            is_required_password_reset=False,
        ),
        "general": User(
            id=uuid4(),
            tenant_id=TENANT_ID,
            login_id="fblf-general",
            name="general",
            role=UserRole.USER,
            is_required_password_reset=False,
        ),
        "other": User(
            id=uuid4(),
            tenant_id=OTHER_TENANT_ID,
            login_id="fblf-other",
            name="other",
            role=UserRole.ADMIN,
            is_required_password_reset=False,
        ),
    }
    session.add_all(list(users.values()))
    await session.commit()
    group = Group(tenant_id=TENANT_ID, name="fblf-group")
    session.add(group)
    await session.commit()
    session.add(
        GroupUser(
            group_id=group.id,
            tenant_id=TENANT_ID,
            user_id=users["group_admin"].id,
            is_admin=True,
        )
    )
    await session.commit()
    fixture = Fixture(session, users)
    fixture.group_id = group.id  # type: ignore[attr-defined]
    return fixture


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[None]:
    """ファイルストレージを一時ディレクトリに差し替える。"""

    def _get_storage() -> FileStorage:
        """一時ディレクトリのストレージを返す。

        Returns
        -------
        FileStorage
            ストレージ。
        """
        return LocalFileStorage(root=tmp_path / "fblf-storage")

    app.dependency_overrides[get_file_storage] = _get_storage
    yield
    del app.dependency_overrides[get_file_storage]


ADMIN = _headers("fblf-admin")
GROUP_ADMIN = _headers("fblf-group-admin")
GENERAL = _headers("fblf-general")


def _local_body(**subject: str) -> dict[str, Any]:
    """ローカル記録のリクエストボディを作る。

    Parameters
    ----------
    **subject : str
        feedbackId または roomId。

    Returns
    -------
    dict[str, Any]
        リクエストボディ。
    """
    return {**subject, "createdAt": LOCAL_CREATED_AT}


class TestCloudFiles:
    """クラウド学習ファイルの一覧と削除（NAW-1418/1419 BF-01〜06）"""

    async def test_lists_undeleted_files_of_feedback(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """フィードバックを指定すると、その対象の未削除のファイルが全フォルダ分返ること"""
        feedback_id = await data.feedback()
        other_feedback_id = await data.feedback()
        first_index = await data.index()
        second_index = await data.index()
        enabled = await data.file(first_index, feedback_id, None, FileStatus.ENABLE)
        disabled = await data.file(second_index, feedback_id, None, FileStatus.DISABLE)
        await data.file(first_index, feedback_id, None, FileStatus.DELETED)
        await data.file(first_index, other_feedback_id, None, FileStatus.ENABLE)

        async with client as c:
            response = await c.get(
                BASE_URL, params={"feedbackId": feedback_id}, headers=ADMIN
            )

        assert response.status_code == 200
        files = {item["id"]: item for item in response.json()}
        assert set(files) == {enabled, disabled}
        assert set(files[enabled]) == {"id", "indexId", "createdAt", "status"}
        assert files[enabled]["indexId"] == first_index
        assert files[disabled]["indexId"] == second_index
        assert files[enabled]["status"] == "ENABLE"
        assert files[disabled]["status"] == "DISABLE"
        assert files[enabled]["createdAt"]

    async def test_lists_undeleted_files_of_room(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """ルームを指定すると、そのルームの未削除のファイルだけが返ること"""
        room_id = await data.room()
        other_room_id = await data.room()
        index_id = await data.index()
        file_id = await data.file(index_id, None, room_id, FileStatus.ENABLE)
        await data.file(index_id, None, room_id, FileStatus.DELETED)
        await data.file(index_id, None, other_room_id, FileStatus.ENABLE)

        async with client as c:
            response = await c.get(BASE_URL, params={"roomId": room_id}, headers=ADMIN)

        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [file_id]

    async def test_get_requires_exactly_one_subject_in_tenant(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """対象なし・両方は400、他テナントの対象は404、一般ユーザーは403、ファイルなしは空配列になること"""
        feedback_id = await data.feedback()
        room_id = await data.room()
        other_feedback_id = await data.feedback(OTHER_TENANT_ID)

        async with client as c:
            none = await c.get(BASE_URL, headers=ADMIN)
            both = await c.get(
                BASE_URL,
                params={"feedbackId": feedback_id, "roomId": room_id},
                headers=ADMIN,
            )
            other = await c.get(
                BASE_URL, params={"feedbackId": other_feedback_id}, headers=ADMIN
            )
            empty = await c.get(
                BASE_URL, params={"feedbackId": feedback_id}, headers=ADMIN
            )
            general = await c.get(
                BASE_URL, params={"feedbackId": feedback_id}, headers=GENERAL
            )

        assert none.status_code == 400
        assert none.json()["message"] == (
            "feedbackIdまたはroomIdのどちらか一方を指定してください。"
        )
        assert both.status_code == 400
        assert other.status_code == 404
        assert empty.status_code == 200
        assert empty.json() == []
        assert general.status_code == 403

    async def test_delete_matches_subject_and_folder_and_is_idempotent(
        self, client: AsyncClient, data: Fixture, storage: None
    ) -> None:
        """削除は同じ対象とフォルダのファイルだけを消し、削除済みの再試行は成功になること"""
        feedback_id = await data.feedback()
        other_feedback_id = await data.feedback()
        index_id = await data.index()
        second_index = await data.index()
        file_id = await data.file(index_id, feedback_id, None, FileStatus.ENABLE)
        room_id = await data.room()
        other_room_id = await data.room()
        room_file_id = await data.file(index_id, None, room_id, FileStatus.ENABLE)

        async with client as c:
            wrong_subject = await c.delete(
                f"{BASE_URL}/{index_id}/{file_id}",
                params={"feedbackId": other_feedback_id},
                headers=ADMIN,
            )
            wrong_folder = await c.delete(
                f"{BASE_URL}/{second_index}/{file_id}",
                params={"feedbackId": feedback_id},
                headers=ADMIN,
            )
            assert await data.file_status(file_id) == FileStatus.ENABLE
            deleted = await c.delete(
                f"{BASE_URL}/{index_id}/{file_id}",
                params={"feedbackId": feedback_id},
                headers=ADMIN,
            )
            wrong_room = await c.delete(
                f"{BASE_URL}/{index_id}/{room_file_id}",
                params={"roomId": other_room_id},
                headers=ADMIN,
            )
            assert await data.file_status(room_file_id) == FileStatus.ENABLE
            room_deleted = await c.delete(
                f"{BASE_URL}/{index_id}/{room_file_id}",
                params={"roomId": room_id},
                headers=ADMIN,
            )
            retried = await c.delete(
                f"{BASE_URL}/{index_id}/{file_id}",
                params={"feedbackId": feedback_id},
                headers=ADMIN,
            )

        assert wrong_subject.status_code == 404
        assert wrong_folder.status_code == 404
        assert deleted.status_code == 204
        assert wrong_room.status_code == 404
        assert room_deleted.status_code == 204
        assert retried.status_code == 204
        assert await data.file_status(file_id) == FileStatus.DELETED
        assert await data.file_status(room_file_id) == FileStatus.DELETED

    async def test_delete_does_not_reach_other_tenant(
        self, client: AsyncClient, data: Fixture, storage: None
    ) -> None:
        """他テナントの学習ファイルは対象を指定しても削除できないこと"""
        other_feedback_id = await data.feedback(OTHER_TENANT_ID)
        other_index = await data.index(tenant_id=OTHER_TENANT_ID)
        file_id = await data.file(
            other_index, other_feedback_id, None, FileStatus.ENABLE, OTHER_TENANT_ID
        )

        async with client as c:
            response = await c.delete(
                f"{BASE_URL}/{other_index}/{file_id}",
                params={"feedbackId": other_feedback_id},
                headers=ADMIN,
            )

        assert response.status_code == 404
        assert await data.file_status(file_id) == FileStatus.ENABLE

    async def test_group_admin_is_refused_when_hidden_folder_is_included(
        self, client: AsyncClient, data: Fixture, storage: None
    ) -> None:
        """見えないフォルダのファイルを含むと、グループ管理者の一覧は情報を返さず403、削除は404になること"""
        visible_index = await data.index(group_id=data.group_id)  # type: ignore[attr-defined]
        hidden_index = await data.index()
        feedback_id = await data.feedback()
        await data.file(visible_index, feedback_id, None, FileStatus.ENABLE)
        hidden_file = await data.file(
            hidden_index, feedback_id, None, FileStatus.ENABLE
        )

        async with client as c:
            listed = await c.get(
                BASE_URL, params={"feedbackId": feedback_id}, headers=GROUP_ADMIN
            )
            deleted = await c.delete(
                f"{BASE_URL}/{hidden_index}/{hidden_file}",
                params={"feedbackId": feedback_id},
                headers=GROUP_ADMIN,
            )

        assert listed.status_code == 403
        assert hidden_index not in listed.text
        assert hidden_file not in listed.text
        assert deleted.status_code == 404
        assert await data.file_status(hidden_file) == FileStatus.ENABLE


class TestLocalFiles:
    """ローカル学習ファイルの記録と削除の記録（NAW-1415 BF-01〜05）"""

    async def test_records_local_file_idempotently_for_same_subject(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """同じ対象の再記録は重複せず、別対象は409、削除の照合は対象が一致したときだけ通ること"""
        feedback_id = await data.feedback()
        different_feedback_id = await data.feedback()
        index_id = await data.index(IndexType.LOCAL)
        file_id = uuid4().hex
        url = f"{BASE_URL}/{index_id}/{file_id}/local"

        async with client as c:
            first = await c.put(
                url, json=_local_body(feedbackId=feedback_id), headers=ADMIN
            )
            second = await c.put(
                url, json=_local_body(feedbackId=feedback_id), headers=ADMIN
            )
            conflict = await c.put(
                url, json=_local_body(feedbackId=different_feedback_id), headers=ADMIN
            )
            refs = await data.local_refs(index_id, file_id)
            assert len(refs) == 1
            assert refs[0].feedback_id == feedback_id
            assert refs[0].deleted is False
            wrong_delete = await c.delete(
                url, params={"feedbackId": different_feedback_id}, headers=ADMIN
            )
            assert (await data.local_refs(index_id, file_id))[0].deleted is False
            deleted = await c.delete(
                url, params={"feedbackId": feedback_id}, headers=ADMIN
            )

        assert first.status_code == 204
        assert second.status_code == 204
        assert conflict.status_code == 409
        assert wrong_delete.status_code == 404
        assert deleted.status_code == 204
        assert (await data.local_refs(index_id, file_id))[0].deleted is True

    async def test_local_delete_checks_room(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """別のルームIDではローカル参照を削除済みにできないこと"""
        room_id = await data.room()
        other_room_id = await data.room()
        index_id = await data.index(IndexType.LOCAL)
        file_id = uuid4().hex
        url = f"{BASE_URL}/{index_id}/{file_id}/local"

        async with client as c:
            recorded = await c.put(url, json=_local_body(roomId=room_id), headers=ADMIN)
            wrong = await c.delete(url, params={"roomId": other_room_id}, headers=ADMIN)
            assert (await data.local_refs(index_id, file_id))[0].deleted is False
            deleted = await c.delete(url, params={"roomId": room_id}, headers=ADMIN)

        assert recorded.status_code == 204
        assert wrong.status_code == 404
        assert deleted.status_code == 204
        assert (await data.local_refs(index_id, file_id))[0].deleted is True

    async def test_tombstone_is_not_revived_by_late_record(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """削除の記録が先に届いても、遅れて届いた追加の記録で復活しないこと"""
        feedback_id = await data.feedback()
        index_id = await data.index(IndexType.LOCAL)
        file_id = uuid4().hex
        url = f"{BASE_URL}/{index_id}/{file_id}/local"

        async with client as c:
            deleted = await c.delete(url, headers=ADMIN)
            refs = await data.local_refs(index_id, file_id)
            assert len(refs) == 1
            assert refs[0].deleted is True
            recorded = await c.put(
                url, json=_local_body(feedbackId=feedback_id), headers=ADMIN
            )

        assert deleted.status_code == 204
        assert recorded.status_code == 204
        refs = await data.local_refs(index_id, file_id)
        assert len(refs) == 1
        assert refs[0].deleted is True

    async def test_record_is_refused_for_other_tenant_or_cloud_folder(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """他テナントのフォルダ・クラウドのフォルダへの記録は404で、行を作らないこと"""
        feedback_id = await data.feedback()
        other_index = await data.index(IndexType.LOCAL, OTHER_TENANT_ID)
        cloud_index = await data.index(IndexType.SAAS_GLOBAL)
        file_id = uuid4().hex

        async with client as c:
            other = await c.put(
                f"{BASE_URL}/{other_index}/{file_id}/local",
                json=_local_body(feedbackId=feedback_id),
                headers=ADMIN,
            )
            cloud = await c.put(
                f"{BASE_URL}/{cloud_index}/{file_id}/local",
                json=_local_body(feedbackId=feedback_id),
                headers=ADMIN,
            )

        assert other.status_code == 404
        assert cloud.status_code == 404
        assert await data.local_refs(other_index, file_id) == []
        assert await data.local_refs(cloud_index, file_id) == []

    async def test_hidden_local_folder_refuses_group_admin(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """管理者には空の一覧を返し、見えないローカルフォルダの参照があるとグループ管理者は403になること"""
        hidden_index = await data.index(IndexType.LOCAL)
        feedback_id = await data.feedback()
        file_id = uuid4().hex

        async with client as c:
            recorded = await c.put(
                f"{BASE_URL}/{hidden_index}/{file_id}/local",
                json=_local_body(feedbackId=feedback_id),
                headers=ADMIN,
            )
            admin = await c.get(
                BASE_URL, params={"feedbackId": feedback_id}, headers=ADMIN
            )
            group_admin = await c.get(
                BASE_URL, params={"feedbackId": feedback_id}, headers=GROUP_ADMIN
            )

        assert recorded.status_code == 204
        assert admin.status_code == 200
        assert admin.json() == []
        assert group_admin.status_code == 403
        assert hidden_index not in group_admin.text
        assert file_id not in group_admin.text
        assert "対象データを操作できない学習先フォルダ" in group_admin.text
        refs = await data.local_refs(hidden_index, file_id)
        assert len(refs) == 1
        assert refs[0].deleted is False

    async def test_record_requires_created_at(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """追加学習日時が無い記録は入力エラーになり、行を作らないこと"""
        feedback_id = await data.feedback()
        index_id = await data.index(IndexType.LOCAL)
        file_id = uuid4().hex

        async with client as c:
            response = await c.put(
                f"{BASE_URL}/{index_id}/{file_id}/local",
                json={"feedbackId": feedback_id},
                headers=ADMIN,
            )

        assert response.status_code == 400
        assert await data.local_refs(index_id, file_id) == []


class TestLearningFolderInList:
    """一覧の学習先にローカル学習の参照が加わること（NAW-1415 の一覧反映）"""

    async def _folder_of(self, client: AsyncClient, feedback_id: str) -> str | None:
        """回答精度評価の一覧から、対象の学習先フォルダIDを取り出す。

        Parameters
        ----------
        client : AsyncClient
            開いたテストクライアント。
        feedback_id : str
            フィードバックID。

        Returns
        -------
        str | None
            学習先フォルダID。
        """
        response = await client.get("/api/admin/feedbackMessage", headers=ADMIN)
        assert response.status_code == 200
        items = {item["id"]: item for item in response.json()["feedbacks"]["content"]}
        return items[feedback_id]["indexId"]

    async def test_newer_local_reference_becomes_learning_folder(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """クラウドより新しいローカル参照があれば、学習先はローカルのフォルダになること"""
        feedback_id = await data.feedback()
        cloud_index = await data.index()
        local_index = await data.index(IndexType.LOCAL)
        await data.file(
            cloud_index,
            feedback_id,
            None,
            FileStatus.ENABLE,
            created_at=datetime(2026, 10, 1, tzinfo=timezone.utc),
        )
        file_id = uuid4().hex

        async with client as c:
            recorded = await c.put(
                f"{BASE_URL}/{local_index}/{file_id}/local",
                json=_local_body(feedbackId=feedback_id),
                headers=ADMIN,
            )
            assert recorded.status_code == 204
            assert await self._folder_of(c, feedback_id) == local_index

    async def test_deleted_local_reference_is_ignored(
        self, client: AsyncClient, data: Fixture
    ) -> None:
        """削除を記録したローカル参照は学習先に使わず、クラウドの学習先に戻ること"""
        feedback_id = await data.feedback()
        cloud_index = await data.index()
        local_index = await data.index(IndexType.LOCAL)
        await data.file(
            cloud_index,
            feedback_id,
            None,
            FileStatus.ENABLE,
            created_at=datetime.now(timezone.utc) - timedelta(days=60),
        )
        file_id = uuid4().hex
        url = f"{BASE_URL}/{local_index}/{file_id}/local"

        async with client as c:
            await c.put(url, json=_local_body(feedbackId=feedback_id), headers=ADMIN)
            deleted = await c.delete(
                url, params={"feedbackId": feedback_id}, headers=ADMIN
            )
            assert deleted.status_code == 204
            assert await self._folder_of(c, feedback_id) == cloud_index
