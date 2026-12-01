"""サービス ID の当て方と、どのワークフローで動くかの説明（#635・#642・#653）。

サービス ID は、呼ぶ側（クラウドの DB・server-local）と呼ばれる側（エミュレーターの DB）に
別々に保存される。ワークフローの `serviceIds` には、次の 3 つの書き方がある。

| 書き方 | 例 | 当たるサービス ID |
|---|---|---|
| 完全一致 | `kb-learn` | `kb-learn` だけ |
| 末尾 `*` | `kb-learn-*` | `kb-learn-` で始まるもの（後ろが接尾辞。`{name}` に入る） |
| `*` だけ（受け皿） | `*` | ほかに当たらないチャット。チャットのワークフローだけに書ける |

当てる順は、完全一致 → 末尾 `*`（前の部分が長いもの）→ 受け皿。どれにも当たらなければ
失敗にする。呼び出しの種類（チャット・学習・同期・削除）とワークフローの種類が違うときも
失敗にする（打ち間違いが黙って通らないように）。秘密（API キーなど）は扱わない。
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from waha_emulator.servicerun.sessions import SLOT_FILE, SLOT_QUESTION, SlotFile
from waha_emulator.workflows.validation import GraphError

WILDCARD = "*"
CATCH_ALL = WILDCARD
# 接尾辞は保存先のテーブル名（SQL）になるため、安全な文字だけにする。
# 大文字は、引用符なしのテーブル名が小文字になり、`HR` と `hr` が同じ保存先になるため認めない
SUFFIX_PATTERN = re.compile(r"^[a-z0-9_]{1,40}$")
INVALID_SUFFIX_MESSAGE = (
    "サービス ID の接尾辞が不正です（英小文字・数字・_ の 1〜40 文字）"
)
# 保存時に、`{name}` を入れた定義を検証するための接尾辞
SAMPLE_SUFFIX = "x"
# server-local の WahaClient が学習（execute_learning）・同期（execute_sync）で送るパラメータ
LEARNING_PARAMS = frozenset({"splitLength", "filepath"})
SYNC_PARAMS = frozenset({"start", "end"})


class WorkflowKind(StrEnum):
    """ワークフロー・呼び出しの種類。"""

    CHAT = "chat"
    LEARN = "learn"
    DELETE = "delete"
    SYNC = "sync"


KIND_LABELS: Mapping[WorkflowKind, str] = {
    WorkflowKind.CHAT: "チャット",
    WorkflowKind.LEARN: "学習",
    WorkflowKind.DELETE: "削除",
    WorkflowKind.SYNC: "同期",
}


class MatchSource(StrEnum):
    """サービス ID が、どの書き方の登録に当たったか。"""

    EXACT = "exact"
    PREFIX = "prefix"
    CATCH_ALL = "catch-all"
    UNREGISTERED = "unregistered"


UNREGISTERED_MESSAGE = "サービス ID「{service_id}」のワークフローが登録されていません"
CATCH_ALL_WARNING = (
    "このサービス ID は登録がないため、受け皿（サービス ID「*」）のワークフローで動きます。"
    "SecuAiGent 側のサービス ID の打ち間違いに注意してください"
)
UNREGISTERED_NOTE = (
    "このサービス ID は登録がないため、呼ぶと失敗します。"
    "ワークフローのサービス ID に足すか、SecuAiGent 側の打ち間違いを直してください"
)


def call_kind(
    params: Mapping[str, str], inputs: Mapping[str, SlotFile]
) -> WorkflowKind:
    """execute のパラメータと入力スロットから、呼び出しの種類を見分ける。

    Parameters
    ----------
    params : Mapping[str, str]
        execute のクエリパラメータ（sessionid を除く）。
    inputs : Mapping[str, SlotFile]
        アップロードされた入力スロット。

    Returns
    -------
    WorkflowKind
        同期（start・end）、学習（splitLength・filepath）、削除（質問がなく file がある）、
        それ以外はチャット。
    """
    if SYNC_PARAMS & params.keys():
        return WorkflowKind.SYNC
    if LEARNING_PARAMS & params.keys():
        return WorkflowKind.LEARN
    if SLOT_FILE in inputs and SLOT_QUESTION not in inputs:
        return WorkflowKind.DELETE
    return WorkflowKind.CHAT


def wildcard_prefix(service_id: str) -> str | None:
    """末尾 `*` のサービス ID なら、前の部分を返す。

    Parameters
    ----------
    service_id : str
        ワークフローに書いたサービス ID。

    Returns
    -------
    str | None
        前の部分（受け皿 `*` なら空文字列）。末尾 `*` でなければ None。
    """
    if service_id.endswith(WILDCARD):
        return service_id[: -len(WILDCARD)]
    return None


def check_service_ids(
    service_ids: tuple[str, ...], kind: WorkflowKind, uses_placeholder: bool
) -> None:
    """ワークフローのサービス ID の書き方を確かめる。

    Parameters
    ----------
    service_ids : tuple[str, ...]
        ワークフローのサービス ID。
    kind : WorkflowKind
        ワークフローの種類。
    uses_placeholder : bool
        ノードの接続の値に `{name}` を使っているか。

    Raises
    ------
    GraphError
        `*` が末尾以外にある・受け皿をチャット以外に書いた・`{name}` を使うのに
        末尾 `*` でないサービス ID があるとき。
    """
    for service_id in service_ids:
        where = f"サービス ID「{service_id}」"
        if service_id != service_id.strip():
            raise GraphError(f"{where}: 前後に空白は書けません")
        if WILDCARD in service_id[: -len(WILDCARD)]:
            raise GraphError(f"{where}: * は末尾に 1 つだけ書けます")
        if service_id == CATCH_ALL and kind != WorkflowKind.CHAT:
            raise GraphError(
                f"{where}: 受け皿（*）は、チャットのワークフローだけに書けます"
                "（登録のない学習・削除・同期を、決まった保存先に流さないため）"
            )
    if uses_placeholder:
        fixed = [s for s in service_ids if not wildcard_prefix(s) or s == CATCH_ALL]
        if fixed:
            raise GraphError(
                f"{{name}} を使うワークフローのサービス ID は、すべて末尾 * にしてください"
                f"（例: kb-learn-*）: {fixed}"
            )


def check_suffix(suffix: str) -> None:
    """接尾辞が、保存先の名前に使ってよい形かを確かめる。

    Parameters
    ----------
    suffix : str
        末尾 `*` のサービス ID に当たったときの、後ろの部分。

    Raises
    ------
    GraphError
        英小文字・数字・`_` の 1〜40 文字でないとき。
    """
    if SUFFIX_PATTERN.fullmatch(suffix) is None:
        raise GraphError(INVALID_SUFFIX_MESSAGE)


@dataclass(frozen=True)
class Match:
    """サービス ID が当たった登録。

    Attributes
    ----------
    workflow_id : str
        ワークフローの ID。
    source : MatchSource
        どの書き方に当たったか。
    pattern : str
        当たった登録（例: `kb-learn-*`）。
    suffix : str | None
        末尾 `*` に当たったときの接尾辞（受け皿・完全一致は None）。
    """

    workflow_id: str
    source: MatchSource
    pattern: str
    suffix: str | None = None


def match_service_id(
    service_id: str, registered: Mapping[str, str], kind: WorkflowKind
) -> Match | None:
    """サービス ID を、登録（サービス ID の書き方 → ワークフローの ID）に当てる。

    Parameters
    ----------
    service_id : str
        execute のサービス ID。
    registered : Mapping[str, str]
        ワークフローに書いたサービス ID → ワークフローの ID。
    kind : WorkflowKind
        呼び出しの種類（受け皿はチャットのときだけ使う）。

    Returns
    -------
    Match | None
        当たった登録。なければ None。
    """
    exact = registered.get(service_id)
    if exact is not None and WILDCARD not in service_id:
        return Match(exact, MatchSource.EXACT, service_id)
    prefixes = [
        (prefix, pattern)
        for pattern in registered
        if (prefix := wildcard_prefix(pattern))
        and service_id.startswith(prefix)
        and len(service_id) > len(prefix)
    ]
    if prefixes:
        prefix, pattern = max(prefixes, key=lambda p: len(p[0]))
        return Match(
            registered[pattern],
            MatchSource.PREFIX,
            pattern,
            service_id[len(prefix) :],
        )
    if kind == WorkflowKind.CHAT and CATCH_ALL in registered:
        return Match(registered[CATCH_ALL], MatchSource.CATCH_ALL, CATCH_ALL)
    return None


@dataclass(frozen=True)
class ModelSummary:
    """ノード 1 つが使うモデル。

    Attributes
    ----------
    node : str
        ノードの名前。
    role : str
        何に使うか（生成AI・検索の埋め込み・埋め込み）。
    vendor : str
        VENDOR の名前（ID は名前に直す）。
    model : str
        MODEL_NAME。
    """

    node: str
    role: str
    vendor: str
    model: str

    def to_json(self) -> dict[str, str]:
        """API の応答にする。

        Returns
        -------
        dict[str, str]
            node・role・vendor・model。
        """
        return {
            "node": self.node,
            "role": self.role,
            "vendor": self.vendor,
            "model": self.model,
        }


@dataclass(frozen=True)
class WorkflowInfo:
    """1 つのワークフローの説明（画面・API に出す）。

    Attributes
    ----------
    origin : str
        定義のある場所（例: `エディター（オンプレの DB の waha スキーマ）`）。
    workflow_id : str
        ワークフローの ID。
    workflow_name : str
        ワークフローの名前。
    kind : WorkflowKind
        ワークフローの種類。
    models : tuple[ModelSummary, ...]
        使うモデル（ノードの順）。
    """

    origin: str
    workflow_id: str
    workflow_name: str
    kind: WorkflowKind
    models: tuple[ModelSummary, ...] = ()


@dataclass(frozen=True)
class Resolution:
    """サービス ID が、どのワークフローで動くか。

    Attributes
    ----------
    service_id : str
        サービス ID。
    source : MatchSource
        どの書き方の登録に当たったか。
    info : WorkflowInfo | None
        ワークフローの説明（登録がなければ None）。
    pattern : str | None
        当たった登録（例: `kb-learn-*`）。
    error : str | None
        呼んでも動かない理由（接尾辞が不正・種類が違うなど）。
    """

    service_id: str
    source: MatchSource
    info: WorkflowInfo | None = None
    pattern: str | None = None
    error: str | None = None

    def notes(self) -> list[str]:
        """画面に出す注意。

        Returns
        -------
        list[str]
            注意の文（なければ空）。
        """
        if self.source == MatchSource.CATCH_ALL:
            return [CATCH_ALL_WARNING]
        if self.source == MatchSource.UNREGISTERED:
            return [UNREGISTERED_NOTE]
        return []

    def to_json(self) -> dict[str, Any]:
        """API の応答にする。

        Returns
        -------
        dict[str, Any]
            serviceId・source・pattern・origin・workflowId・workflowName・kind・models・
            error・notes。
        """
        info = self.info
        return {
            "serviceId": self.service_id,
            "source": self.source.value,
            "pattern": self.pattern,
            "origin": info.origin if info else None,
            "workflowId": info.workflow_id if info else None,
            "workflowName": info.workflow_name if info else None,
            "kind": info.kind.value if info else None,
            "models": [m.to_json() for m in info.models] if info else [],
            "error": self.error,
            "notes": self.notes(),
        }
