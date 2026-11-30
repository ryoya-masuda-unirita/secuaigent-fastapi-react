"""Waha! のファイル処理結果を読み取る。"""

from app.core.jsonutil import java_split

BOM = "﻿"
FIELD_SEPARATOR = "\t"


def _strip_bom(text: str) -> str:
    """先頭の BOM（U+FEFF）を 1 つだけ取り除く。

    Waha! が返す TSV は BOM 付きのことがあり、残っていると先頭行の 1 列目
    （ファイル ID やパス）に混ざるため除く。

    Parameters
    ----------
    text : str
        Waha! から受け取った TSV の本文。

    Returns
    -------
    str
        BOM を除いた文字列。BOM がなければそのまま。
    """
    return text[1:] if text.startswith(BOM) else text


def _strip_quotes(value: str) -> str:
    """移植元の `replaceAll("^\\"|\\"$", "")`（先頭・末尾の引用符を 1 つずつ除去）。

    Parameters
    ----------
    value : str
        TSV の 1 フィールド。

    Returns
    -------
    str
        先頭・末尾の `"` をそれぞれ 1 つまで除いた文字列。
    """
    value = value.removeprefix('"')
    value = value.removesuffix('"')
    return value


def _split_fields(line: str) -> list[str]:
    """TSV の 1 行をタブで分割し、各フィールドの前後の引用符を外す。

    分割は移植元 `String.split` と同じ規則（末尾の空要素を捨てる）で行う。

    Parameters
    ----------
    line : str
        TSV の 1 行。

    Returns
    -------
    list[str]
        フィールドの一覧。
    """
    return [_strip_quotes(f) for f in java_split(line, FIELD_SEPARATOR)]


def _split_path(full_path: str) -> tuple[str | None, str | None]:
    """java.nio.file.Path の getFileName() / getParent() 相当（`/` 区切り）。

    Waha! の同期結果に含まれるパスから、ファイル名と参照元（親ディレクトリ）を
    移植元と同じ結果で取り出すために使う。

    Parameters
    ----------
    full_path : str
        `/` 区切りに正規化したパス。

    Returns
    -------
    tuple[str | None, str | None]
        ファイル名と親ディレクトリ。ルートだけのパスはファイル名が None、
        親がないパスは親が None。
    """
    is_absolute = full_path.startswith("/")
    names = [n for n in full_path.split("/") if n]
    if not names:
        return (None if is_absolute else full_path), None
    file_name = names[-1]
    parent: str | None
    if len(names) > 1:
        parent = ("/" if is_absolute else "") + "/".join(names[:-1])
    else:
        parent = "/" if is_absolute else None
    return file_name, parent
