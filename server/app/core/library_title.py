"""ライブラリのタイトルの扱い（純粋関数。移植元 ``LibraryTitle``、NAW-1471）。

セキュアアシスタントのライブラリのタイトルは、会話の内容から作るため個人情報が
入りうるので、secuaigent-server-local にだけ保存する。NAW の ``libraries.title``
には、タイトルがローカルにあることを示す目印 ``LOCAL_TITLE_MARKER`` を入れる。
``None`` は今までどおり「生成中・失敗」を表す。
"""

from enum import Enum

# タイトルがローカルにあることを示す目印。secuaigent-server-local（NawApiClient）・
# client はこの値を写して持つため、変えるときは 3 か所を同時に変える。
LOCAL_TITLE_MARKER = "__SECURE_LOCAL_TITLE__"


class TitleCheck(Enum):
    """タイトルの置き場所の判定結果。"""

    OK = "OK"
    # タイトルがローカルにあるライブラリに、目印でないタイトルを保存しようとした
    MARKER_REQUIRED = "MARKER_REQUIRED"
    # タイトルがクラウドにあるライブラリに、目印を保存しようとした
    MARKER_NOT_ALLOWED = "MARKER_NOT_ALLOWED"


def is_stored_locally(title: str | None) -> bool:
    """タイトルが目印（タイトルがローカルにある）かを返す。

    Parameters
    ----------
    title : str | None
        ライブラリのタイトル。

    Returns
    -------
    bool
        目印なら True。
    """
    return title == LOCAL_TITLE_MARKER


def check_rename(
    current_title: str | None, title_must_be_stored_locally: bool, new_title: str
) -> TitleCheck:
    """利用者がタイトルを変えるときに、置き場所が変わらないかを判定する。

    タイトルがまだ無い（生成中・失敗）ライブラリは、今のタイトルから置き場所が
    分からないため、生成したタイトルを保存するときと同じく
    ``title_must_be_stored_locally`` で決める（タイトルがあるときは使わない）。

    Parameters
    ----------
    current_title : str | None
        今のタイトル。
    title_must_be_stored_locally : bool
        タイトルをローカルに置くべきライブラリか。
    new_title : str
        新しいタイトル。

    Returns
    -------
    TitleCheck
        判定結果。
    """
    stored_locally = (
        title_must_be_stored_locally
        if current_title is None
        else is_stored_locally(current_title)
    )
    return _check_placement(stored_locally, new_title)


def check_generated_title(
    title_must_be_stored_locally: bool, new_title: str
) -> TitleCheck:
    """生成したライブラリのタイトルを保存するときの置き場所を判定する。

    Parameters
    ----------
    title_must_be_stored_locally : bool
        セキュアアシスタントのライブラリか、アシスタントが消えてセキュアかどうか
        分からないライブラリのとき True（平文のタイトルをクラウドに残さない側に倒す）。
    new_title : str
        新しいタイトル。

    Returns
    -------
    TitleCheck
        判定結果。
    """
    return _check_placement(title_must_be_stored_locally, new_title)


def _check_placement(stored_locally: bool, new_title: str) -> TitleCheck:
    """置き場所と新しいタイトルが合っているかを判定する。

    Parameters
    ----------
    stored_locally : bool
        タイトルをローカルに置くライブラリか。
    new_title : str
        新しいタイトル。

    Returns
    -------
    TitleCheck
        合っていれば OK、ローカルなのに平文なら MARKER_REQUIRED、
        クラウドなのに目印なら MARKER_NOT_ALLOWED。
    """
    if stored_locally == is_stored_locally(new_title):
        return TitleCheck.OK
    return (
        TitleCheck.MARKER_REQUIRED if stored_locally else TitleCheck.MARKER_NOT_ALLOWED
    )
