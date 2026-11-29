"""移植元 OperationGuard（同じ操作の二重実行を防ぐ記録）の移植。"""

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col

from app.models import LocalOperationGuard

KIND_ADD = "ADD"
KIND_DELETE = "DELETE"


async def begin(
    session: AsyncSession, tenant_id: str, kind: str, operation_id: str
) -> bool:
    """操作の実行権を取る。すでに記録があれば取れない。

    移植元は別トランザクション（REQUIRES_NEW）ですぐにコミットする。ここでも
    記録をすぐにコミットし、Waha! を待つ間に別のリクエストが同じ操作を始めないようにする。
    呼び出し側は、この前に DB の読み取りを終えておくこと（未コミットの変更も一緒に確定するため）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant_id : str
        テナント ID。
    kind : str
        操作の種類（``ADD`` / ``DELETE``）。
    operation_id : str
        操作 ID（削除ではファイル ID）。

    Returns
    -------
    bool
        実行権を取れたら True、同じ操作の記録がすでにあれば False。
    """
    session.add(
        LocalOperationGuard(tenant_id=tenant_id, kind=kind, operation_id=operation_id)
    )
    try:
        await session.commit()
    except IntegrityError:
        # 主キーの重複＝同じ操作が実行中か、結果が分からないまま終わっている
        await session.rollback()
        return False
    return True


async def release(
    session: AsyncSession, tenant_id: str, kind: str, operation_id: str
) -> None:
    """操作の記録を消し、同じ操作を再試行できるようにする。

    Waha! にジョブを依頼する前に失敗した（何も起きていないと分かる）ときだけ呼ぶ。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant_id : str
        テナント ID。
    kind : str
        操作の種類（``ADD`` / ``DELETE``）。
    operation_id : str
        操作 ID（削除ではファイル ID）。
    """
    # 失敗の途中で未確定の変更が残っていても、記録の削除だけを確定する
    await session.rollback()
    await session.execute(
        delete(LocalOperationGuard).where(
            col(LocalOperationGuard.tenant_id) == tenant_id,
            col(LocalOperationGuard.kind) == kind,
            col(LocalOperationGuard.operation_id) == operation_id,
        )
    )
    await session.commit()
