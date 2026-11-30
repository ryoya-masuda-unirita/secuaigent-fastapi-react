"""ファイル操作の multipart 入力を検証・変換する。"""

from typing import Any

from fastapi import Depends, Request
from fastapi import UploadFile as FastAPIUploadFile

from app.core.config import MAX_FILE_SIZE_BYTES
from app.core.errors import BadRequestError, PayloadTooLargeError
from app.schemas.message import UploadedFile

NAME_NOT_SPECIFIED_MESSAGE = "name が指定されていません"


def form_text(name: str) -> Any:
    """multipart の文字列項目を、空文字は空文字のまま受け取る依存。

    FastAPI の Form() は空文字を未指定（None）にするが、移植元の @ModelAttribute は
    空文字をそのまま渡す（PATCH で `displayName=` を送ると表示名が空になる）ため。

    Parameters
    ----------
    name : str
        multipart の項目名。

    Returns
    -------
    Any
        ``Annotated`` に付ける ``Depends``。項目の値（未指定やファイルなら None）を渡す。
    """

    async def dependency(request: Request) -> str | None:
        """リクエストの multipart から ``name`` の項目を文字列で取り出す。

        Parameters
        ----------
        request : Request
            処理中のリクエスト。

        Returns
        -------
        str | None
            項目の値。未指定、またはファイルが送られた場合は None。
        """
        value = (await request.form()).get(name)
        return value if isinstance(value, str) else None

    return Depends(dependency)


def _require_name(name: str | None) -> None:
    """登録するファイルの name を確かめる。

    移植元は未指定だと DB の NOT NULL 制約で必ず失敗する（500）が、それは Waha! への
    登録が終わった後になる。入力不備なので、Waha! を呼ぶ前に 400 で返す。
    userId は既存のファイルの更新なら未指定でも成功するため、保存時に確かめる。

    Parameters
    ----------
    name : str | None
        multipart の ``name`` 項目の値。

    Raises
    ------
    BadRequestError
        ``name`` が指定されていない場合（400）。
    """
    if name is None:
        raise BadRequestError(NAME_NOT_SPECIFIED_MESSAGE)


async def _to_uploaded(upload: FastAPIUploadFile | None) -> UploadedFile | None:
    """受け取ったファイルを、サイズを確かめてサービス用の形に読み込む。

    リクエスト全体の上限とは別に、移植元の max-file-size と同じく 1 ファイルの
    上限を超えていれば 413 にする。

    Parameters
    ----------
    upload : FastAPIUploadFile | None
        multipart で受け取ったファイル。

    Returns
    -------
    UploadedFile | None
        ファイル名・Content-Type・中身を読み込んだもの。ファイルがなければ None。

    Raises
    ------
    PayloadTooLargeError
        ファイルのサイズが上限を超えている場合（413）。
    """
    if upload is None:
        return None
    if upload.size is not None and upload.size > MAX_FILE_SIZE_BYTES:
        raise PayloadTooLargeError(upload.filename or "")
    return await UploadedFile.from_upload(upload)
