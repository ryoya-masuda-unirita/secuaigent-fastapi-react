"""フィードバックの学習ファイル（照会・解除・操作 ID 付きの追加学習）の API テスト（#597）。

移植元 FeedbackLearningFileApiTest・FeedbackLearningFileServiceTest・IndexControllerTest の
NAW-1415・NAW-1419 の追加分と同じ観点を、偽 Waha! とテスト用 SQLite で確かめる。
"""

from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import File, FilePart, FileStatus
from tests.conftest import FakeWahaClient
from tests.helpers import BASE, TENANT, get_file

OPERATION_ID = "0123456789abcdef0123456789abcdef"
LEARNING_FILES = f"{BASE}/feedback-learning-files"
CONTENT = {"content": ("qa.md", b"# Q&A", "text/markdown")}
FEEDBACK_FORM = {"creationServiceName": "c", "feedbackId": "fb1", "userId": "u"}


async def insert_learning_file(
    session_factory: async_sessionmaker[AsyncSession],
    file_id: str,
    *,
    tenant_id: str = "tenant-1",
    index_id: str = "idx-1",
    feedback_id: str | None = "fb1",
    room_id: str | None = None,
    status: FileStatus = FileStatus.ENABLE,
    learning_operation_id: str | None = None,
) -> None:
    """学習元付きの学習ファイルとパートを、Waha! を通さず DB に直接入れる。

    Parameters
    ----------
    session_factory : async_sessionmaker[AsyncSession]
        テスト用 DB のセッションファクトリ。
    file_id : str
        ファイル ID。パート ID は "{file_id}-p1" にする。
    tenant_id : str
        テナント ID。
    index_id : str
        インデックス ID。
    feedback_id : str | None
        フィードバック ID。
    room_id : str | None
        ルーム ID。
    status : FileStatus
        ファイルの状態。
    learning_operation_id : str | None
        追加学習の操作 ID。
    """
    async with session_factory() as session:
        session.add(
            File(
                id=file_id,
                tenant_id=tenant_id,
                name=f"{file_id}.md",
                status=int(status),
                user_id="u",
                index_id=index_id,
                feedback_id=feedback_id,
                room_id=room_id,
                learning_operation_id=learning_operation_id,
            )
        )
        await session.flush()
        session.add(FilePart(id=f"{file_id}-p1", tenant_id=tenant_id, file_id=file_id))
        await session.commit()


def delete_body(**overrides: Any) -> dict[str, Any]:
    """解除要求の JSON ボディを作る。

    Parameters
    ----------
    **overrides : Any
        既定値（削除サービス ``d``・フィードバック ``fb1``）を上書きする項目。

    Returns
    -------
    dict[str, Any]
        解除要求のボディ。
    """
    body: dict[str, Any] = {"deletionServiceName": "d", "feedbackId": "fb1"}
    body.update(overrides)
    return body


class TestListFeedbackLearningFiles:
    """学習ファイルの一覧。"""

    async def test_list_by_feedback(
        self,
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """フィードバックに一致するテナント・フォルダの未削除ファイルを無効分も含めて返すこと"""
        await insert_learning_file(session_factory, "f-enable")
        await insert_learning_file(
            session_factory, "f-disable", status=FileStatus.DISABLE
        )
        await insert_learning_file(
            session_factory, "f-deleted", status=FileStatus.DELETED
        )
        await insert_learning_file(session_factory, "f-other-fb", feedback_id="fb2")
        await insert_learning_file(session_factory, "f-other-idx", index_id="idx-2")
        await insert_learning_file(
            session_factory, "f-other-tenant", tenant_id="tenant-2"
        )
        res = await client.get(
            LEARNING_FILES, headers=TENANT, params={"feedbackId": "fb1"}
        )
        assert res.status_code == 200
        body = sorted(res.json(), key=lambda f: f["id"])
        assert [f["id"] for f in body] == ["f-disable", "f-enable"]
        assert set(body[1]) == {"id", "indexId", "createdAt", "status"}
        assert body[0]["status"] == "DISABLE"
        assert body[1]["indexId"] == "idx-1"

    async def test_list_by_room_with_operation_id(
        self,
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """ルームに一致するファイルを返し、操作 ID があれば operationId に入れること"""
        await insert_learning_file(
            session_factory,
            "r-file",
            feedback_id=None,
            room_id="r1",
            learning_operation_id=OPERATION_ID,
        )
        await insert_learning_file(session_factory, "f-file")
        res = await client.get(LEARNING_FILES, headers=TENANT, params={"roomId": "r1"})
        assert res.status_code == 200
        assert [(f["id"], f["operationId"]) for f in res.json()] == [
            ("r-file", OPERATION_ID)
        ]

    @pytest.mark.parametrize(
        "params", [{}, {"feedbackId": "fb1", "roomId": "r1"}, {"feedbackId": " "}]
    )
    async def test_list_invalid_source(
        self, client: httpx.AsyncClient, params: dict[str, str]
    ) -> None:
        """学習元がない・複数・空白だけなら 400 になること"""
        res = await client.get(LEARNING_FILES, headers=TENANT, params=params)
        assert res.status_code == 400
        assert (
            res.json()["message"] == "追加学習のデータソースを1つだけ指定してください。"
        )


class TestDeleteFeedbackLearningFile:
    """学習ファイルの解除。"""

    async def test_delete_by_feedback(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """一致するファイルを Waha! で削除して論理削除すること"""
        await insert_learning_file(session_factory, "f1")
        res = await client.request(
            "DELETE", f"{LEARNING_FILES}/f1", headers=TENANT, json=delete_body()
        )
        assert res.status_code == 204
        assert ("execute_deletion", ("session-1", "d")) in fake_waha.calls
        assert fake_waha.uploads[0].content == b"f1-p1\n"
        file = await get_file(session_factory, "f1")
        assert file is not None
        assert file.status == int(FileStatus.DELETED)

    async def test_delete_by_room(
        self,
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """ルーム指定でも一致するファイルを論理削除すること"""
        await insert_learning_file(
            session_factory, "r1f", feedback_id=None, room_id="r1"
        )
        res = await client.request(
            "DELETE",
            f"{LEARNING_FILES}/r1f",
            headers=TENANT,
            json=delete_body(feedbackId=None, roomId="r1"),
        )
        assert res.status_code == 204
        file = await get_file(session_factory, "r1f")
        assert file is not None
        assert file.status == int(FileStatus.DELETED)

    async def test_delete_already_deleted_skips_waha(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """すでに削除済みなら Waha! を呼ばずに成功すること"""
        await insert_learning_file(session_factory, "f1", status=FileStatus.DELETED)
        res = await client.request(
            "DELETE", f"{LEARNING_FILES}/f1", headers=TENANT, json=delete_body()
        )
        assert res.status_code == 204
        assert fake_waha.calls == []

    @pytest.mark.parametrize(
        ("tenant", "feedback_id"), [("tenant-1", "fb2"), ("tenant-2", "fb1")]
    )
    async def test_delete_mismatch_returns_404(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
        tenant: str,
        feedback_id: str,
    ) -> None:
        """テナント・学習元が一致しなければ削除せず 404 にすること"""
        await insert_learning_file(session_factory, "f1")
        res = await client.request(
            "DELETE",
            f"{LEARNING_FILES}/f1",
            headers={"X-Tenant-ID": tenant},
            json=delete_body(feedbackId=feedback_id),
        )
        assert res.status_code == 404
        assert fake_waha.calls == []
        file = await get_file(session_factory, "f1")
        assert file is not None
        assert file.status == int(FileStatus.ENABLE)

    @pytest.mark.parametrize(
        "body",
        [
            delete_body(deletionServiceName=""),
            delete_body(deletionServiceName=None),
            delete_body(feedbackId=None),
            delete_body(roomId="r1"),
        ],
    )
    @pytest.mark.parametrize("suffix", ["", "/deletion"])
    async def test_delete_invalid_request(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        body: dict[str, Any],
        suffix: str,
    ) -> None:
        """削除サービス名がない・学習元が正しくない解除要求は 400 になること"""
        res = await client.request(
            "DELETE", f"{LEARNING_FILES}/f1{suffix}", headers=TENANT, json=body
        )
        assert res.status_code == 400
        assert fake_waha.calls == []


class TestAdditionalLearningWithFile:
    """追加学習の includeFile・operationId。"""

    async def test_include_file_returns_learning_file(
        self, client: httpx.AsyncClient, fake_waha: FakeWahaClient
    ) -> None:
        """includeFile を指定すると作成した学習ファイルを返すこと"""
        fake_waha.download_content = "fb-file\tp1"
        res = await client.post(
            f"{BASE}/additionalLeaning",
            headers=TENANT,
            params={"includeFile": "true"},
            data=FEEDBACK_FORM,
            files=CONTENT,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["id"] == "fb-file"
        assert body["indexId"] == "idx-1"
        assert body["status"] == "ENABLE"
        assert "operationId" not in body

    async def test_operation_id_is_recorded(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """操作 ID を渡すと学習ファイルに記録し、includeFile なしなら 204 のままであること"""
        fake_waha.download_content = "fb-file\tp1"
        res = await client.post(
            f"{BASE}/additionalLeaning",
            headers=TENANT,
            params={"operationId": OPERATION_ID},
            data=FEEDBACK_FORM,
            files=CONTENT,
        )
        assert res.status_code == 204
        file = await get_file(session_factory, "fb-file")
        assert file is not None
        assert file.learning_operation_id == OPERATION_ID

    @pytest.mark.parametrize("operation_id", ["ABC", OPERATION_ID.upper(), "g" * 32])
    async def test_invalid_operation_id(
        self, client: httpx.AsyncClient, fake_waha: FakeWahaClient, operation_id: str
    ) -> None:
        """操作 ID の形式が違えば 400 にして Waha! を呼ばないこと"""
        res = await client.post(
            f"{BASE}/additionalLeaning",
            headers=TENANT,
            params={"operationId": operation_id},
            data=FEEDBACK_FORM,
            files=CONTENT,
        )
        assert res.status_code == 400
        assert res.json()["message"] == "追加学習の操作 ID の形式が不正です。"
        assert fake_waha.calls == []


class TestAdditionalLearningWithOperationGuard:
    """操作 ID ごとに一度だけ実行する追加学習。"""

    URL = f"{BASE}/additionalLeaning/operations/{OPERATION_ID}"

    async def test_success_then_conflict(
        self, client: httpx.AsyncClient, fake_waha: FakeWahaClient
    ) -> None:
        """成功すると学習ファイルを返し、同じ操作 ID の再実行は 409 で Waha! を呼ばないこと"""
        fake_waha.download_content = "fb-file\tp1"
        res = await client.post(
            self.URL, headers=TENANT, data=FEEDBACK_FORM, files=CONTENT
        )
        assert res.status_code == 200
        assert res.json()["operationId"] == OPERATION_ID
        fake_waha.calls.clear()
        res = await client.post(
            self.URL, headers=TENANT, data=FEEDBACK_FORM, files=CONTENT
        )
        assert res.status_code == 409
        assert fake_waha.calls == []

    async def test_other_tenant_is_independent(
        self, client: httpx.AsyncClient, fake_waha: FakeWahaClient
    ) -> None:
        """別テナントの同じ操作 ID は止めないこと"""
        fake_waha.download_content = "fb-file\tp1"
        res = await client.post(
            self.URL, headers=TENANT, data=FEEDBACK_FORM, files=CONTENT
        )
        assert res.status_code == 200
        fake_waha.download_content = "fb-file-2\tp2"
        res = await client.post(
            self.URL,
            headers={"X-Tenant-ID": "tenant-2"},
            data=FEEDBACK_FORM,
            files=CONTENT,
        )
        assert res.status_code == 200

    async def test_failure_before_job_request_can_retry(
        self, client: httpx.AsyncClient, fake_waha: FakeWahaClient
    ) -> None:
        """ジョブを依頼する前（アップロード）の失敗は 422 で、同じ操作 ID で再試行できること"""
        fake_waha.fail_on = {"upload_file"}
        res = await client.post(
            self.URL, headers=TENANT, data=FEEDBACK_FORM, files=CONTENT
        )
        assert res.status_code == 422
        assert "execute_learning" not in fake_waha.call_names()
        fake_waha.fail_on = set()
        fake_waha.download_content = "fb-file\tp1"
        res = await client.post(
            self.URL, headers=TENANT, data=FEEDBACK_FORM, files=CONTENT
        )
        assert res.status_code == 200

    async def test_failure_after_job_request_blocks_retry(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """ジョブを依頼したあとの失敗は結果不明として残し、同じ操作 ID は 409 にすること"""
        fake_waha.fail_on = {"get_results"}
        fake_waha.download_content = "fb-file\tp1"
        res = await client.post(
            self.URL, headers=TENANT, data=FEEDBACK_FORM, files=CONTENT
        )
        assert res.status_code == 500
        assert await get_file(session_factory, "fb-file") is None
        fake_waha.fail_on = set()
        res = await client.post(
            self.URL, headers=TENANT, data=FEEDBACK_FORM, files=CONTENT
        )
        assert res.status_code == 409

    @pytest.mark.parametrize(
        ("data", "files"),
        [
            ({"feedbackId": "fb1", "userId": "u"}, CONTENT),
            ({"creationServiceName": "c", "feedbackId": "fb1"}, CONTENT),
            (FEEDBACK_FORM, None),
            ({"creationServiceName": "c", "userId": "u"}, CONTENT),
        ],
    )
    async def test_invalid_request(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        data: dict[str, str],
        files: dict[str, Any] | None,
    ) -> None:
        """必須の値・学習元が足りなければ 400 にして Waha! を呼ばないこと"""
        res = await client.post(self.URL, headers=TENANT, data=data, files=files)
        assert res.status_code == 400
        assert fake_waha.calls == []

    async def test_invalid_operation_id(
        self, client: httpx.AsyncClient, fake_waha: FakeWahaClient
    ) -> None:
        """パスの操作 ID の形式が違えば 400 にすること"""
        res = await client.post(
            f"{BASE}/additionalLeaning/operations/xyz",
            headers=TENANT,
            data=FEEDBACK_FORM,
            files=CONTENT,
        )
        assert res.status_code == 400
        assert fake_waha.calls == []


class TestDeleteWithRetry:
    """二重実行を防ぐ削除（再試行できる版）。"""

    async def test_feedback_delete_failure_before_request_can_retry(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """解除で削除を依頼する前の失敗は 422 で、再試行すると解除できること"""
        await insert_learning_file(session_factory, "f1")
        url = f"{LEARNING_FILES}/f1/deletion"
        fake_waha.fail_on = {"upload_file"}
        res = await client.request("DELETE", url, headers=TENANT, json=delete_body())
        assert res.status_code == 422
        fake_waha.fail_on = set()
        res = await client.request("DELETE", url, headers=TENANT, json=delete_body())
        assert res.status_code == 204
        file = await get_file(session_factory, "f1")
        assert file is not None
        assert file.status == int(FileStatus.DELETED)

    async def test_feedback_delete_failure_after_request_blocks_retry(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """削除を依頼したあとの失敗は結果不明として残し、再試行は 409 にすること"""
        await insert_learning_file(session_factory, "f1")
        url = f"{LEARNING_FILES}/f1/deletion"
        fake_waha.fail_on = {"get_results"}
        res = await client.request("DELETE", url, headers=TENANT, json=delete_body())
        assert res.status_code == 500
        fake_waha.fail_on = set()
        res = await client.request("DELETE", url, headers=TENANT, json=delete_body())
        assert res.status_code == 409
        file = await get_file(session_factory, "f1")
        assert file is not None
        assert file.status == int(FileStatus.ENABLE)

    async def test_confirmed_failure_can_retry_same_deletion(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """対象サービスの確定失敗後は同じ削除を再試行できること"""
        await insert_learning_file(session_factory, "f1")
        url = f"{BASE}/files/f1/deletion"
        fake_waha.confirmed_failure = True
        res = await client.request(
            "DELETE", url, headers=TENANT, json={"deletionServiceName": "d"}
        )
        assert res.status_code == 500
        fake_waha.confirmed_failure = False
        res = await client.request(
            "DELETE", url, headers=TENANT, json={"deletionServiceName": "d"}
        )
        assert res.status_code == 204

    async def test_retry_failure_before_request_keeps_retryable_state(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """再試行時の依頼前失敗後も、同じ削除をもう一度再試行できること"""
        await insert_learning_file(session_factory, "f1")
        url = f"{LEARNING_FILES}/f1/deletion"
        fake_waha.confirmed_failure = True
        first = await client.request("DELETE", url, headers=TENANT, json=delete_body())
        assert first.status_code == 500

        fake_waha.confirmed_failure = False
        fake_waha.fail_on = {"upload_file"}
        second = await client.request("DELETE", url, headers=TENANT, json=delete_body())
        assert second.status_code == 422

        fake_waha.fail_on = set()
        third = await client.request("DELETE", url, headers=TENANT, json=delete_body())
        assert third.status_code == 204

    async def test_confirmed_failure_with_session_end_failure_is_blocked(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """異常終了後のセッション終了も失敗した場合は結果不明として再試行を止めること"""
        await insert_learning_file(session_factory, "f1")
        url = f"{BASE}/files/f1/deletion"
        fake_waha.confirmed_failure = True
        fake_waha.end_session_http_status = 503
        first = await client.request(
            "DELETE", url, headers=TENANT, json={"deletionServiceName": "d"}
        )
        assert first.status_code == 500

        fake_waha.confirmed_failure = False
        fake_waha.end_session_http_status = None
        retry = await client.request(
            "DELETE", url, headers=TENANT, json={"deletionServiceName": "d"}
        )
        assert retry.status_code == 409

    async def test_confirmed_failure_with_different_target_is_blocked(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """確定失敗後でも削除方式が違う要求は409にすること"""
        await insert_learning_file(session_factory, "f1")
        url = f"{BASE}/files/f1/deletion"
        fake_waha.confirmed_failure = True
        first = await client.request(
            "DELETE", url, headers=TENANT, json={"deletionServiceName": "d"}
        )
        assert first.status_code == 500
        fake_waha.confirmed_failure = False
        retry = await client.request(
            "DELETE",
            url,
            headers=TENANT,
            json={"deletionServiceName": "d", "physicalDelete": True},
        )
        assert retry.status_code == 409

    async def test_file_delete_physical(
        self,
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """通常削除の再試行版は、物理削除の指定で行を消すこと"""
        await insert_learning_file(session_factory, "f1")
        res = await client.request(
            "DELETE",
            f"{BASE}/files/f1/deletion",
            headers=TENANT,
            json={"deletionServiceName": "d", "physicalDelete": True},
        )
        assert res.status_code == 204
        assert await get_file(session_factory, "f1") is None

    async def test_file_delete_already_deleted_physical(
        self,
        client: httpx.AsyncClient,
        fake_waha: FakeWahaClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """削除済みのファイルは Waha! を呼ばず、物理削除の指定なら行だけ消すこと"""
        await insert_learning_file(session_factory, "f1", status=FileStatus.DELETED)
        res = await client.request(
            "DELETE",
            f"{BASE}/files/f1/deletion",
            headers=TENANT,
            json={"deletionServiceName": "d", "physicalDelete": True},
        )
        assert res.status_code == 204
        assert fake_waha.calls == []
        assert await get_file(session_factory, "f1") is None

    async def test_file_delete_other_tenant_returns_404(
        self,
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """別テナントのファイルは 404 にすること"""
        await insert_learning_file(session_factory, "f1", tenant_id="tenant-2")
        res = await client.request(
            "DELETE",
            f"{BASE}/files/f1/deletion",
            headers=TENANT,
            json={"deletionServiceName": "d"},
        )
        assert res.status_code == 404

    async def test_file_delete_requires_service_name(
        self, client: httpx.AsyncClient
    ) -> None:
        """削除サービス名がなければ 400 にすること"""
        res = await client.request(
            "DELETE", f"{BASE}/files/f1/deletion", headers=TENANT, json={}
        )
        assert res.status_code == 400


class TestDeletionStatus:
    """削除状態の照会。"""

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (FileStatus.ENABLE, False),
            (FileStatus.DISABLE, False),
            (FileStatus.DELETED, True),
        ],
    )
    async def test_status(
        self,
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        status: FileStatus,
        expected: bool,
    ) -> None:
        """論理削除済みなら true、それ以外は false を返すこと"""
        await insert_learning_file(session_factory, "f1", status=status)
        res = await client.get(f"{BASE}/files/f1/deletion-status", headers=TENANT)
        assert res.status_code == 200
        assert res.json() is expected

    async def test_missing_is_deleted(self, client: httpx.AsyncClient) -> None:
        """見つからないファイルは削除済みとみなすこと"""
        res = await client.get(f"{BASE}/files/none/deletion-status", headers=TENANT)
        assert res.json() is True
