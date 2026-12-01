"""ワークフローの接続情報に含まれる秘密の判定・マスク・復元。"""

import copy
import re
from collections.abc import Mapping
from typing import Any

from waha_emulator.workflows.validation import GraphError

MASK = "********"
# 名前がこれらで終わるプロパティの値は、応答で伏せる（`MAX_TOKENS` のような設定値は伏せない）
SECRET_NAME_SUFFIXES = ("API_KEY", "PASSWORD", "SECRET", "TOKEN")
# 値が環境変数の参照 1 つだけのときは、秘密そのものではないので伏せない
ENV_REFERENCE_ONLY = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
# Echo の API_KEY は外部に送られないダミー（エディターの新規ノードの既定値が echo）。
# DB 保存でも平文を許す。Echo のノードでも、検索の VDB_PASSWORD などは許さない
ECHO_VENDOR = "echo"
ECHO_DUMMY_SECRET_NAME = "API_KEY"


def is_secret_name(name: str) -> bool:
    """プロパティの名前が、秘密情報（API キー・パスワードなど）のものかを返す。

    Parameters
    ----------
    name : str
        プロパティの名前。

    Returns
    -------
    bool
        秘密情報なら True。
    """
    return name.upper().endswith(SECRET_NAME_SUFFIXES)


def _is_secret_value(name: str, value: Any) -> bool:
    """伏せる値かを判定する（環境変数の参照だけの値は伏せない）。

    Parameters
    ----------
    name : str
        プロパティの名前。
    value : Any
        プロパティの値。

    Returns
    -------
    bool
        伏せるなら True。
    """
    if not is_secret_name(name):
        return False
    return ENV_REFERENCE_ONLY.fullmatch(str(value)) is None


# ノードの中の、プロパティ（接続の設定）の場所
PROPERTY_PATHS: tuple[tuple[str, ...], ...] = (("config", "properties"),)


def _property_map(node: Any, path: tuple[str, ...]) -> dict[str, Any] | None:
    """ノードの中の、指定した場所のプロパティを返す。

    Parameters
    ----------
    node : Any
        ノード（JSON の値）。
    path : tuple[str, ...]
        ノードの中のキーの道すじ。

    Returns
    -------
    dict[str, Any] | None
        プロパティ。その場所になければ（オブジェクトでなければ）None。
    """
    current = node
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current if isinstance(current, dict) else None


def mask_secrets(data: Mapping[str, Any]) -> dict[str, Any]:
    """定義の中の秘密情報を伏せたコピーを返す。

    Parameters
    ----------
    data : Mapping[str, Any]
        保存してある定義（JSON の値）。

    Returns
    -------
    dict[str, Any]
        API キー・パスワードなどを `********` にした定義。
    """
    masked = copy.deepcopy(dict(data))
    for node in masked.get("nodes", []):
        for path in PROPERTY_PATHS:
            properties = _property_map(node, path)
            if properties is None:
                continue
            for name, value in properties.items():
                if _is_secret_value(name, value):
                    properties[name] = MASK
    return masked


def find_plaintext_secrets(data: Any) -> list[tuple[str, str]]:
    """定義の中の、平文の秘密の値（`${環境変数}` の参照でないもの）を探す。

    VENDOR が Echo のノードの API_KEY は、外部に送られないダミーのため除く。
    定義の形が不正なときは、見つかった分だけを返す（形の誤りは parse が 400 にする）。

    Parameters
    ----------
    data : Any
        定義（JSON の値）。

    Returns
    -------
    list[tuple[str, str]]
        （ノードの ID、プロパティの名前）。値は含めない。
    """
    found: list[tuple[str, str]] = []
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(nodes, list):
        return found
    for node in nodes:
        node_id = str(node.get("id")) if isinstance(node, dict) else "?"
        for path in PROPERTY_PATHS:
            properties = _property_map(node, path)
            if properties is None:
                continue
            is_echo = str(properties.get("VENDOR", "")).strip().lower() == ECHO_VENDOR
            for name, value in properties.items():
                if is_echo and name.upper() == ECHO_DUMMY_SECRET_NAME:
                    continue
                # 空の値は秘密を持たない（キーの要らないベンダーで空にしておく場合）
                if value is None or not str(value).strip():
                    continue
                if _is_secret_value(name, value):
                    found.append((node_id, name))
    return found


def restore_masked_values(data: Any, stored: Mapping[str, Any]) -> Any:
    """`********` のまま送られた値を、保存済みの値に戻す。

    定義の形が不正（オブジェクトでない・`nodes` が配列でないなど）なときは、
    何もせずそのまま返す（形の誤りは、`parse_flow` が 400 にする）。

    Parameters
    ----------
    data : Any
        送られた定義。
    stored : Mapping[str, Any]
        保存済みの定義。保存済みのものがなければ空。

    Returns
    -------
    Any
        伏せた値を保存済みの値に戻した定義のコピー。

    Raises
    ------
    GraphError
        伏せた値のまま送られたが、引き継ぐ保存済みの値がないとき。
    """
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        return data
    restored = copy.deepcopy(data)
    stored_nodes = {
        n["id"]: n
        for n in stored.get("nodes", [])
        if isinstance(n, dict) and isinstance(n.get("id"), str)
    }
    for node in restored["nodes"]:
        node_id = node.get("id") if isinstance(node, dict) else None
        for path in PROPERTY_PATHS:
            properties = _property_map(node, path)
            if properties is None:
                continue
            previous = (
                _property_map(stored_nodes.get(node_id), path)
                if isinstance(node_id, str)
                else None
            ) or {}
            for name, value in properties.items():
                if value != MASK:
                    continue
                if name not in previous:
                    raise GraphError(
                        f"ノード「{node_id}」: {name} は伏せた値のままです。値を入れてください"
                    )
                properties[name] = previous[name]
    return restored
