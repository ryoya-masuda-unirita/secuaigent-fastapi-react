"""管理API専用の認証。

servicerunの `WAHA_AUTHKEY` とは別の鍵を使い、管理権限を分離する。
"""

import hmac
import logging
from http import HTTPStatus
from typing import Annotated

from fastapi import Header, HTTPException, Request

ADMIN_AUTH_HEADER = "X-Waha-Admin-Key"
AUTH_FAILURE_MESSAGE = "管理APIの認証に失敗しました"

logger = logging.getLogger(__name__)


def require_admin_auth(
    request: Request,
    admin_key: Annotated[str | None, Header(alias=ADMIN_AUTH_HEADER)] = None,
) -> None:
    """管理キーを定数時間で比較する。

    ログと応答には、受信した値も期待値も出さない。
    """
    expected = request.app.state.settings.admin_auth_key.get_secret_value()
    authenticated = admin_key is not None and hmac.compare_digest(
        admin_key.encode("utf-8"), expected.encode("utf-8")
    )
    if not authenticated:
        logger.warning("Admin API rejected: invalid credentials")
        raise HTTPException(HTTPStatus.UNAUTHORIZED, AUTH_FAILURE_MESSAGE)
