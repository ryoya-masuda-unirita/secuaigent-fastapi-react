from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.file_storage import FileStorage, LocalFileStorage, get_file_storage
from app.core.security import create_access_token
from app.main import app
from app.models.assistant import Assistant, AssistantType, GroupAssistant
from app.models.file import File, FileStatus
from app.models.group import Group, GroupUser
from app.models.index import Index, IndexEndpoint, IndexGroup, IndexType
from app.models.message import Message, MessageFeedback, MessageRating
from app.models.room import Room
from app.models.tenant import Tenant
from app.models.tenant_endpoint import EndpointType, TenantEndpoint
from app.models.user import User, UserRole
from sqlalchemy.ext.asyncio import AsyncSession
from collections.abc import Iterator


@pytest.fixture
async def tenant(session: AsyncSession) -> Tenant:
    """テスト用テナント"""
    t = Tenant(
        id="tenant-indexes-test",
        name="Indexes Test Tenant",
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
    session.add(t)
    await session.commit()
    await session.refresh(t)
    return t


@pytest.fixture
async def admin_user(session: AsyncSession, tenant: Tenant) -> User:
    """テナント管理者"""
    u = User(
        id=uuid4(),
        tenant_id=tenant.id,
        login_id="index-admin",
        name="Admin",
        role=UserRole.ADMIN,
        is_required_password_reset=False,
    )
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


@pytest.fixture
async def group_admin_user(session: AsyncSession, tenant: Tenant) -> User:
    """テナント管理者ロールではないグループ管理者"""
    u = User(
        id=uuid4(),
        tenant_id=tenant.id,
        login_id="index-group-admin",
        name="GroupAdmin",
        role=UserRole.USER,
        is_required_password_reset=False,
    )
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


@pytest.fixture
async def member_user(session: AsyncSession, tenant: Tenant) -> User:
    """管理者権限もグループ管理者権限も持たない一般ユーザー"""
    u = User(
        id=uuid4(),
        tenant_id=tenant.id,
        login_id="index-member",
        name="Member",
        role=UserRole.USER,
        is_required_password_reset=False,
    )
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


@pytest.fixture
async def managed_group(
    session: AsyncSession, tenant: Tenant, group_admin_user: User
) -> Group:
    """group_admin_userがグループ内管理者として所属するグループ"""
    g = Group(tenant_id=tenant.id, name="ManagedGroup")
    session.add(g)
    await session.commit()
    await session.refresh(g)

    session.add(
        GroupUser(
            group_id=g.id,
            tenant_id=tenant.id,
            user_id=group_admin_user.id,
            is_admin=True,
        )
    )
    await session.commit()
    return g


@pytest.fixture
async def unmanaged_group(session: AsyncSession, tenant: Tenant) -> Group:
    """group_admin_userが管理しない別グループ"""
    g = Group(tenant_id=tenant.id, name="UnmanagedGroup")
    session.add(g)
    await session.commit()
    await session.refresh(g)
    return g


@pytest.fixture
async def tenant_endpoint_1(session: AsyncSession, tenant: Tenant) -> TenantEndpoint:
    """Azure OpenAIの埋め込みエンドポイント(1つ目)を登録して返す。"""
    e = TenantEndpoint(
        tenant_id=tenant.id,
        type=EndpointType.AZURE_OPENAI_EMBEDDING,
        endpoint_name="Embedding1",
        endpoint="https://example1.openai.azure.com",
        api_key="secret-key-1",
    )
    session.add(e)
    await session.commit()
    await session.refresh(e)
    return e


@pytest.fixture
async def tenant_endpoint_2(session: AsyncSession, tenant: Tenant) -> TenantEndpoint:
    """Azure OpenAIの埋め込みエンドポイント(2つ目)を登録して返す。"""
    e = TenantEndpoint(
        tenant_id=tenant.id,
        type=EndpointType.VDB,
        endpoint_name="Vdb1",
        endpoint="https://example2.vdb",
        api_key="secret-key-2",
    )
    session.add(e)
    await session.commit()
    await session.refresh(e)
    return e


@pytest.fixture
async def tenant_endpoint_local(
    session: AsyncSession, tenant: Tenant
) -> TenantEndpoint:
    """ローカルサーバーのエンドポイントを登録して返す。"""
    e = TenantEndpoint(
        tenant_id=tenant.id,
        type=EndpointType.LOCAL_SERVER,
        endpoint_name="Local1",
        endpoint="https://example.local",
        api_key="secret-key-local",
    )
    session.add(e)
    await session.commit()
    await session.refresh(e)
    return e


@pytest.fixture
async def saas_index(
    session: AsyncSession,
    tenant: Tenant,
    tenant_endpoint_1: TenantEndpoint,
    tenant_endpoint_2: TenantEndpoint,
) -> Index:
    """SAAS_GLOBALインデックス（グループ・アシスタント未紐付け）"""
    idx = Index(
        tenant_id=tenant.id,
        type=IndexType.SAAS_GLOBAL,
        name="SaaS Index",
        description="説明文",
    )
    session.add(idx)
    await session.commit()
    await session.refresh(idx)

    session.add(
        IndexEndpoint(
            index_id=idx.id, tenant_id=tenant.id, endpoint_id=tenant_endpoint_1.id
        )
    )
    session.add(
        IndexEndpoint(
            index_id=idx.id, tenant_id=tenant.id, endpoint_id=tenant_endpoint_2.id
        )
    )
    await session.commit()
    return idx


@pytest.fixture
async def group_linked_index(
    session: AsyncSession,
    tenant: Tenant,
    managed_group: Group,
    tenant_endpoint_1: TenantEndpoint,
    tenant_endpoint_2: TenantEndpoint,
) -> Index:
    """managed_groupに直接紐づくインデックス"""
    idx = Index(
        tenant_id=tenant.id,
        type=IndexType.SAAS_GLOBAL,
        name="Group Linked Index",
    )
    session.add(idx)
    await session.commit()
    await session.refresh(idx)

    session.add(
        IndexGroup(index_id=idx.id, tenant_id=tenant.id, group_id=managed_group.id)
    )
    await session.commit()
    return idx


@pytest.fixture
async def assistant_linked_index(
    session: AsyncSession,
    tenant: Tenant,
    managed_group: Group,
    tenant_endpoint_1: TenantEndpoint,
    tenant_endpoint_2: TenantEndpoint,
) -> Index:
    """managed_groupのアシスタントが使用するインデックス（グループへの直接紐付けなし）"""
    idx = Index(
        tenant_id=tenant.id,
        type=IndexType.SAAS_GLOBAL,
        name="Assistant Linked Index",
    )
    session.add(idx)
    await session.commit()
    await session.refresh(idx)

    a = Assistant(
        tenant_id=tenant.id,
        type=AssistantType.SAAS_RAG,
        name="RAG Assistant",
        index_id=idx.id,
        include_history=False,
    )
    session.add(a)
    await session.commit()
    await session.refresh(a)

    session.add(
        GroupAssistant(
            group_id=managed_group.id, tenant_id=tenant.id, assistant_id=a.id
        )
    )
    await session.commit()
    return idx


@pytest.fixture
async def unrelated_index(
    session: AsyncSession, tenant: Tenant, unmanaged_group: Group
) -> Index:
    """group_admin_userの管理範囲外のインデックス"""
    idx = Index(
        tenant_id=tenant.id,
        type=IndexType.SAAS_GLOBAL,
        name="Unrelated Index",
    )
    session.add(idx)
    await session.commit()
    await session.refresh(idx)

    session.add(
        IndexGroup(index_id=idx.id, tenant_id=tenant.id, group_id=unmanaged_group.id)
    )
    await session.commit()
    return idx


@pytest.fixture
async def local_index(
    session: AsyncSession, tenant: Tenant, tenant_endpoint_local: TenantEndpoint
) -> Index:
    """LOCALタイプのインデックス（追加学習400系テスト用）"""
    idx = Index(
        tenant_id=tenant.id,
        type=IndexType.LOCAL,
        name="Local Index",
        add="waha-add",
        delete="waha-delete",
        get="waha-get",
    )
    session.add(idx)
    await session.commit()
    await session.refresh(idx)

    session.add(
        IndexEndpoint(
            index_id=idx.id, tenant_id=tenant.id, endpoint_id=tenant_endpoint_local.id
        )
    )
    await session.commit()
    return idx


@pytest.fixture
def index_storage_root(tmp_path: Path) -> Path:
    """インデックスのファイルストレージ用の一時ディレクトリを返す。"""
    return tmp_path / "index-file-storage"


@pytest.fixture
def override_index_file_storage(index_storage_root: Path) -> Iterator[None]:
    """追加学習テストでファイルストレージを一時ディレクトリへ差し替える（実ストレージへは接続しない）"""

    def _get_storage() -> FileStorage:
        """差し替え用のファイルストレージを返す。

        Returns
        -------
        FileStorage
            一時ディレクトリを使うローカルファイルストレージ。
        """
        return LocalFileStorage(root=index_storage_root)

    app.dependency_overrides[get_file_storage] = _get_storage
    yield
    del app.dependency_overrides[get_file_storage]


@pytest.fixture
async def feedback_assistant(session: AsyncSession, tenant: Tenant) -> Assistant:
    """フィードバック紐付け用の最小限のアシスタント"""
    a = Assistant(
        tenant_id=tenant.id,
        type=AssistantType.SAAS_RAG,
        name="Feedback Assistant",
        include_history=False,
    )
    session.add(a)
    await session.commit()
    await session.refresh(a)
    return a


@pytest.fixture
async def feedback_room(
    session: AsyncSession,
    tenant: Tenant,
    feedback_assistant: Assistant,
    admin_user: User,
) -> Room:
    """フィードバック紐付け用の最小限のルーム"""
    room = Room(
        tenant_id=tenant.id,
        name="Feedback Room",
        default_assistant_id=feedback_assistant.id,
        user_id=admin_user.id,
    )
    session.add(room)
    await session.commit()
    await session.refresh(room)
    return room


@pytest.fixture
async def feedback_message(
    session: AsyncSession,
    tenant: Tenant,
    feedback_room: Room,
    feedback_assistant: Assistant,
) -> Message:
    """フィードバック紐付け用の最小限のメッセージ"""
    m = Message(
        tenant_id=tenant.id,
        room_id=feedback_room.id,
        assistant_id=feedback_assistant.id,
    )
    session.add(m)
    await session.commit()
    await session.refresh(m)
    return m


@pytest.fixture
async def message_feedback(
    session: AsyncSession, tenant: Tenant, feedback_message: Message, admin_user: User
) -> MessageFeedback:
    """追加学習のデータソースとするフィードバック"""
    fb = MessageFeedback(
        tenant_id=tenant.id,
        user_id=admin_user.id,
        message_id=feedback_message.id,
        rating=MessageRating.GOOD,
    )
    session.add(fb)
    await session.commit()
    await session.refresh(fb)
    return fb


def _headers(login_id: str, tenant_id: str) -> dict[str, str]:
    """認証ヘッダーとテナントIDヘッダーを組み立てる。

    Parameters
    ----------
    login_id : str
        ログインID。
    tenant_id : str
        テナントID。

    Returns
    -------
    dict[str, str]
        `Authorization` と `X-Tenant-ID` を含むヘッダー。
    """
    token = create_access_token(login_id, tenant_id)
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


@pytest.fixture
def admin_headers(admin_user: User, tenant: Tenant) -> dict[str, str]:
    """管理者のリクエスト用ヘッダーを返す。"""
    return _headers(admin_user.login_id, tenant.id)


@pytest.fixture
def group_admin_headers(group_admin_user: User, tenant: Tenant) -> dict[str, str]:
    """グループ管理者のリクエスト用ヘッダーを返す。"""
    return _headers(group_admin_user.login_id, tenant.id)


@pytest.fixture
def member_headers(member_user: User, tenant: Tenant) -> dict[str, str]:
    """一般メンバーのリクエスト用ヘッダーを返す。"""
    return _headers(member_user.login_id, tenant.id)


class RecordingFileStorage(LocalFileStorage):
    """削除の呼び出しを記録し、指定した URL の削除だけ失敗させるテスト用ストレージ。"""

    def __init__(self, root: Path, fail_urls: set[str] | None = None) -> None:
        """記録用のリストと、失敗させる URL を初期化する。

        Parameters
        ----------
        root : Path
            ファイルの保存先ディレクトリ。
        fail_urls : set[str] | None, optional
            `delete` で例外を送出させる `storage_url`。
        """
        super().__init__(root=root)
        self.deleted_urls: list[str] = []
        self.fail_urls: set[str] = fail_urls or set()

    async def delete(self, storage_url: str) -> None:
        """削除を記録してから、実際に削除する。失敗対象の URL なら例外を送出する。

        Parameters
        ----------
        storage_url : str
            削除対象の `storage_url`。

        Raises
        ------
        RuntimeError
            `fail_urls` に含まれる URL を削除しようとしたとき。
        """
        self.deleted_urls.append(storage_url)
        if storage_url in self.fail_urls:
            raise RuntimeError("storage unavailable")
        await super().delete(storage_url)


@pytest.fixture
def recording_storage(index_storage_root: Path) -> Iterator[RecordingFileStorage]:
    """削除を記録するストレージに差し替える（実ストレージへは接続しない）。"""
    storage = RecordingFileStorage(root=index_storage_root)
    app.dependency_overrides[get_file_storage] = lambda: storage
    yield storage
    del app.dependency_overrides[get_file_storage]


async def _add_file(
    session: AsyncSession,
    storage: RecordingFileStorage,
    tenant: Tenant,
    user: User,
    index: Index,
    name: str,
    status: FileStatus = FileStatus.ENABLE,
) -> File:
    """ストレージに実体を置き、対応する学習データの行を作る。

    Parameters
    ----------
    session : AsyncSession
        テスト用の DB セッション。
    storage : RecordingFileStorage
        実体を置くストレージ。
    tenant : Tenant
        所属テナント。
    user : User
        登録者。
    index : Index
        所属するフォルダ。
    name : str
        ファイル名。
    status : FileStatus, optional
        学習データの状態。

    Returns
    -------
    File
        保存した学習データ。
    """
    file = File(
        tenant_id=tenant.id,
        name=name,
        status=status,
        user_id=user.id,
        index_id=index.id,
    )
    file.storage_url = await storage.upload(tenant.id, file.id, name, b"content")
    session.add(file)
    await session.commit()
    return file


def _stored_path(file: File) -> Path:
    """`storage_url`（`file://` スキーム）から、実体のパスを返す。

    Parameters
    ----------
    file : File
        学習データ。

    Returns
    -------
    Path
        実体のパス。
    """
    assert file.storage_url is not None
    return Path(file.storage_url.removeprefix("file://"))


@pytest.fixture
def client(override_get_session: None) -> AsyncClient:
    """DBセッションを差し替えたテスト用のHTTPクライアントを返す。"""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
class TestIndexRouter:
    """インデックスAPIのテスト。"""

    class TestList:
        """GET /api/admin/indexes"""

        async def test_list_all_indexes_for_tenant_admin(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            saas_index: Index,
            unrelated_index: Index,
        ) -> None:
            """テナント管理者は全インデックスを取得できること"""
            async with client as c:
                response = await c.get("/api/admin/indexes", headers=admin_headers)

            assert response.status_code == 200
            body = response.json()
            assert body["totalElements"] == 2

        async def test_list_filters_by_search_text(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            saas_index: Index,
            unrelated_index: Index,
        ) -> None:
            """検索文字列でname/descriptionの部分一致絞り込みができること"""
            async with client as c:
                response = await c.get(
                    "/api/admin/indexes",
                    params={"searchText": "SaaS"},
                    headers=admin_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert body["totalElements"] == 1
            assert body["content"][0]["id"] == saas_index.id

        async def test_list_filters_by_group_id_as_tenant_admin(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            group_linked_index: Index,
            unrelated_index: Index,
            managed_group: Group,
        ) -> None:
            """テナント管理者はgroupId指定で該当グループ紐付けのインデックスのみ取得できること"""
            async with client as c:
                response = await c.get(
                    "/api/admin/indexes",
                    params={"groupId": managed_group.id},
                    headers=admin_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert body["totalElements"] == 1
            assert body["content"][0]["id"] == group_linked_index.id

        async def test_list_filters_by_group_id_as_group_admin(
            self,
            client: AsyncClient,
            group_admin_headers: dict[str, str],
            group_linked_index: Index,
            managed_group: Group,
        ) -> None:
            """グループ管理者は自分が管理するグループIDで絞り込めること"""
            async with client as c:
                response = await c.get(
                    "/api/admin/indexes",
                    params={"groupId": managed_group.id},
                    headers=group_admin_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert body["totalElements"] == 1
            assert body["content"][0]["id"] == group_linked_index.id

        async def test_list_returns_empty_when_group_admin_has_no_access_to_group(
            self,
            client: AsyncClient,
            group_admin_headers: dict[str, str],
            unrelated_index: Index,
            unmanaged_group: Group,
            managed_group: Group,
        ) -> None:
            """グループ管理者が自分の管理外のgroupIdを指定すると空ページが返ること

            `managed_group`は`require_admin_or_group_admin`（いずれかのグループの管理者であればアクセス可）を
            通過させるために必要（group_admin_userがどのグループの管理者でもないと403で弾かれ、
            本来テストしたい「管理外グループのgroupId指定」の分岐まで到達できないため）。
            """
            async with client as c:
                response = await c.get(
                    "/api/admin/indexes",
                    params={"groupId": unmanaged_group.id},
                    headers=group_admin_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert body["totalElements"] == 0
            assert body["content"] == []

        async def test_group_admin_scoped_to_managed_group_and_assistant_indexes(
            self,
            client: AsyncClient,
            group_admin_headers: dict[str, str],
            group_linked_index: Index,
            assistant_linked_index: Index,
            unrelated_index: Index,
        ) -> None:
            """groupId未指定時、グループ管理者は管理グループ直接紐付け∪アシスタント経由のインデックスのみ見えること"""
            async with client as c:
                response = await c.get(
                    "/api/admin/indexes", headers=group_admin_headers
                )

            assert response.status_code == 200
            body = response.json()
            ids = {item["id"] for item in body["content"]}
            assert ids == {group_linked_index.id, assistant_linked_index.id}
            assert body["totalElements"] == 2

        async def test_normal_user_returns_403(
            self, client: AsyncClient, member_headers: dict[str, str]
        ) -> None:
            """管理者権限もグループ管理者権限もない一般ユーザーは403になること"""
            async with client as c:
                response = await c.get("/api/admin/indexes", headers=member_headers)

            assert response.status_code == 403

    class TestGet:
        """GET /api/admin/indexes/{id}"""

        async def test_get_index_by_id(
            self, client: AsyncClient, admin_headers: dict[str, str], saas_index: Index
        ) -> None:
            """存在するインデックスの詳細を取得できること"""
            async with client as c:
                response = await c.get(
                    f"/api/admin/indexes/{saas_index.id}", headers=admin_headers
                )

            assert response.status_code == 200
            body = response.json()
            assert body["id"] == saas_index.id
            assert body["name"] == "SaaS Index"
            assert len(body["tenantEndpoints"]) == 2

        async def test_get_index_not_found_returns_404(
            self, client: AsyncClient, admin_headers: dict[str, str]
        ) -> None:
            """存在しないインデックスIDを指定すると404になること"""
            async with client as c:
                response = await c.get(
                    "/api/admin/indexes/nonexistent-id", headers=admin_headers
                )

            assert response.status_code == 404

        async def test_get_index_out_of_scope_returns_404_for_group_admin(
            self,
            client: AsyncClient,
            group_admin_headers: dict[str, str],
            unrelated_index: Index,
            managed_group: Group,
        ) -> None:
            """グループ管理者が可視範囲外のインデックスIDを指定すると404になること

            `managed_group`は`require_admin_or_group_admin`を通過させるために必要
            （どのグループの管理者でもないと403で弾かれるため）。
            """
            async with client as c:
                response = await c.get(
                    f"/api/admin/indexes/{unrelated_index.id}",
                    headers=group_admin_headers,
                )

            assert response.status_code == 404

    class TestCreate:
        """POST /api/admin/indexes"""

        async def test_create_saas_index(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            tenant_endpoint_1: TenantEndpoint,
            tenant_endpoint_2: TenantEndpoint,
        ) -> None:
            """SAAS_GLOBALインデックスをエンドポイント2件で作成できること"""
            payload = {
                "name": "New SaaS Index",
                "description": "desc",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id, tenant_endpoint_2.id],
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 200
            body = response.json()
            assert body["name"] == "New SaaS Index"
            assert len(body["tenantEndpoints"]) == 2

        async def test_create_saas_index_invalid_endpoint_count_raises_error(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            tenant_endpoint_1: TenantEndpoint,
        ) -> None:
            """SAAS_GLOBALでエンドポイントが2件でない場合400になること"""
            payload = {
                "name": "Bad Index",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id],
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 400

        async def test_create_saas_index_over_limit_raises_error(
            self,
            client: AsyncClient,
            session: AsyncSession,
            tenant: Tenant,
            admin_headers: dict[str, str],
            tenant_endpoint_1: TenantEndpoint,
            tenant_endpoint_2: TenantEndpoint,
        ) -> None:
            """既存SAAS_GLOBALインデックスが15件あるテナントでは新規作成が400になること"""
            for i in range(15):
                idx = Index(
                    tenant_id=tenant.id, type=IndexType.SAAS_GLOBAL, name=f"Index{i}"
                )
                session.add(idx)
            await session.commit()

            payload = {
                "name": "Over Limit Index",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id, tenant_endpoint_2.id],
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 400
            assert "15個" in response.json()["message"]

        async def test_create_local_index(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            tenant_endpoint_local: TenantEndpoint,
        ) -> None:
            """LOCALインデックスをエンドポイント1件・Waha!サービスID指定ありで作成できること"""
            payload = {
                "name": "New Local Index",
                "type": "LOCAL",
                "endpointIds": [tenant_endpoint_local.id],
                "add": "add-service",
                "delete": "delete-service",
                "get": "get-service",
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 200
            body = response.json()
            assert body["type"] == "LOCAL"
            assert body["add"] == "add-service"

        async def test_create_local_index_invalid_endpoint_count_raises_error(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            tenant_endpoint_local: TenantEndpoint,
            tenant_endpoint_1: TenantEndpoint,
        ) -> None:
            """LOCALでエンドポイントが1件でない場合400になること"""
            payload = {
                "name": "Bad Local Index",
                "type": "LOCAL",
                "endpointIds": [tenant_endpoint_local.id, tenant_endpoint_1.id],
                "add": "a",
                "delete": "d",
                "get": "g",
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 400

        async def test_create_local_index_missing_waha_service_id_raises_error(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            tenant_endpoint_local: TenantEndpoint,
        ) -> None:
            """LOCALでget/add/deleteのいずれかが空の場合400になること"""
            payload = {
                "name": "Bad Local Index",
                "type": "LOCAL",
                "endpointIds": [tenant_endpoint_local.id],
                "add": "a",
                "delete": "d",
                "get": "",
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 400

        async def test_create_description_too_long_raises_error(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            tenant_endpoint_1: TenantEndpoint,
            tenant_endpoint_2: TenantEndpoint,
        ) -> None:
            """descriptionが256文字以上の場合400になること"""
            payload = {
                "name": "Long Desc Index",
                "description": "a" * 256,
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id, tenant_endpoint_2.id],
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 400

        async def test_create_unknown_endpoint_id_raises_error(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            tenant_endpoint_1: TenantEndpoint,
        ) -> None:
            """存在しないテナントエンドポイントIDを指定すると404になること"""
            payload = {
                "name": "Bad Endpoint Index",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id, "nonexistent-endpoint"],
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 404
            assert "テナントエンドポイント" in response.json()["message"]

        async def test_create_unknown_group_id_raises_error(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            tenant_endpoint_1: TenantEndpoint,
            tenant_endpoint_2: TenantEndpoint,
        ) -> None:
            """存在しないグループIDを指定すると404になること"""
            payload = {
                "name": "Bad Group Index",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id, tenant_endpoint_2.id],
                "groupIds": ["nonexistent-group"],
            }
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes", json=payload, headers=admin_headers
                )

            assert response.status_code == 404
            assert "グループ" in response.json()["message"]

    class TestUpdate:
        """PATCH /api/admin/indexes/{id}"""

        async def test_update_index_replaces_all_fields(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            saas_index: Index,
            tenant_endpoint_1: TenantEndpoint,
            managed_group: Group,
        ) -> None:
            """更新リクエストで全フィールドが置換されること（groupIds/endpointIdsの完全置換を含む）"""
            payload = {
                "name": "Updated Name",
                "description": "updated desc",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id],
                "groupIds": [managed_group.id],
            }
            # SAAS_GLOBALはエンドポイント2件必須のため、更新用に2件目のエンドポイントを用意
            second_endpoint = TenantEndpoint(
                tenant_id=saas_index.tenant_id,
                type=EndpointType.VDB,
                endpoint_name="Second",
                endpoint="https://second.example",
                api_key="key",
            )
            session.add(second_endpoint)
            await session.commit()
            await session.refresh(second_endpoint)
            payload["endpointIds"].append(second_endpoint.id)  # type: ignore[attr-defined]

            async with client as c:
                response = await c.patch(
                    f"/api/admin/indexes/{saas_index.id}",
                    json=payload,
                    headers=admin_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert body["name"] == "Updated Name"
            assert body["description"] == "updated desc"
            assert body["groupIds"] == [managed_group.id]
            assert {e["id"] for e in body["tenantEndpoints"]} == {
                tenant_endpoint_1.id,
                second_endpoint.id,
            }

        async def test_update_skips_saas_limit_check(
            self,
            client: AsyncClient,
            session: AsyncSession,
            tenant: Tenant,
            admin_headers: dict[str, str],
            saas_index: Index,
            tenant_endpoint_1: TenantEndpoint,
            tenant_endpoint_2: TenantEndpoint,
        ) -> None:
            """既存15件のテナントでも既存インデックスの更新は上限チェックの対象外であること"""
            for i in range(15):
                idx = Index(
                    tenant_id=tenant.id, type=IndexType.SAAS_GLOBAL, name=f"Index{i}"
                )
                session.add(idx)
            await session.commit()

            payload = {
                "name": "Updated Under Limit Check",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id, tenant_endpoint_2.id],
            }
            async with client as c:
                response = await c.patch(
                    f"/api/admin/indexes/{saas_index.id}",
                    json=payload,
                    headers=admin_headers,
                )

            assert response.status_code == 200

        async def test_update_by_group_admin_within_scope_succeeds(
            self,
            client: AsyncClient,
            group_admin_headers: dict[str, str],
            group_linked_index: Index,
            managed_group: Group,
            tenant_endpoint_1: TenantEndpoint,
            tenant_endpoint_2: TenantEndpoint,
        ) -> None:
            """グループ管理者は自分の管理範囲内のインデックスを更新できること"""
            payload = {
                "name": "Updated By Group Admin",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id, tenant_endpoint_2.id],
                "groupIds": [managed_group.id],
            }
            async with client as c:
                response = await c.patch(
                    f"/api/admin/indexes/{group_linked_index.id}",
                    json=payload,
                    headers=group_admin_headers,
                )

            assert response.status_code == 200
            assert response.json()["name"] == "Updated By Group Admin"

        async def test_update_by_group_admin_out_of_scope_returns_404(
            self,
            client: AsyncClient,
            group_admin_headers: dict[str, str],
            unrelated_index: Index,
            managed_group: Group,
            tenant_endpoint_1: TenantEndpoint,
            tenant_endpoint_2: TenantEndpoint,
        ) -> None:
            """グループ管理者は自分の管理範囲外のインデックスを更新できず404になること

            `managed_group`は`require_admin_or_group_admin`を通過させるために必要。
            """
            payload = {
                "name": "Should Not Update",
                "type": "SAAS_GLOBAL",
                "endpointIds": [tenant_endpoint_1.id, tenant_endpoint_2.id],
            }
            async with client as c:
                response = await c.patch(
                    f"/api/admin/indexes/{unrelated_index.id}",
                    json=payload,
                    headers=group_admin_headers,
                )

            assert response.status_code == 404

    class TestDelete:
        """DELETE /api/admin/indexes/{id}"""

        async def test_delete_index_cascades_junction_tables(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            saas_index: Index,
        ) -> None:
            """インデックス削除時にindexes_endpoints・indexes_groupsの関連行もCASCADE削除されること"""
            async with client as c:
                response = await c.delete(
                    f"/api/admin/indexes/{saas_index.id}", headers=admin_headers
                )

            assert response.status_code == 204

            remaining = (
                (
                    await session.execute(
                        select(IndexEndpoint).where(
                            IndexEndpoint.index_id == saas_index.id  # type: ignore[arg-type]
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert remaining == []

        async def test_delete_nonexistent_index_is_idempotent(
            self, client: AsyncClient, admin_headers: dict[str, str]
        ) -> None:
            """存在しないインデックスIDを削除しても204が返ること（冪等）"""
            async with client as c:
                response = await c.delete(
                    "/api/admin/indexes/nonexistent-id", headers=admin_headers
                )

            assert response.status_code == 204

        async def test_delete_index_removes_stored_files_and_rows(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            tenant: Tenant,
            admin_user: User,
            saas_index: Index,
            recording_storage: RecordingFileStorage,
        ) -> None:
            """フォルダを削除すると、中の学習データのストレージの実体と行がすべて消えること"""
            files = [
                await _add_file(
                    session, recording_storage, tenant, admin_user, saas_index, name
                )
                for name in ("a.txt", "b.txt")
            ]
            paths = [_stored_path(f) for f in files]
            assert all(path.exists() for path in paths)

            async with client as c:
                response = await c.delete(
                    f"/api/admin/indexes/{saas_index.id}", headers=admin_headers
                )

            assert response.status_code == 204
            assert not any(path.exists() for path in paths)
            session.expire_all()
            rows = (await session.execute(select(File))).scalars().all()
            assert rows == []
            assert await session.get(Index, saas_index.id) is None

        async def test_delete_index_skips_logically_deleted_files(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            tenant: Tenant,
            admin_user: User,
            saas_index: Index,
            recording_storage: RecordingFileStorage,
        ) -> None:
            """論理削除済み（DELETED）の学習データは、ストレージに問い合わせず、行はフォルダと一緒に消えること"""
            enabled = await _add_file(
                session, recording_storage, tenant, admin_user, saas_index, "ok.txt"
            )
            deleted = await _add_file(
                session,
                recording_storage,
                tenant,
                admin_user,
                saas_index,
                "gone.txt",
                FileStatus.DELETED,
            )
            assert enabled.storage_url is not None
            assert deleted.storage_url is not None
            # 論理削除のときにストレージの実体は消し済みで、もう一度消しに行くと失敗する想定
            recording_storage.fail_urls.add(deleted.storage_url)

            async with client as c:
                response = await c.delete(
                    f"/api/admin/indexes/{saas_index.id}", headers=admin_headers
                )

            assert response.status_code == 204
            assert recording_storage.deleted_urls == [enabled.storage_url]
            session.expire_all()
            assert (await session.execute(select(File))).scalars().all() == []

        async def test_delete_index_keeps_index_when_storage_fails(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            tenant: Tenant,
            admin_user: User,
            saas_index: Index,
            recording_storage: RecordingFileStorage,
        ) -> None:
            """途中でストレージの削除に失敗したら、フォルダは残り、消せた分だけが確定していること"""
            files = [
                await _add_file(
                    session, recording_storage, tenant, admin_user, saas_index, name
                )
                for name in ("a.txt", "b.txt", "c.txt")
            ]
            # expire_all のあとに属性を読めないため、先に ID とパスを取り出しておく
            paths = {f.id: _stored_path(f) for f in files}
            index_id = saas_index.id
            failing = files[1]
            assert failing.storage_url is not None
            failing_id = failing.id
            recording_storage.fail_urls.add(failing.storage_url)

            async with client as c:
                with pytest.raises(RuntimeError, match="storage unavailable"):
                    await c.delete(
                        f"/api/admin/indexes/{index_id}", headers=admin_headers
                    )

            session.expire_all()
            assert await session.get(Index, index_id) is not None
            remaining_ids = {
                f.id for f in (await session.execute(select(File))).scalars().all()
            }
            # 失敗した 1 件は、行も実体も残る
            assert failing_id in remaining_ids
            # 行が残っているものは実体も残り、行が消えたものは実体も消えている（ずれていない）
            for file_id, path in paths.items():
                assert path.exists() == (file_id in remaining_ids)

        async def test_delete_index_retry_after_failure_removes_rest(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            tenant: Tenant,
            admin_user: User,
            saas_index: Index,
            recording_storage: RecordingFileStorage,
        ) -> None:
            """失敗のあとにもう一度削除すると、残りが消えて、フォルダも消えること"""
            file = await _add_file(
                session, recording_storage, tenant, admin_user, saas_index, "a.txt"
            )
            assert file.storage_url is not None
            recording_storage.fail_urls.add(file.storage_url)
            async with client as c:
                with pytest.raises(RuntimeError):
                    await c.delete(
                        f"/api/admin/indexes/{saas_index.id}", headers=admin_headers
                    )
                recording_storage.fail_urls.clear()
                response = await c.delete(
                    f"/api/admin/indexes/{saas_index.id}", headers=admin_headers
                )

            assert response.status_code == 204
            assert not _stored_path(file).exists()
            session.expire_all()
            assert await session.get(Index, saas_index.id) is None

        async def test_delete_local_index_does_not_touch_storage(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            tenant: Tenant,
            admin_user: User,
            local_index: Index,
            recording_storage: RecordingFileStorage,
        ) -> None:
            """LOCAL 型のフォルダは、ストレージに触れず、フォルダの行だけが消えること"""
            file = await _add_file(
                session, recording_storage, tenant, admin_user, local_index, "a.txt"
            )

            async with client as c:
                response = await c.delete(
                    f"/api/admin/indexes/{local_index.id}", headers=admin_headers
                )

            assert response.status_code == 204
            assert recording_storage.deleted_urls == []
            assert _stored_path(file).exists()
            session.expire_all()
            assert await session.get(Index, local_index.id) is None

        async def test_delete_by_group_admin_out_of_scope_keeps_files(
            self,
            client: AsyncClient,
            session: AsyncSession,
            group_admin_headers: dict[str, str],
            tenant: Tenant,
            admin_user: User,
            saas_index: Index,
            group_linked_index: Index,
            recording_storage: RecordingFileStorage,
        ) -> None:
            """グループ管理者が管理範囲外のフォルダを削除しようとしても、ストレージの実体は消えないこと"""
            file = await _add_file(
                session, recording_storage, tenant, admin_user, saas_index, "a.txt"
            )

            async with client as c:
                response = await c.delete(
                    f"/api/admin/indexes/{saas_index.id}",
                    headers=group_admin_headers,
                )

            assert response.status_code == 404
            assert recording_storage.deleted_urls == []
            assert _stored_path(file).exists()

        async def test_delete_by_group_admin_within_scope_succeeds(
            self,
            client: AsyncClient,
            group_admin_headers: dict[str, str],
            group_linked_index: Index,
        ) -> None:
            """グループ管理者は自分の管理範囲内のインデックスを削除できること"""
            async with client as c:
                response = await c.delete(
                    f"/api/admin/indexes/{group_linked_index.id}",
                    headers=group_admin_headers,
                )

            assert response.status_code == 204

        async def test_delete_by_group_admin_out_of_scope_returns_404(
            self,
            client: AsyncClient,
            group_admin_headers: dict[str, str],
            unrelated_index: Index,
            managed_group: Group,
        ) -> None:
            """グループ管理者は自分の管理範囲外のインデックスを削除できず404になること

            `managed_group`は`require_admin_or_group_admin`を通過させるために必要。
            削除されず残っていること自体は本テストでは検証しないが、404であることから
            `IndexRepository.delete`が呼ばれていないことが分かる。
            """
            async with client as c:
                response = await c.delete(
                    f"/api/admin/indexes/{unrelated_index.id}",
                    headers=group_admin_headers,
                )

            assert response.status_code == 404

    class TestSync:
        """POST /api/admin/indexes/{id}/sync"""

        async def test_sync_always_returns_bad_request(
            self, client: AsyncClient, admin_headers: dict[str, str], saas_index: Index
        ) -> None:
            """同期APIは常に400（ローカルAPIサーバ限定機能）を返すこと"""
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/sync", headers=admin_headers
                )

            assert response.status_code == 400
            assert (
                response.json()["message"]
                == "ファイル一括同期機能はローカルAPIサーバしか対応していません。"
            )

    class TestAdditionalLearning:
        """POST /api/admin/indexes/{id}/additionalLearning"""

        async def test_neither_feedback_id_nor_room_id_raises_error(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            saas_index: Index,
            override_index_file_storage: None,
        ) -> None:
            """feedbackId・roomIdどちらも未指定だと400になること"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data={},
                    headers=admin_headers,
                )

            assert response.status_code == 400
            assert (
                response.json()["message"]
                == "追加学習のデータソースが正しく指定されていません。"
            )

        async def test_both_feedback_id_and_room_id_raises_error(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            saas_index: Index,
            override_index_file_storage: None,
        ) -> None:
            """feedbackId・roomIdを両方指定すると400になること"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"feedbackId": "some-feedback-id", "roomId": "some-room-id"}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 400
            assert (
                response.json()["message"]
                == "追加学習のデータソースが正しく指定されていません。"
            )

        async def test_create_file_with_feedback_id(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            saas_index: Index,
            message_feedback: MessageFeedback,
            override_index_file_storage: None,
        ) -> None:
            """feedbackId指定で追加学習ファイルが作成されること"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"feedbackId": message_feedback.id}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 204

            created = (
                (
                    await session.execute(
                        select(File).where(File.feedback_id == message_feedback.id)  # type: ignore[arg-type]
                    )
                )
                .scalars()
                .first()
            )
            assert created is not None
            assert created.name == f"追加学習_{message_feedback.id}.md"
            assert created.reference == f"フィードバック_{message_feedback.id}"
            assert created.display_name == "フィードバック学習"
            assert created.index_id == saas_index.id

        async def test_update_message_feedback_index_id(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            saas_index: Index,
            message_feedback: MessageFeedback,
            override_index_file_storage: None,
        ) -> None:
            """feedbackId指定後に対象MessageFeedbackのindex_idが更新されること"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"feedbackId": message_feedback.id}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 204

            await session.refresh(message_feedback)
            assert message_feedback.index_id == saas_index.id

        async def test_create_file_with_room_id(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            saas_index: Index,
            feedback_room: Room,
            override_index_file_storage: None,
        ) -> None:
            """roomId指定で追加学習ファイルが作成されること"""
            room_id = feedback_room.id
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"roomId": room_id}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 204

            created = (
                (await session.execute(select(File).where(File.room_id == room_id)))  # type: ignore[arg-type]
                .scalars()
                .first()
            )
            assert created is not None
            assert created.name == f"追加学習_ルーム_{room_id}.md"
            # 移植元同様、roomId指定時もreferenceの接頭辞は「フィードバック_」のまま
            assert created.reference == f"フィードバック_{room_id}"

        async def test_include_file_returns_learned_file(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            saas_index: Index,
            feedback_room: Room,
            override_index_file_storage: None,
        ) -> None:
            """includeFile=true のとき、追加学習したファイルの情報を200で返すこと"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    params={"includeFile": "true"},
                    files=files,
                    data={"roomId": feedback_room.id},
                    headers=admin_headers,
                )

            assert response.status_code == 200
            body = response.json()
            assert set(body) == {"id", "indexId", "createdAt", "status"}
            assert body["indexId"] == saas_index.id
            assert body["status"] == "ENABLE"

        async def test_nonexistent_feedback_id_raises_404(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            saas_index: Index,
            override_index_file_storage: None,
        ) -> None:
            """存在しないfeedbackIdを指定すると404になること（ファイルは作成されない）"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"feedbackId": "nonexistent-feedback-id"}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 404

        async def test_nonexistent_room_id_raises_404(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            saas_index: Index,
            override_index_file_storage: None,
        ) -> None:
            """存在しないroomIdを指定すると404になること（ファイルは作成されない）"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"roomId": "nonexistent-room-id"}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 404

        async def test_other_tenant_feedback_id_raises_404(
            self,
            client: AsyncClient,
            session: AsyncSession,
            admin_headers: dict[str, str],
            saas_index: Index,
            unrelated_index: Index,
        ) -> None:
            """他テナントのfeedbackIdを指定すると404になり、テナントをまたいで紐付かないこと

            `files.feedback_id`は`message_feedbacks.id`への単一列FK（テナント条件を含まない）
            のため、テナントスコープでの事前存在確認を行わないと他テナントのフィードバックへ
            黙って紐付いてしまう懸念がある（回帰確認）。
            """
            other_tenant = Tenant(
                id="tenant-indexes-test-other",
                name="Other Tenant",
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
            session.add(other_tenant)
            await session.commit()
            await session.refresh(other_tenant)

            other_user = User(
                id=uuid4(),
                tenant_id=other_tenant.id,
                login_id="other-tenant-admin",
                name="OtherAdmin",
                role=UserRole.ADMIN,
                is_required_password_reset=False,
            )
            other_assistant = Assistant(
                tenant_id=other_tenant.id,
                type=AssistantType.SAAS_RAG,
                name="Other Assistant",
                include_history=False,
            )
            session.add_all([other_user, other_assistant])
            await session.commit()
            await session.refresh(other_user)
            await session.refresh(other_assistant)

            other_room = Room(
                tenant_id=other_tenant.id,
                name="Other Room",
                default_assistant_id=other_assistant.id,
                user_id=other_user.id,
            )
            session.add(other_room)
            await session.commit()
            await session.refresh(other_room)

            other_message = Message(
                tenant_id=other_tenant.id,
                room_id=other_room.id,
                assistant_id=other_assistant.id,
            )
            session.add(other_message)
            await session.commit()
            await session.refresh(other_message)

            other_feedback = MessageFeedback(
                tenant_id=other_tenant.id,
                user_id=other_user.id,
                message_id=other_message.id,
                rating=MessageRating.GOOD,
            )
            session.add(other_feedback)
            await session.commit()
            await session.refresh(other_feedback)

            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"feedbackId": other_feedback.id}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 404

            created = (
                (
                    await session.execute(
                        select(File).where(File.feedback_id == other_feedback.id)  # type: ignore[arg-type]
                    )
                )
                .scalars()
                .first()
            )
            assert created is None

            await session.refresh(other_feedback)
            assert other_feedback.index_id is None

        async def test_index_not_found_raises_404(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            override_index_file_storage: None,
        ) -> None:
            """存在しないindex_idを指定すると404になること"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"feedbackId": "some-feedback-id"}
            async with client as c:
                response = await c.post(
                    "/api/admin/indexes/nonexistent-index/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 404

        async def test_local_index_raises_bad_request(
            self,
            client: AsyncClient,
            admin_headers: dict[str, str],
            local_index: Index,
            override_index_file_storage: None,
        ) -> None:
            """LOCALタイプのインデックスを指定すると400になること"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"feedbackId": "some-feedback-id"}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{local_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=admin_headers,
                )

            assert response.status_code == 400
            assert (
                response.json()["message"]
                == "ローカルAPIサーバへのリクエストを処理できません。"
            )

        async def test_member_user_forbidden(
            self,
            client: AsyncClient,
            member_headers: dict[str, str],
            saas_index: Index,
            override_index_file_storage: None,
        ) -> None:
            """一般ユーザーは追加学習APIを呼べないこと"""
            files = {"content": ("learn.md", b"content", "text/markdown")}
            data = {"feedbackId": "some-feedback-id"}
            async with client as c:
                response = await c.post(
                    f"/api/admin/indexes/{saas_index.id}/additionalLearning",
                    files=files,
                    data=data,
                    headers=member_headers,
                )

            assert response.status_code == 403


@pytest.mark.asyncio
class TestListIndexesSort:
    """GET /api/admin/indexes の並べ替え（Issue #225）"""

    async def test_sort_by_name_reverses_rows_with_same_name(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
    ) -> None:
        """同名のインデックスがあっても昇順と降順で並びが完全に反転すること"""
        session.add_all(
            [
                Index(tenant_id=tenant.id, type=IndexType.SAAS_GLOBAL, name="Same")
                for _ in range(3)
            ]
        )
        await session.commit()

        async with client as c:
            asc_res = await c.get(
                "/api/admin/indexes", headers=admin_headers, params={"sort": "name,asc"}
            )
            desc_res = await c.get(
                "/api/admin/indexes",
                headers=admin_headers,
                params={"sort": "name,desc"},
            )

        assert asc_res.status_code == 200
        assert desc_res.status_code == 200
        asc_ids = [i["id"] for i in asc_res.json()["content"]]
        desc_ids = [i["id"] for i in desc_res.json()["content"]]
        assert len(asc_ids) == 3
        assert desc_ids == list(reversed(asc_ids))

    async def test_sort_direction_is_case_insensitive(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
    ) -> None:
        """ソート方向を大文字(DESC)で指定しても降順になること"""
        session.add_all(
            [
                Index(tenant_id=tenant.id, type=IndexType.SAAS_GLOBAL, name=name)
                for name in ["alpha", "zulu"]
            ]
        )
        await session.commit()

        async with client as c:
            response = await c.get(
                "/api/admin/indexes",
                headers=admin_headers,
                params={"sort": "name,DESC"},
            )

        assert response.status_code == 200
        assert [i["name"] for i in response.json()["content"]] == ["zulu", "alpha"]
