"""学習ファイルの削除（ストレージ・DB・ベクトル）。

`FileService` とフィードバック学習ファイルのサービスの両方が使うため、
サービス間の呼び出しを避けて `core/` に置く。
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import file_vectorization
from app.core.file_storage import FileStorage
from app.models.file import File, FileStatus
from app.repositories.file_repository import FileRepository

logger = logging.getLogger(__name__)


async def delete_file_record(
    file: File,
    tenant_id: str,
    physical_delete: bool,
    storage: FileStorage,
    session: AsyncSession,
) -> None:
    """ファイルの実体・DBの行・ベクトルを削除する。

    Parameters
    ----------
    file : File
        削除するファイル。呼び出し側でテナントとフォルダを確かめておく。
    tenant_id : str
        テナントID。
    physical_delete : bool
        Trueならレコードごと物理削除、Falseなら論理削除（`status = DELETED`）。
        いずれもストレージ上の実体は削除する。
    storage : FileStorage
        ファイルストレージ。
    session : AsyncSession
        非同期DBセッション。
    """
    if file.storage_url is not None:
        await storage.delete(file.storage_url)

    if physical_delete:
        await FileRepository.delete(file, session)
    else:
        file.status = FileStatus.DELETED
        await FileRepository.save(file, session)
    # ベクトルは最後に消す。失敗しても、ファイルは消えている。ファイルのないベクトルは、
    # RAG の検索で読み飛ばされる（削除済みのファイルを引かない）ため、記録して続ける
    vdb = await file_vectorization.resolve_vdb(tenant_id, session)
    if vdb is not None:
        try:
            await file_vectorization.delete_vectors(vdb, file.id)
        except Exception as error:
            logger.error(
                "ベクトルの削除に失敗しました（ファイルは削除済み）: file_id=%s, %s",
                file.id,
                type(error).__name__,
            )
