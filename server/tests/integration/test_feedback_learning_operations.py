"""操作IDによるフィードバックの追加学習のテスト（移植元 `FeedbackLearningOperationAcceptanceIT`・`IndexIT`）。"""

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import credit_quota
from app.core.file_storage import LocalFileStorage, get_file_storage
from app.core.security import create_access_token
from app.main import app
from app.models.assistant import Assistant, AssistantType
from app.models.file import File, FileStatus
from app.models.index import Index, IndexType
from app.models.message import Message, MessageFeedback, MessageRating
from app.models.room import Room
from app.models.tenant import Tenant
from app.models.user import User, UserRole
from app.repositories.feedback_learning_operation_guard_repository import (
    FeedbackLearningOperationGuardRepository,
)

BASE = "/api/admin/indexes/{index_id}/additionalLearning/operations/{operation_id}"


class FlakyStorage(LocalFileStorage):
    """保存・削除の失敗を起こせるテスト用ストレージ。"""

    def __init__(self, root: Path) -> None:
        """記録用の値を初期化する。

        Parameters
        ----------
        root : Path
            保存先ディレクトリ。
        """
        super().__init__(root=root)
        self.uploads = 0
        self.fail_upload = False
        self.delete_failures = 0
        self.deleted_urls: list[str] = []

    async def upload(
        self, tenant_id: str, file_id: str, filename: str, content: bytes
    ) -> str:
        """保存を数え、指定されていれば例外を送出する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        file_id : str
            ファイルID。
        filename : str
            ファイル名。
        content : bytes
            内容。

        Returns
        -------
        str
            保存先の URL。

        Raises
        ------
        RuntimeError
            `fail_upload` が True のとき。
        """
        self.uploads += 1
        if self.fail_upload:
            raise RuntimeError("upload response lost")
        return await super().upload(tenant_id, file_id, filename, content)

    async def delete(self, storage_url: str) -> None:
        """削除を記録し、残りの失敗回数があれば例外を送出する。

        Parameters
        ----------
        storage_url : str
            削除対象の URL。

        Raises
        ------
        RuntimeError
            `delete_failures` が残っているとき。
        """
        if self.delete_failures > 0:
            self.delete_failures -= 1
            raise RuntimeError("storage unavailable")
        self.deleted_urls.append(storage_url)
        await super().delete(storage_url)


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[FlakyStorage]:
    """失敗を起こせるストレージに差し替える。"""
    flaky = FlakyStorage(root=tmp_path / "storage")
    app.dependency_overrides[get_file_storage] = lambda: flaky
    yield flaky
    del app.dependency_overrides[get_file_storage]


def _tenant(tenant_id: str) -> Tenant:
    """テスト用テナントを作る。

    Parameters
    ----------
    tenant_id : str
        テナントID。

    Returns
    -------
    Tenant
        テナント。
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


@pytest.fixture
async def ctx(session: AsyncSession) -> dict[str, str]:
    """テナント・利用者・学習先・フィードバック・ルームを作り、ID とヘッダー用トークンを返す。"""
    session.add_all([_tenant("tenant-op"), _tenant("tenant-op-other")])
    await session.commit()
    admin = User(id=uuid4(), tenant_id="tenant-op", login_id="op-admin", name="A",
                 role=UserRole.ADMIN, is_required_password_reset=False)  # fmt: skip
    member = User(id=uuid4(), tenant_id="tenant-op", login_id="op-member", name="M",
                  role=UserRole.USER, is_required_password_reset=False)  # fmt: skip
    other = User(id=uuid4(), tenant_id="tenant-op-other", login_id="op-other", name="O",
                 role=UserRole.ADMIN, is_required_password_reset=False)  # fmt: skip
    index = Index(tenant_id="tenant-op", type=IndexType.SAAS_GLOBAL, name="Cloud")
    other_index = Index(
        tenant_id="tenant-op", type=IndexType.SAAS_GLOBAL, name="Cloud2"
    )
    assistant = Assistant(tenant_id="tenant-op", type=AssistantType.SAAS_RAG,
                          name="As", include_history=False)  # fmt: skip
    session.add_all([admin, member, other, index, other_index, assistant])
    await session.commit()
    room = Room(tenant_id="tenant-op", name="R", default_assistant_id=assistant.id,
                user_id=admin.id)  # fmt: skip
    session.add(room)
    await session.commit()
    messages = [
        Message(tenant_id="tenant-op", room_id=room.id, assistant_id=assistant.id)
        for _ in range(2)
    ]
    session.add_all(messages)
    await session.commit()
    feedbacks = [
        MessageFeedback(
            tenant_id="tenant-op",
            user_id=admin.id,
            message_id=message.id,
            rating=MessageRating.GOOD,
        )
        for message in messages
    ]
    session.add_all(feedbacks)
    await session.commit()
    return {
        "index": index.id,
        "other_index": other_index.id,
        "feedback": feedbacks[0].id,
        "other_feedback": feedbacks[1].id,
        "room": room.id,
        "admin": _token("op-admin", "tenant-op"),
        "member": _token("op-member", "tenant-op"),
        "other": _token("op-other", "tenant-op-other"),
        "other_tenant": "tenant-op-other",
    }


def _token(login_id: str, tenant_id: str) -> str:
    """アクセストークンを作る。

    Parameters
    ----------
    login_id : str
        ログインID。
    tenant_id : str
        テナントID。

    Returns
    -------
    str
        トークン。
    """
    return create_access_token(login_id, tenant_id)


def _headers(token: str, tenant_id: str = "tenant-op") -> dict[str, str]:
    """リクエストヘッダーを作る。

    Parameters
    ----------
    token : str
        アクセストークン。
    tenant_id : str
        テナントID。

    Returns
    -------
    dict[str, str]
        ヘッダー。
    """
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


@pytest.fixture
def client(override_get_session: None) -> AsyncClient:
    """テスト用の HTTP クライアントを返す。"""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _op() -> str:
    """新しい操作IDを返す。

    Returns
    -------
    str
        32桁の16進数。
    """
    return uuid4().hex


async def _add(
    c: AsyncClient,
    ctx: dict[str, str],
    operation_id: str,
    subject: dict[str, str] | None = None,
    index_id: str | None = None,
) -> int:
    """操作IDで追加学習し、ステータスコードを返す。

    Parameters
    ----------
    c : AsyncClient
        クライアント。
    ctx : dict[str, str]
        テストの ID。
    operation_id : str
        操作ID。
    subject : dict[str, str] | None
        対象（省略時はフィードバック）。
    index_id : str | None
        学習先（省略時は既定の学習先）。

    Returns
    -------
    int
        ステータスコード。
    """
    response = await c.post(
        BASE.format(index_id=index_id or ctx["index"], operation_id=operation_id),
        files={"content": ("learn.md", b"Q and A", "text/markdown")},
        data=subject or {"feedbackId": ctx["feedback"]},
        headers=_headers(ctx["admin"]),
    )
    if response.status_code == 200:
        assert response.json()["id"] == operation_id
    return response.status_code


async def _state(
    c: AsyncClient,
    ctx: dict[str, str],
    operation_id: str,
    close: bool = False,
    params: dict[str, str] | None = None,
    index_id: str | None = None,
    token: str | None = None,
    tenant_id: str = "tenant-op",
) -> tuple[int, str | None]:
    """操作状態を照会（または閉じる）し、ステータスコードと状態を返す。

    Parameters
    ----------
    c : AsyncClient
        クライアント。
    ctx : dict[str, str]
        テストの ID。
    operation_id : str
        操作ID。
    close : bool
        True なら閉じる。
    params : dict[str, str] | None
        対象（省略時はフィードバック）。
    index_id : str | None
        学習先。
    token : str | None
        アクセストークン（省略時は管理者）。
    tenant_id : str
        テナントID。

    Returns
    -------
    tuple[int, str | None]
        ステータスコードと状態。
    """
    url = BASE.format(index_id=index_id or ctx["index"], operation_id=operation_id)
    method = c.post if close else c.get
    response = await method(
        url + ("/close" if close else ""),
        params=params or {"feedbackId": ctx["feedback"]},
        headers=_headers(token or ctx["admin"], tenant_id),
    )
    body = response.json()
    return response.status_code, body.get("state") or body.get("message")


async def _count_files(session: AsyncSession, operation_id: str) -> int:
    """操作IDの学習ファイルの件数を返す。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    operation_id : str
        操作ID。

    Returns
    -------
    int
        件数。
    """
    result = await session.execute(
        select(func.count()).select_from(File).where(File.id == operation_id)  # type: ignore[arg-type]
    )
    return int(result.scalar_one())


def _fail_once(monkeypatch: pytest.MonkeyPatch, owner: object, name: str) -> None:
    """関数を一度だけ例外にする。

    Parameters
    ----------
    monkeypatch : pytest.MonkeyPatch
        差し替え用。
    owner : object
        関数を持つモジュールかクラス。
    name : str
        関数名。
    """
    original = getattr(owner, name)
    calls = {"n": 0}

    async def _wrapped(*args: object, **kwargs: object) -> object:
        """初回だけ例外を送出し、以後は元の関数を呼ぶ。

        Parameters
        ----------
        *args : object
            位置引数。
        **kwargs : object
            キーワード引数。

        Returns
        -------
        object
            元の関数の戻り値。

        Raises
        ------
        RuntimeError
            初回の呼び出し。
        """
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("injected failure")
        return await original(*args, **kwargs)

    monkeypatch.setattr(
        owner, name, staticmethod(_wrapped) if isinstance(owner, type) else _wrapped
    )


@pytest.mark.asyncio
class TestFeedbackLearningOperations:
    """操作IDによる追加学習・照会・クローズ。"""

    async def test_add_twice_registers_once(
        self,
        client: AsyncClient,
        session: AsyncSession,
        ctx: dict[str, str],
        storage: FlakyStorage,
    ) -> None:
        """同じ操作IDで2回追加しても、学習ファイルは1件だけ登録されること"""
        op = _op()
        async with client as c:
            assert await _add(c, ctx, op) == 200
            assert await _add(c, ctx, op) == 200
        assert await _count_files(session, op) == 1
        assert storage.uploads == 1
        feedback = await session.get(MessageFeedback, ctx["feedback"])
        assert feedback is not None
        await session.refresh(feedback)
        assert feedback.index_id == ctx["index"]

    async def test_unobserved_and_succeeded_are_not_closed(
        self, client: AsyncClient, ctx: dict[str, str], storage: FlakyStorage
    ) -> None:
        """未観測・成功の操作は照会でき、閉じても状態が変わらないこと"""
        op = _op()
        async with client as c:
            assert await _state(c, ctx, op) == (200, "UNOBSERVED")
            assert await _state(c, ctx, op, close=True) == (200, "UNOBSERVED")
            assert await _add(c, ctx, op) == 200
            assert await _state(c, ctx, op) == (200, "SUCCEEDED")
            assert await _state(c, ctx, op, close=True) == (200, "SUCCEEDED")
        assert storage.deleted_urls == []

    async def test_failure_before_write_is_retryable(
        self,
        client: AsyncClient,
        session: AsyncSession,
        ctx: dict[str, str],
        storage: FlakyStorage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """書き込み前に失敗すると422で再試行でき、同じ操作IDで成功すること"""
        _fail_once(monkeypatch, credit_quota, "enforce_within_quota")
        op = _op()
        async with client as c:
            assert await _add(c, ctx, op) == 422
            assert await _state(c, ctx, op) == (200, "RETRYABLE")
            assert await _add(c, ctx, op) == 200
            assert await _add(c, ctx, op) == 200
        assert storage.uploads == 1
        assert await _count_files(session, op) == 1

    async def test_failure_after_write_cleans_up_and_retries(
        self,
        client: AsyncClient,
        session: AsyncSession,
        ctx: dict[str, str],
        storage: FlakyStorage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """記録に失敗すると保存した実体を消して422になり、再試行で1件だけ登録されること"""
        _fail_once(
            monkeypatch, FeedbackLearningOperationGuardRepository, "save_succeeded_file"
        )
        op = _op()
        async with client as c:
            assert await _add(c, ctx, op) == 422
            assert len(storage.deleted_urls) == 1
            assert await _count_files(session, op) == 0
            assert await _state(c, ctx, op) == (200, "RETRYABLE")
            assert await _add(c, ctx, op) == 200
        assert storage.uploads == 2
        assert await _count_files(session, op) == 1

    async def test_cleanup_failure_returns_503_and_retry_cleans_first(
        self,
        client: AsyncClient,
        session: AsyncSession,
        ctx: dict[str, str],
        storage: FlakyStorage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """後片付けに失敗すると503で後片付け待ちになり、再試行で後片付けしてから登録すること"""
        _fail_once(
            monkeypatch, FeedbackLearningOperationGuardRepository, "save_succeeded_file"
        )
        storage.delete_failures = 1
        op = _op()
        async with client as c:
            response_status = await _add(c, ctx, op)
            assert response_status == 503
            assert await _state(c, ctx, op) == (200, "CLEANUP_PENDING")
            assert storage.deleted_urls == []
            assert await _add(c, ctx, op) == 200
        assert len(storage.deleted_urls) == 1
        assert storage.uploads == 2
        assert await _count_files(session, op) == 1

    async def test_close_waits_for_cleanup_and_rejects_late_add(
        self,
        client: AsyncClient,
        session: AsyncSession,
        ctx: dict[str, str],
        storage: FlakyStorage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """後片付けが済むまで閉じず、閉じた操作IDでは追加できないこと"""
        _fail_once(
            monkeypatch, FeedbackLearningOperationGuardRepository, "save_succeeded_file"
        )
        storage.delete_failures = 2
        op = _op()
        async with client as c:
            assert await _add(c, ctx, op) == 503
            status_code, message = await _state(c, ctx, op, close=True)
            assert (status_code, message) == (503, "LEARNING_OPERATION_CLEANUP_PENDING")
            assert await _state(c, ctx, op) == (200, "CLEANUP_PENDING")
            assert await _state(c, ctx, op, close=True) == (200, "CLOSED")
            assert await _state(c, ctx, op) == (200, "CLOSED")
            assert await _state(c, ctx, op, close=True) == (200, "CLOSED")
            assert await _add(c, ctx, op) == 409
        assert len(storage.deleted_urls) == 1
        assert storage.uploads == 1
        assert await _count_files(session, op) == 0

    async def test_unknown_result_is_not_closed_nor_rerun(
        self,
        client: AsyncClient,
        session: AsyncSession,
        ctx: dict[str, str],
        storage: FlakyStorage,
    ) -> None:
        """結果が分からない操作は閉じられず、再実行もしないこと"""
        storage.fail_upload = True
        op = _op()
        async with client as c:
            assert await _add(c, ctx, op) == 409
            assert await _state(c, ctx, op) == (200, "UNKNOWN")
            assert await _state(c, ctx, op, close=True) == (200, "UNKNOWN")
            assert await _add(c, ctx, op) == 409
            assert await _state(c, ctx, op) == (200, "UNKNOWN")
        assert storage.uploads == 1
        assert storage.deleted_urls == []
        assert await _count_files(session, op) == 0

    async def test_close_retryable_room_operation(
        self,
        client: AsyncClient,
        ctx: dict[str, str],
        storage: FlakyStorage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """後片付け済みの再試行可能なルームの操作を閉じると、同じ操作IDで追加できないこと"""
        _fail_once(
            monkeypatch, FeedbackLearningOperationGuardRepository, "save_succeeded_file"
        )
        op = _op()
        room = {"roomId": ctx["room"]}
        async with client as c:
            assert await _add(c, ctx, op, subject=room) == 422
            assert await _state(c, ctx, op, params=room) == (200, "RETRYABLE")
            assert await _state(c, ctx, op, close=True, params=room) == (200, "CLOSED")
            assert await _add(c, ctx, op, subject=room) == 409
        assert len(storage.deleted_urls) == 1

    async def test_other_subject_index_tenant_or_role_cannot_see_operation(
        self,
        client: AsyncClient,
        ctx: dict[str, str],
        storage: FlakyStorage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """対象・学習先・テナントが異なる操作や権限のない利用者は、照会もクローズもできないこと"""
        _fail_once(
            monkeypatch, FeedbackLearningOperationGuardRepository, "save_succeeded_file"
        )
        storage.delete_failures = 1
        op = _op()
        other_subject = {"feedbackId": ctx["other_feedback"]}
        async with client as c:
            assert await _add(c, ctx, op) == 503
            for close in (False, True):
                assert (await _state(c, ctx, op, close, params=other_subject))[0] == 404
                assert (await _state(c, ctx, op, close, index_id=ctx["other_index"]))[
                    0
                ] == 404
                other_tenant = await _state(
                    c, ctx, op, close, token=ctx["other"], tenant_id=ctx["other_tenant"]
                )
                assert other_tenant[0] == 404
                assert (await _state(c, ctx, op, close, token=ctx["member"]))[0] == 403
            assert await _state(c, ctx, op) == (200, "CLEANUP_PENDING")
        assert storage.deleted_urls == []

    async def test_add_with_other_target_conflicts(
        self, client: AsyncClient, ctx: dict[str, str], storage: FlakyStorage
    ) -> None:
        """同じ操作IDを別の対象で追加すると409になること"""
        op = _op()
        async with client as c:
            assert await _add(c, ctx, op) == 200
            assert (
                await _add(c, ctx, op, subject={"feedbackId": ctx["other_feedback"]})
                == 409
            )
            assert await _add(c, ctx, op, index_id=ctx["other_index"]) == 409

    @pytest.mark.parametrize(
        ("operation_id", "subject"),
        [
            ("NOT-HEX", "feedback"),
            (uuid4().hex.upper(), "feedback"),
            (uuid4().hex, "none"),
            (uuid4().hex, "both"),
        ],
    )
    async def test_invalid_request_returns_400(
        self,
        client: AsyncClient,
        ctx: dict[str, str],
        storage: FlakyStorage,
        operation_id: str,
        subject: str,
    ) -> None:
        """操作IDの形式違い・対象の指定なし・両方指定は400になること"""
        data = {
            "feedback": {"feedbackId": ctx["feedback"]},
            "none": {},
            "both": {"feedbackId": ctx["feedback"], "roomId": ctx["room"]},
        }[subject]
        async with client as c:
            response = await c.post(
                BASE.format(index_id=ctx["index"], operation_id=operation_id),
                files={"content": ("learn.md", b"Q and A", "text/markdown")},
                data=data,
                headers=_headers(ctx["admin"]),
            )
            state = await c.get(
                BASE.format(index_id=ctx["index"], operation_id=operation_id),
                params=data,
                headers=_headers(ctx["admin"]),
            )
        assert response.status_code == 400
        assert state.status_code == 400
        assert storage.uploads == 0

    async def test_legacy_endpoint_with_operation_id(
        self,
        client: AsyncClient,
        session: AsyncSession,
        ctx: dict[str, str],
        storage: FlakyStorage,
    ) -> None:
        """従来の追加学習APIに操作IDを指定すると、同じ操作IDで1件だけ登録されること"""
        op = _op()
        async with client as c:
            for _ in range(2):
                response = await c.post(
                    f"/api/admin/indexes/{ctx['index']}/additionalLearning",
                    params={"operationId": op, "includeFile": "true"},
                    files={"content": ("learn.md", b"Q and A", "text/markdown")},
                    data={"feedbackId": ctx["feedback"]},
                    headers=_headers(ctx["admin"]),
                )
                assert response.status_code == 200
                assert response.json()["id"] == op
                assert response.json()["status"] == FileStatus.ENABLE.name
        assert await _count_files(session, op) == 1
        assert storage.uploads == 1
