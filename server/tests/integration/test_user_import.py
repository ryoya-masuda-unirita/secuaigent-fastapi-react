import json
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.group import Group, GroupUser
from app.models.password_history import PasswordHistory
from app.models.tenant import Tenant
from app.models.user import User, UserRole
from app.models.user_import_job import UserImportJob, UserImportJobStatus
from app.services.user_import_service import REMOVED_COLUMN_CREATE_LOGIN_KEY_MESSAGE
from app.services.user_import_listener import UserImportListener
from sqlalchemy.ext.asyncio import AsyncSession
from collections.abc import Iterator


@pytest.fixture
async def import_tenant(session: AsyncSession) -> Tenant:
    """テスト用テナント"""
    tenant = Tenant(
        id="tenant-user-import-test",
        name="User Import Test Tenant",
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
    session.add(tenant)
    await session.commit()
    await session.refresh(tenant)
    return tenant


@pytest.fixture
async def other_tenant(session: AsyncSession) -> Tenant:
    """別テナント（テナント分離の確認用）"""
    tenant = Tenant(
        id="tenant-user-import-other",
        name="Other User Import Tenant",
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
    session.add(tenant)
    await session.commit()
    await session.refresh(tenant)
    return tenant


@pytest.fixture
async def import_admin_user(session: AsyncSession, import_tenant: Tenant) -> User:
    """インポートを実行する管理者ユーザー"""
    user = User(
        id=uuid4(),
        tenant_id=import_tenant.id,
        login_id="import-admin",
        name="Import Admin",
        role=UserRole.ADMIN,
        is_required_password_reset=False,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


@pytest.fixture
async def import_normal_user(session: AsyncSession, import_tenant: Tenant) -> User:
    """管理者ではない一般ユーザー"""
    user = User(
        id=uuid4(),
        tenant_id=import_tenant.id,
        login_id="import-user",
        name="Import User",
        role=UserRole.USER,
        is_required_password_reset=False,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


@pytest.fixture
def admin_headers(import_admin_user: User, import_tenant: Tenant) -> dict[str, str]:
    """管理者の認証ヘッダー"""
    token = create_access_token(import_admin_user.login_id, import_tenant.id)
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": import_tenant.id}


@pytest.fixture
def user_headers(import_normal_user: User, import_tenant: Tenant) -> dict[str, str]:
    """一般ユーザーの認証ヘッダー"""
    token = create_access_token(import_normal_user.login_id, import_tenant.id)
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": import_tenant.id}


@pytest.fixture
def client(override_get_session: None) -> AsyncClient:
    """テスト用の非同期 HTTP クライアント"""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class _FakeUserImportStorage:
    """S3実装の代わりに、アップロード内容をインメモリ辞書に保持するフェイク。"""

    def __init__(self) -> None:
        """空のインメモリストレージを作る"""
        self._objects: dict[str, bytes] = {}

    async def upload(
        self, tenant_id: str, file_id: str, filename: str, content: bytes
    ) -> str:
        """内容を保持して、ストレージ URL を返す

        Parameters
        ----------
        tenant_id : str
            テナントID
        file_id : str
            ファイルID
        filename : str
            ファイル名
        content : bytes
            保存する中身

        Returns
        -------
        str
            保存先を表す s3:// 形式のストレージ URL
        """
        storage_url = f"s3://test-bucket/{tenant_id}/{file_id}_{filename}"
        self._objects[storage_url] = content
        return storage_url

    async def download(self, storage_url: str) -> bytes:
        """ストレージ URL に対応する内容を返す

        Parameters
        ----------
        storage_url : str
            upload が返したストレージ URL

        Returns
        -------
        bytes
            保存されている中身
        """
        return self._objects[storage_url]

    async def delete(self, storage_url: str) -> None:
        """ストレージ URL に対応する内容を削除する（無ければ何もしない）

        Parameters
        ----------
        storage_url : str
            upload が返したストレージ URL
        """
        self._objects.pop(storage_url, None)


@pytest.fixture
def mock_user_import_infra() -> Iterator[list[str]]:
    """S3アップロード・SQS送信をモック化し、送信したメッセージ本文を記録する。"""
    fake_storage = _FakeUserImportStorage()
    sent_messages: list[str] = []

    async def _fake_send_import_message(
        import_job_id: str, tenant_id: str, storage_url: str
    ) -> None:
        """SQS へ送るメッセージ本文を組み立てて記録する

        Parameters
        ----------
        import_job_id : str
            インポートジョブID
        tenant_id : str
            テナントID
        storage_url : str
            アップロード済みファイルのストレージ URL
        """
        sent_messages.append(
            json.dumps(
                {
                    "importJobId": import_job_id,
                    "tenantId": tenant_id,
                    "storageUrl": storage_url,
                }
            )
        )

    with (
        patch(
            "app.services.user_import_service.get_user_import_file_storage",
            return_value=fake_storage,
        ),
        patch(
            "app.services.user_import_queue_service.UserImportQueueService"
            ".send_import_message",
            new=AsyncMock(side_effect=_fake_send_import_message),
        ),
        patch(
            "app.services.user_import_listener.get_user_import_file_storage",
            return_value=fake_storage,
        ),
    ):
        yield sent_messages


def _csv_file(
    content: str, filename: str = "users.csv"
) -> dict[str, tuple[str, bytes, str]]:
    """CSV アップロード用の multipart 送信内容を作る

    Parameters
    ----------
    content : str
        CSV の中身
    filename : str
        アップロードするファイル名

    Returns
    -------
    dict
        httpx の files 引数に渡す辞書
    """
    return {"file": (filename, content.encode(), "text/csv")}


class TestUserImport:
    """ユーザーインポート API のテスト"""

    async def test_import_users_creates_user_and_job(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        mock_user_import_infra: list[str],
    ) -> None:
        """CSVインポートの受付がPENDINGになり、キュー受信処理後にユーザーとCOMPLETEDのジョブが作成されること"""
        csv_content = (
            "login_id,name,password,role\nnew-import,New Import,Pass123!,USER\n"
        )

        async with client as c:
            response = await c.post(
                "/api/admin/users/import",
                headers=admin_headers,
                files=_csv_file(csv_content),
            )
            body = response.json()

            assert response.status_code == 200
            assert body["status"] == "PENDING"

            await UserImportListener.process_import_message(
                mock_user_import_infra[-1], session
            )

            detail = await c.get(
                f"/api/admin/users/import/{body['jobId']}", headers=admin_headers
            )

        created = (
            (await session.execute(select(User).where(User.login_id == "new-import")))  # type: ignore[arg-type]
            .scalars()
            .one()
        )
        assert created.name == "New Import"
        assert created.login_key_hash is None

        password_history_count = (
            await session.execute(
                select(func.count()).where(PasswordHistory.user_id == created.id)  # type: ignore[arg-type]
            )
        ).scalar_one()
        assert password_history_count == 1

        assert detail.status_code == 200
        assert detail.json()["status"] == "COMPLETED"
        assert detail.json()["fileName"] == "users.csv"

    async def test_import_users_updates_existing_user_without_password_change(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        import_tenant: Tenant,
        mock_user_import_infra: list[str],
    ) -> None:
        """既存ユーザーの更新時は名前・ロールのみ更新されパスワードは変更されないこと"""
        user = User(
            id=uuid4(),
            tenant_id=import_tenant.id,
            login_id="existing-import",
            name="Before",
            role=UserRole.USER,
            is_required_password_reset=False,
        )
        session.add(user)
        await session.flush()
        session.add(
            PasswordHistory(
                tenant_id=import_tenant.id,
                user_id=user.id,
                password=hash_password("OldPass123!"),
            )
        )
        await session.commit()

        csv_content = (
            "login_id,name,password,role\nexisting-import,After,NewPass123!,ADMIN\n"
        )
        async with client as c:
            response = await c.post(
                "/api/admin/users/import",
                headers=admin_headers,
                files=_csv_file(csv_content),
            )
            assert response.status_code == 200
            assert response.json()["status"] == "PENDING"

            await UserImportListener.process_import_message(
                mock_user_import_infra[-1], session
            )

        await session.refresh(user)
        assert user.name == "After"
        assert user.role == UserRole.ADMIN

        password_history_count = (
            await session.execute(
                select(func.count()).where(PasswordHistory.user_id == user.id)  # type: ignore[arg-type]
            )
        ).scalar_one()
        assert password_history_count == 1

    async def test_import_users_replaces_group_memberships(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        import_tenant: Tenant,
        mock_user_import_infra: list[str],
    ) -> None:
        """CSVのgroupIdsで既存のグループ所属がCSV指定の内容に置き換わること"""
        old_group = Group(tenant_id=import_tenant.id, name="Old Group")
        new_group = Group(tenant_id=import_tenant.id, name="New Group")
        user = User(
            id=uuid4(),
            tenant_id=import_tenant.id,
            login_id="group-import",
            name="Group Import",
            role=UserRole.USER,
            is_required_password_reset=False,
        )
        session.add_all([old_group, new_group, user])
        await session.commit()
        session.add(
            GroupUser(
                group_id=old_group.id,
                tenant_id=import_tenant.id,
                user_id=user.id,
            )
        )
        await session.commit()

        csv_content = (
            "login_id,name,password,role,groupIds\n"
            f"group-import,Group Updated,Pass123!,USER,{new_group.id}\n"
        )
        async with client as c:
            response = await c.post(
                "/api/admin/users/import",
                headers=admin_headers,
                files=_csv_file(csv_content),
            )
            assert response.status_code == 200
            assert response.json()["status"] == "PENDING"

            await UserImportListener.process_import_message(
                mock_user_import_infra[-1], session
            )

        group_ids = (
            (
                await session.execute(
                    select(GroupUser.group_id).where(GroupUser.user_id == user.id)  # type: ignore[call-overload]
                )
            )
            .scalars()
            .all()
        )
        assert group_ids == [new_group.id]

    async def test_import_users_returns_failed_job_for_invalid_csv(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        mock_user_import_infra: list[str],
    ) -> None:
        """必須カラムが欠けたCSVの場合、アップロード前検証の時点でジョブがFAILEDになりエラー内容が記録されること"""
        csv_content = "login_id,name,password\nmissing-role,Missing Role,Pass123!\n"

        async with client as c:
            response = await c.post(
                "/api/admin/users/import",
                headers=admin_headers,
                files=_csv_file(csv_content),
            )
            body = response.json()
            detail = await c.get(
                f"/api/admin/users/import/{body['jobId']}", headers=admin_headers
            )

        assert response.status_code == 200
        assert body["status"] == "FAILED"
        # バリデーションエラーで弾かれた場合、キューへの送信は行われないこと
        assert mock_user_import_infra == []

        assert detail.status_code == 200
        assert "必須カラム 'role' が存在しません" in detail.json()["errorDetails"]

    async def test_import_users_deletes_uploaded_file_when_queue_send_fails(
        self, client: AsyncClient, admin_headers: dict[str, str]
    ) -> None:
        """SQS送信が失敗した場合、アップロード済みファイルがS3上に孤立しないよう削除されること"""
        fake_storage = _FakeUserImportStorage()
        csv_content = (
            "login_id,name,password,role\nqueue-fail,Queue Fail,Pass123!,USER\n"
        )

        with (
            patch(
                "app.services.user_import_service.get_user_import_file_storage",
                return_value=fake_storage,
            ),
            patch(
                "app.services.user_import_queue_service.UserImportQueueService"
                ".send_import_message",
                new=AsyncMock(side_effect=RuntimeError("SQS is unreachable")),
            ),
        ):
            async with client as c:
                response = await c.post(
                    "/api/admin/users/import",
                    headers=admin_headers,
                    files=_csv_file(csv_content),
                )
                body = response.json()
                detail = await c.get(
                    f"/api/admin/users/import/{body['jobId']}", headers=admin_headers
                )

        assert response.status_code == 200
        assert body["status"] == "FAILED"
        assert "SQS is unreachable" in detail.json()["errorDetails"]
        # アップロードされたファイルがどこからも参照されないままS3上に残らないこと
        assert fake_storage._objects == {}

    async def test_general_user_cannot_import_users(
        self, client: AsyncClient, user_headers: dict[str, str]
    ) -> None:
        """一般ユーザーはユーザー一括インポートAPIを利用できないこと"""
        csv_content = "login_id,name,password,role\nblocked,Blocked,Pass123!,USER\n"

        async with client as c:
            response = await c.post(
                "/api/admin/users/import",
                headers=user_headers,
                files=_csv_file(csv_content),
            )

        assert response.status_code == 403

    async def test_import_users_rejects_removed_create_login_key_column(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        mock_user_import_infra: list[str],
    ) -> None:
        """廃止した createLoginKey 列があるCSVは、移植元と同じメッセージでジョブがFAILEDになること"""
        csv_content = (
            "login_id,name,password,role,createLoginKey\n"
            "with-column,With Column,Pass123!,USER,true\n"
        )
        async with client as c:
            response = await c.post(
                "/api/admin/users/import",
                headers=admin_headers,
                files=_csv_file(csv_content),
            )
            body = response.json()
            detail = await c.get(
                f"/api/admin/users/import/{body['jobId']}", headers=admin_headers
            )

        assert body["status"] == "FAILED"
        assert mock_user_import_infra == []
        assert REMOVED_COLUMN_CREATE_LOGIN_KEY_MESSAGE in detail.json()["errorDetails"]

    async def test_import_users_preserves_login_key_when_column_omitted(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        import_tenant: Tenant,
        mock_user_import_infra: list[str],
    ) -> None:
        """createLoginKey列がないCSVで既存ユーザーを更新してもlogin_keyが維持されること"""
        user = User(
            id=uuid4(),
            tenant_id=import_tenant.id,
            login_id="login-key-import",
            name="Before",
            role=UserRole.USER,
            login_key_hash="existing-login-key-hash",
            is_required_password_reset=False,
        )
        session.add(user)
        await session.commit()

        csv_content = (
            "login_id,name,password,role\nlogin-key-import,After,Pass123!,USER\n"
        )
        async with client as c:
            response = await c.post(
                "/api/admin/users/import",
                headers=admin_headers,
                files=_csv_file(csv_content),
            )
            assert response.status_code == 200
            assert response.json()["status"] == "PENDING"

            await UserImportListener.process_import_message(
                mock_user_import_infra[-1], session
            )

        await session.refresh(user)
        assert user.name == "After"
        assert user.login_key_hash == "existing-login-key-hash"

    async def test_import_users_records_row_error_for_duplicate_group_id_and_continues(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        import_tenant: Tenant,
        mock_user_import_infra: list[str],
    ) -> None:
        """行内でグループIDが重複していても他の行の処理は継続されること"""
        group = Group(tenant_id=import_tenant.id, name="Dup Group")
        session.add(group)
        await session.commit()

        csv_content = (
            "login_id,name,password,role,groupIds\n"
            "import-ok,Import Ok,Pass123!,USER,\n"
            f'import-dup,Import Dup,Pass123!,USER,"{group.id},{group.id}"\n'
        )
        async with client as c:
            response = await c.post(
                "/api/admin/users/import",
                headers=admin_headers,
                files=_csv_file(csv_content),
            )
            body = response.json()
            assert response.status_code == 200
            assert body["status"] == "PENDING"

            await UserImportListener.process_import_message(
                mock_user_import_infra[-1], session
            )

            detail = await c.get(
                f"/api/admin/users/import/{body['jobId']}", headers=admin_headers
            )

        assert detail.status_code == 200
        assert detail.json()["status"] == "COMPLETED"
        assert "行3" in detail.json()["errorDetails"]

        ok_user = (
            (await session.execute(select(User).where(User.login_id == "import-ok")))  # type: ignore[arg-type]
            .scalars()
            .one_or_none()
        )
        assert ok_user is not None

        dup_user = (
            (await session.execute(select(User).where(User.login_id == "import-dup")))  # type: ignore[arg-type]
            .scalars()
            .one_or_none()
        )
        assert dup_user is None

    async def test_get_import_job_returns_404_for_other_tenant(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        other_tenant: Tenant,
    ) -> None:
        """別テナントのインポートジョブは404になること"""
        job = UserImportJob(
            tenant_id=other_tenant.id,
            status=UserImportJobStatus.COMPLETED,
            file_name="other.csv",
        )
        session.add(job)
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/users/import/{job.id}", headers=admin_headers
            )

        assert response.status_code == 404
