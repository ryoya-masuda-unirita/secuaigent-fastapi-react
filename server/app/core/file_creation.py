"""ファイル作成の共通ロジック。

`FileService`（Issue #87）と`IndexService`の追加学習API（Issue #92）の双方が
「インデックス配下にファイルを新規作成する」処理を必要とするが、`xxx_service.py`が
別の`yyy_service.py`を呼ぶ構造は禁止されているため、`core/credit_quota.py`と同様に
共通ロジックをここに切り出す。
"""

import uuid

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.file_storage import FileStorage
from app.core.file_vectorization import FileVectorizer
from app.models.file import File, FileStatus
from app.models.index import Index, IndexType
from app.models.user import User
from app.repositories.file_repository import FileRepository


class AdditionalLearningOperationFailure(Exception):
    """操作ID付きの追加学習で、失敗が判明したことを表す（移植元同名）。

    Attributes
    ----------
    cleanup_safe : bool
        外部書き込みの状態が分かっていて、後片付けしてよいなら True。
    storage_url : str | None
        後片付けで消す実体の URL。
    """

    def __init__(
        self, message: str, cleanup_safe: bool, storage_url: str | None
    ) -> None:
        """失敗の内容を保持する。

        Parameters
        ----------
        message : str
            文言。
        cleanup_safe : bool
            後片付けしてよいなら True。
        storage_url : str | None
            後片付けで消す実体の URL。
        """
        super().__init__(message)
        self.cleanup_safe = cleanup_safe
        self.storage_url = storage_url


def ensure_not_local(index: Index) -> None:
    """ローカルAPIサーバ向けインデックスへのファイル操作を拒否する。

    Parameters
    ----------
    index : Index
        検証対象のインデックス。

    Raises
    ------
    HTTPException
        `index.type == LOCAL`の場合400を返す。
    """
    if index.type == IndexType.LOCAL:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ローカルAPIサーバへのリクエストを処理できません。",
        )


async def create_file_record(
    index: Index,
    name: str,
    display_name: str | None,
    reference: str | None,
    current_user: User,
    upload: UploadFile,
    tenant_id: str,
    storage: FileStorage,
    session: AsyncSession,
    feedback_id: str | None = None,
    room_id: str | None = None,
    vectorizer: FileVectorizer | None = None,
) -> File:
    """ファイル実体をストレージへ保存し、メタデータをDBに作成する。

    移植元`FileService.createFileWithAzureStorage`相当。`vectorizer`を渡すと、ストレージへの
    保存のあと、DBへ記録する前に、分割・埋め込み・ベクトルの保存を行う（Issue #462）。
    渡さない場合（追加学習など）は、コンテンツ抽出・分割・ベクトルDB登録は行わない。

    Parameters
    ----------
    index : Index
        保存先インデックス。
    name : str
        ファイルの内部名。
    display_name : str | None
        表示名。
    reference : str | None
        参照情報。
    current_user : User
        作成を行うユーザー。
    upload : UploadFile
        アップロードされたファイル。
    tenant_id : str
        テナントID。
    storage : FileStorage
        ファイルストレージ。
    session : AsyncSession
        非同期DBセッション。
    feedback_id : str | None
        追加学習のデータソースがフィードバックの場合の紐付け先ID（Issue #92）。
    room_id : str | None
        追加学習のデータソースがルームの場合の紐付け先ID（Issue #92）。
    vectorizer : FileVectorizer | None
        ベクトル化を行う部品。Noneならベクトル化しない。

    Returns
    -------
    File
        作成された File。

    Raises
    ------
    HTTPException
        ストレージ保存後のDB保存に失敗した場合、保存済みの実体を
        ロールバック削除した上で例外を送出する（移植元の例外時Blob削除を踏襲）。
    """
    file_id = uuid.uuid4().hex
    content = await upload.read()
    filename = upload.filename or name
    storage_url = await storage.upload(tenant_id, file_id, filename, content)
    try:
        if vectorizer is not None:
            await vectorizer.add(file_id, filename, upload.content_type, content)
        file = File(
            id=file_id,
            tenant_id=tenant_id,
            name=name,
            display_name=display_name,
            reference=reference,
            status=FileStatus.ENABLE,
            user_id=current_user.id,
            index_id=index.id,
            storage_url=storage_url,
            feedback_id=feedback_id,
            room_id=room_id,
        )
        return await FileRepository.create(file, session)
    except Exception:
        await storage.delete(storage_url)
        if vectorizer is not None:
            await vectorizer.remove(file_id)
        raise
