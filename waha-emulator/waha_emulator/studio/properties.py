"""ノードの接続のプロパティ（アダプタのプロパティ名 → 値）の検証。

生成AI・検索・埋め込みのノードの `config.properties` を、アダプタのプロパティ ID → 値にする。

- プロパティは移植元の PropertyIds の名前で書く（`VENDOR` などは名前でも ID でもよい）
- 値の `${環境変数}` は、ワークフローを組み立てるときに展開する（API キーを DB に書かないため）
- `OUTPUT_DIR` などエミュレーターがジョブごとに決めるものは書けない
- アダプタの保存時チェック（`validate_property`）を通す
- 値の `{name}` は、末尾 `*` のサービス ID で呼ばれたときの接尾辞に置き換える
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from embedding_adapter.app import App as EmbeddingApp
from embedding_adapter.constants import EMBEDDING_VENDOR_MAP, VDB_VENDOR_MAP
from embedding_adapter.constants import PropertyIds as EmbeddingPropertyIds
from generative_ai_adapter.app import App
from generative_ai_adapter.constants import PropertyIds
from generative_ai_adapter.vendor import VENDOR_MAP
from retrieval_adapter.app import App as RetrievalApp
from retrieval_adapter.constants import (
    RERANK_VENDOR_NAMES,
    VDB_VENDOR_NAMES,
    VENDOR_NAMES,
    RetrievalPropertyIds,
)

from waha_emulator.studio.validation import GraphError

# エミュレーターがジョブごとに決めるため、ノードに書けない名前
GENERATIVE_AI_RESERVED = frozenset(
    {"OUTPUT_DIR", "REASONING_OUTPUT_PATH", "TEXT_DATA_JSON_FILE_PATH"}
)
RETRIEVAL_RESERVED = frozenset({"OUTPUT_DIR", "TEXT_DATA_JSON_FILE_PATH"})
EMBEDDING_RESERVED = frozenset({"OUTPUT_DIR"})
NAME_PLACEHOLDER = "{name}"
_ENV_REFERENCE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

# echo はキーなしで動くが、core のプロバイダ設定は URL・キー・モデル名を必須に
# するため、使われない値を入れておく
ECHO_PROPERTIES = {
    "VENDOR": "Echo",
    "URL": "http://echo.invalid",
    "API_KEY": "echo",
    "MODEL_NAME": "echo",
}


def expand_env(value: str, environ: Mapping[str, str]) -> str:
    """`${名前}` を環境変数の値に置き換える。

    Parameters
    ----------
    value : str
        値。
    environ : Mapping[str, str]
        環境変数。

    Returns
    -------
    str
        置き換えた値。

    Raises
    ------
    GraphError
        環境変数がないとき。
    """

    def replace(match: re.Match[str]) -> str:
        """1 つの参照を置き換える。

        Parameters
        ----------
        match : re.Match[str]
            `${名前}` の一致。

        Returns
        -------
        str
            環境変数の値。

        Raises
        ------
        GraphError
            環境変数がないとき。
        """
        name = match.group(1)
        if name not in environ:
            raise GraphError(f"環境変数 {name} が設定されていません")
        return environ[name]

    return _ENV_REFERENCE.sub(replace, value)


def _name_resolver(names: Mapping[str, str], label: str) -> Callable[[str], str]:
    """「ID → 名前」の表から、名前（大文字小文字は無視）または ID を ID にする関数を作る。

    Parameters
    ----------
    names : Mapping[str, str]
        ID → 名前。
    label : str
        エラーメッセージに使うプロパティ名。

    Returns
    -------
    Callable[[str], str]
        名前または ID を受け取り、ID を返す関数。未知なら `GraphError`。
    """
    by_name = {name.lower(): key for key, name in names.items()}

    def resolve(value: str) -> str:
        """名前または ID を ID にする。

        Parameters
        ----------
        value : str
            名前または ID。

        Returns
        -------
        str
            ID。

        Raises
        ------
        GraphError
            未知の値のとき。
        """
        if value in names:
            return value
        key = by_name.get(value.lower())
        if key is None:
            raise GraphError(f"{label} が不正です: {value}")
        return key

    return resolve


@dataclass(frozen=True)
class PropertyKind:
    """アダプタごとのプロパティの決まり。

    Attributes
    ----------
    ids : Callable[[], Mapping[str, int]]
        名前 → ID の表を返す関数。
    reserved : frozenset[str]
        エミュレーターが決めるため書けない名前。
    resolvers : Mapping[str, Callable[[str], str]]
        名前でも書けるプロパティの、値を ID にする関数。
    validate : Callable[[], Callable[[int, str], object]]
        アダプタの保存時チェックを返す関数（アダプタは使うときに作る）。
    """

    ids: Callable[[], Mapping[str, int]]
    reserved: frozenset[str]
    resolvers: Mapping[str, Callable[[str], str]]
    validate: Callable[[], Callable[[int, str], object]]


GENERATIVE_AI = PropertyKind(
    PropertyIds.by_name,
    GENERATIVE_AI_RESERVED,
    {"VENDOR": _name_resolver(VENDOR_MAP, "VENDOR")},
    lambda: App().validate_property,
)
RETRIEVAL = PropertyKind(
    RetrievalPropertyIds.by_name,
    RETRIEVAL_RESERVED,
    {
        "VENDOR": _name_resolver(VENDOR_NAMES, "VENDOR"),
        "VDB_VENDOR": _name_resolver(VDB_VENDOR_NAMES, "VDB_VENDOR"),
        "PROVIDER_LLM_RERANK_PROVIDER": _name_resolver(
            RERANK_VENDOR_NAMES, "PROVIDER_LLM_RERANK_PROVIDER"
        ),
    },
    lambda: RetrievalApp().validate_property,
)
EMBEDDING = PropertyKind(
    EmbeddingPropertyIds.by_name,
    EMBEDDING_RESERVED,
    {
        "VENDOR": _name_resolver(EMBEDDING_VENDOR_MAP, "VENDOR"),
        "VDB_VENDOR": _name_resolver(VDB_VENDOR_MAP, "VDB_VENDOR"),
    },
    lambda: EmbeddingApp().validate_property,
)


def parse_properties(
    raw: Mapping[str, Any],
    environ: Mapping[str, str],
    where: str,
    kind: PropertyKind,
) -> dict[int, str]:
    """プロパティの名前 → 値を ID → 値にし、アダプタの保存時チェックを通す。

    Parameters
    ----------
    raw : Mapping[str, Any]
        ノードの `config.properties`（`{name}` は置き換え済み）。
    environ : Mapping[str, str]
        環境変数。
    where : str
        エラーメッセージに出す場所（`ノード「…」`）。
    kind : PropertyKind
        どのアダプタのプロパティか。

    Returns
    -------
    dict[int, str]
        ID → 値。

    Raises
    ------
    GraphError
        名前・値が不正なとき、参照した環境変数がないとき。
    """
    known = kind.ids()
    check = kind.validate()
    result: dict[int, str] = {}
    for name, value in raw.items():
        if name in kind.reserved:
            raise GraphError(
                f"{where}: {name} はエミュレーターが決めるため設定できません"
            )
        if name not in known:
            raise GraphError(f"{where}: 未知のプロパティです: {name}")
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise GraphError(f"{where}: {name} の値は文字列にしてください")
        try:
            text = expand_env(str(value), environ)
        except GraphError as e:
            raise GraphError(f"{where}: {name}: {e}") from e
        resolver = kind.resolvers.get(name)
        if resolver is not None:
            try:
                text = resolver(text)
            except GraphError as e:
                raise GraphError(f"{where}: {e}") from e
        try:
            check(known[name], text)
        except (RuntimeError, ValueError) as e:
            raise GraphError(f"{where}: {name}: {e}") from e
        result[known[name]] = text
    return result


def uses_placeholder(properties: Mapping[str, Any]) -> bool:
    """プロパティの値に `{name}` が 1 つでもあるかを返す。

    Parameters
    ----------
    properties : Mapping[str, Any]
        ノードの `config.properties`。

    Returns
    -------
    bool
        `{name}` を含む値があるとき True。
    """
    return any(
        isinstance(value, str) and NAME_PLACEHOLDER in value
        for value in properties.values()
    )


def substitute_name(properties: Mapping[str, Any], name: str) -> dict[str, Any]:
    """プロパティの値の `{name}` を接尾辞に置き換えた複製を返す。

    Parameters
    ----------
    properties : Mapping[str, Any]
        ノードの `config.properties`。
    name : str
        接尾辞。

    Returns
    -------
    dict[str, Any]
        置き換えたプロパティ。元の値は変えない。
    """
    return {
        key: value.replace(NAME_PLACEHOLDER, name) if isinstance(value, str) else value
        for key, value in properties.items()
    }
