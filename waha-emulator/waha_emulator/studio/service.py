"""ワークフローの作成・更新・削除と、サービス ID への登録。"""

import asyncio
import base64
import binascii
import copy
import json
import logging
import os
import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

from embedding_adapter.constants import EMBEDDING_VENDOR_MAP
from embedding_adapter.constants import PropertyIds as EmbeddingPropertyIds
from generative_ai_adapter.constants import PropertyIds
from generative_ai_adapter.vendor import VENDOR_MAP
from retrieval_adapter.constants import VENDOR_NAMES, RetrievalPropertyIds

from waha_emulator.errors import EmulatorError
from waha_emulator.servicerun.sessions import (
    SLOT_ATTACHMENT,
    SLOT_FILE,
    SLOT_HISTORY,
    SLOT_QUESTION,
    SlotFile,
)
from waha_emulator.studio.context import (
    RuntimeDeps,
    Workflow,
    WorkflowError,
    WorkflowRequest,
)
from waha_emulator.studio.db_store import ServiceIdConflictError, WorkflowStore
from waha_emulator.studio.engine import FlowWorkflow
from waha_emulator.studio.flow import FlowDefinition, compile_flow, parse_flow
from waha_emulator.studio.nodes.embedding import OPERATION_LABELS, EmbeddingPlan
from waha_emulator.studio.nodes.llm import LlmPlan
from waha_emulator.studio.nodes.retrieval import RetrievalPlan
from waha_emulator.studio.service_ids import (
    CATCH_ALL,
    KIND_LABELS,
    UNREGISTERED_MESSAGE,
    Match,
    MatchSource,
    ModelSummary,
    Resolution,
    WorkflowInfo,
    WorkflowKind,
    check_suffix,
    match_service_id,
    wildcard_prefix,
)
from waha_emulator.studio.validation import GRAPH_ID_PATTERN, GraphError

logger = logging.getLogger(__name__)

# 画面の試し実行の上限（検証用の道具が、長い質問・長い待ちで詰まらないように）
RUN_QUESTION_MAX_LENGTH = 4000
RUN_TIMEOUT_SECONDS = 120
# 試し実行の添付ファイルは、画面が読んで base64 の JSON で送る。チャットの上限（200 MB）
# より小さくし、検証用の道具のメモリを使い切らないようにする
BYTES_PER_MB = 1024 * 1024
RUN_ATTACHMENT_MAX_MB = 20
RUN_ATTACHMENT_MAX_BYTES = RUN_ATTACHMENT_MAX_MB * BYTES_PER_MB
RUN_ATTACHMENT_FALLBACK_FILENAME = "attachment"
RUN_ATTACHMENT_DEFAULT_TYPE = "application/octet-stream"
RUN_HISTORY_MAX_COUNT = 50
RUN_HISTORY_CONTENT_MAX_LENGTH = 4000
# server-local が送る histories.json と同じ名前・役割（移植元 MessageHistoryContent）
RUN_HISTORY_FILENAME = "histories.json"
RUN_HISTORY_CONTENT_TYPE = "application/json"
HISTORY_ROLES = ("USER", "ASSISTANT")

MASK = "********"
# 名前がこれらで終わるプロパティの値は、応答で伏せる（`MAX_TOKENS` のような設定値は伏せない）
SECRET_NAME_SUFFIXES = ("API_KEY", "PASSWORD", "SECRET", "TOKEN")
# 値が環境変数の参照 1 つだけのときは、秘密そのものではないので伏せない
ENV_REFERENCE_ONLY = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
# Echo の API_KEY は外部に送られないダミー（エディターの新規ノードの既定値が echo）。
# DB 保存でも平文を許す。Echo のノードでも、検索の VDB_PASSWORD などは許さない
ECHO_VENDOR = "echo"
ECHO_DUMMY_SECRET_NAME = "API_KEY"

# 管理用 API・画面に出す、エディターの保存先の名前（保存先が分からないとき）
EDITOR_ORIGIN = "エディター"
# 末尾 * のサービス ID で作ったワークフローを覚えておく数の上限。接尾辞を変えながら
# 呼ばれても、作ったワークフローが増え続けないようにする（超えたら古いものから捨てる）
MAX_SUFFIX_WORKFLOWS = 256
ROLE_GENERATIVE_AI = "生成AI"
ROLE_RETRIEVAL = "検索（質問の埋め込み）"
ROLE_EMBEDDING = "埋め込み"
RUN_PARAMS = ("splitLength", "filepath", "start", "end")
RUN_PARAM_MAX_LENGTH = 1000
RUN_PART_IDS_MAX_COUNT = 1000
RUN_PART_ID_MAX_LENGTH = 200
PART_IDS_FILENAME = "partIds.txt"
PART_IDS_LINE_SEPARATOR = "\r\n"


class StudioNotFoundError(LookupError):
    """指定したワークフローがない。"""


class StudioRunError(ValueError):
    """試し実行ができない（質問が不正・時間切れ・ワークフローの失敗）。"""

    def __init__(self, status: int, message: str) -> None:
        """HTTP の状態と、画面に出すメッセージを持つ。

        Parameters
        ----------
        status : int
            HTTP の状態コード。
        message : str
            画面に出す理由。
        """
        super().__init__(message)
        self.status = status


def _bad_run_input(message: str) -> StudioRunError:
    """試し実行の入力の不正を、400 のエラーにする。

    Parameters
    ----------
    message : str
        画面に出す理由。

    Returns
    -------
    StudioRunError
        400 のエラー。
    """
    return StudioRunError(HTTPStatus.BAD_REQUEST, message)


def parse_run_attachment(value: Any) -> SlotFile | None:
    """試し実行の本文の `attachment` を、添付ファイルのスロットにする。

    Parameters
    ----------
    value : Any
        `{"filename": 名前, "contentType": 種類, "data": base64}`。省略は None。

    Returns
    -------
    SlotFile | None
        添付ファイル。省略なら None。

    Raises
    ------
    StudioRunError
        形が違う・base64 でない・空・大きすぎるとき（400）。
    """
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("data"), str):
        raise _bad_run_input(
            "attachment は {filename, contentType, data（base64）} にしてください"
        )
    filename = value.get("filename")
    content_type = value.get("contentType")
    if not isinstance(filename, str | None) or not isinstance(content_type, str | None):
        raise _bad_run_input(
            "attachment の filename・contentType は文字列にしてください"
        )
    # 上限を超える大きさの base64 は、デコードする前に断る（4 文字で 3 バイト）
    if len(value["data"]) > (RUN_ATTACHMENT_MAX_BYTES + 2) // 3 * 4:
        raise _bad_run_input(_attachment_too_large_message())
    try:
        data = base64.b64decode(value["data"], validate=True)
    except (binascii.Error, ValueError) as e:
        # ASCII 以外の文字は、binascii.Error ではなく ValueError になる
        raise _bad_run_input("attachment の data が base64 ではありません") from e
    if not data:
        raise _bad_run_input("添付ファイルが空です")
    if len(data) > RUN_ATTACHMENT_MAX_BYTES:
        raise _bad_run_input(_attachment_too_large_message())
    return SlotFile(
        filename or RUN_ATTACHMENT_FALLBACK_FILENAME,
        content_type or RUN_ATTACHMENT_DEFAULT_TYPE,
        data,
    )


def _attachment_too_large_message() -> str:
    """添付ファイルが大きすぎるときの理由を返す。

    Returns
    -------
    str
        上限の MB を含む理由。
    """
    return f"添付ファイルは {RUN_ATTACHMENT_MAX_MB} MB までです"


def parse_run_history(value: Any) -> SlotFile | None:
    """試し実行の本文の `history` を、会話履歴のスロット（server-local と同じ JSON）にする。

    Parameters
    ----------
    value : Any
        `[{"role": "USER" または "ASSISTANT", "content": 文章}, ...]`。省略・空は None。

    Returns
    -------
    SlotFile | None
        `histories.json`。省略・空なら None（server-local も、履歴がなければ送らない）。

    Raises
    ------
    StudioRunError
        配列でない・件数が多い・要素の形が違う・本文が長いとき（400）。
    """
    if value is None:
        return None
    if not isinstance(value, list):
        raise _bad_run_input("history は {role, content} の配列にしてください")
    if len(value) > RUN_HISTORY_MAX_COUNT:
        raise _bad_run_input(f"会話履歴は {RUN_HISTORY_MAX_COUNT} 件までです")
    histories: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict) or item.get("role") not in HISTORY_ROLES:
            raise _bad_run_input(
                f"会話履歴の role は {' か '.join(HISTORY_ROLES)} にしてください"
            )
        content = item.get("content")
        if not isinstance(content, str):
            raise _bad_run_input("会話履歴の content は文字列にしてください")
        if len(content) > RUN_HISTORY_CONTENT_MAX_LENGTH:
            raise _bad_run_input(
                f"会話履歴の 1 件は {RUN_HISTORY_CONTENT_MAX_LENGTH} 文字までです"
            )
        histories.append({"role": item["role"], "content": content})
    if not histories:
        return None
    # server-local（to_compact_json）と同じく、区切りに空白を入れない
    data = json.dumps(histories, ensure_ascii=False, separators=(",", ":"))
    return SlotFile(
        RUN_HISTORY_FILENAME, RUN_HISTORY_CONTENT_TYPE, data.encode("utf-8")
    )


class StudioConflictError(ValueError):
    """ワークフローの id、またはサービス ID が、他と重なっている。"""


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


@dataclass(frozen=True)
class RunInputs:
    """試し実行の入力（server-local から呼ばれたときと同じスロット・パラメータにする）。

    Attributes
    ----------
    question : str
        質問（チャット）。それ以外は空。
    attachment : SlotFile | None
        添付ファイル（チャット）。
    history : SlotFile | None
        会話履歴（チャット）。
    file : SlotFile | None
        学習するファイル（学習）、またはパート ID を 1 行ずつ書いたファイル（削除）。
    params : Mapping[str, str]
        execute のパラメータ（学習の `splitLength`・`filepath`、同期の `start`・`end`）。
    suffix : str | None
        末尾 `*` のサービス ID で呼ぶときの接尾辞。
    """

    question: str = ""
    attachment: SlotFile | None = None
    history: SlotFile | None = None
    file: SlotFile | None = None
    params: Mapping[str, str] | None = None
    suffix: str | None = None


def _run_text(body: Mapping[str, Any], key: str, max_length: int) -> str | None:
    """試し実行の本文から、省略できる文字列を取り出す。

    Parameters
    ----------
    body : Mapping[str, Any]
        本文。
    key : str
        項目名。
    max_length : int
        長さの上限。

    Returns
    -------
    str | None
        前後の空白を除いた値。省略・空は None。

    Raises
    ------
    StudioRunError
        文字列でない・長すぎるとき（400）。
    """
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > max_length:
        raise _bad_run_input(f"{key} は {max_length} 文字までの文字列にしてください")
    return value.strip() or None


def _part_ids_file(value: Any) -> SlotFile | None:
    """試し実行の本文の `partIds` を、削除の file スロット（1 行に 1 つ）にする。

    Parameters
    ----------
    value : Any
        パート ID の配列。省略は None。

    Returns
    -------
    SlotFile | None
        file スロット。省略・空なら None。

    Raises
    ------
    StudioRunError
        配列でない・件数が多い・要素が文字列でないとき（400）。
    """
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > RUN_PART_IDS_MAX_COUNT:
        raise _bad_run_input(
            f"partIds は {RUN_PART_IDS_MAX_COUNT} 件までの文字列の配列にしてください"
        )
    ids: list[str] = []
    for part_id in value:
        if not isinstance(part_id, str) or len(part_id) > RUN_PART_ID_MAX_LENGTH:
            raise _bad_run_input(
                f"partIds の要素は {RUN_PART_ID_MAX_LENGTH} 文字までの文字列にしてください"
            )
        if part_id.strip():
            ids.append(part_id.strip())
    if not ids:
        return None
    text = "".join(f"{part_id}{PART_IDS_LINE_SEPARATOR}" for part_id in ids)
    return SlotFile(PART_IDS_FILENAME, "text/plain", text.encode("utf-8"))


def parse_run_inputs(body: Any) -> RunInputs:
    """試し実行の本文を、入力にする。

    Parameters
    ----------
    body : Any
        `{"question", "attachment", "history", "file", "splitLength", "filepath",
        "start", "end", "partIds", "suffix"}`。どれも省略できる（ワークフローの種類ごとに
        要るものは、実行の前に確かめる）。

    Returns
    -------
    RunInputs
        入力。

    Raises
    ------
    StudioRunError
        本文がオブジェクトでない・値の形が違うとき（400）。
    """
    if not isinstance(body, dict):
        raise _bad_run_input("本文はオブジェクトにしてください")
    question = body.get("question", "")
    if not isinstance(question, str):
        raise _bad_run_input("question は文字列にしてください")
    params = {
        key: value
        for key in RUN_PARAMS
        if (value := _run_text(body, key, RUN_PARAM_MAX_LENGTH)) is not None
    }
    file = parse_run_attachment(body.get("file"))
    part_ids = _part_ids_file(body.get("partIds"))
    if file is not None and part_ids is not None:
        raise _bad_run_input("file と partIds は同時に書けません")
    return RunInputs(
        question=question,
        attachment=parse_run_attachment(body.get("attachment")),
        history=parse_run_history(body.get("history")),
        file=file or part_ids,
        params=params,
        suffix=_run_text(body, "suffix", RUN_PARAM_MAX_LENGTH),
    )


class FailingWorkflow:
    """いつも失敗するワークフロー（登録のないサービス ID・種類の違う呼び出し）。

    `/result` に理由を出すため、execute は受け付けてジョブを失敗にする。
    """

    def __init__(self, message: str) -> None:
        """失敗の理由を受け取る。

        Parameters
        ----------
        message : str
            `/result` に出す理由。
        """
        self.message = message

    async def run(self, request: WorkflowRequest) -> str:
        """いつも失敗する。

        Parameters
        ----------
        request : WorkflowRequest
            入力（使わない）。

        Returns
        -------
        str
            返らない（常に例外を送出する）。

        Raises
        ------
        WorkflowError
            常に送出する。
        """
        raise WorkflowError(self.message)


def _summarize(node_name: str, plan: Any) -> ModelSummary | None:
    """ノードのアダプタを動かす定義から、使うモデルを取り出す（秘密は取り出さない）。

    Parameters
    ----------
    node_name : str
        ノードの名前。
    plan : Any
        アダプタを動かす定義。

    Returns
    -------
    ModelSummary | None
        モデル。アダプタを動かさないノードは None。
    """
    names: Mapping[str, str]
    if isinstance(plan, LlmPlan):
        names, role = VENDOR_MAP, ROLE_GENERATIVE_AI
        vendor_id, model_id = PropertyIds.VENDOR, PropertyIds.MODEL_NAME
    elif isinstance(plan, RetrievalPlan):
        names, role = VENDOR_NAMES, ROLE_RETRIEVAL
        vendor_id = RetrievalPropertyIds.VENDOR
        model_id = RetrievalPropertyIds.MODEL_NAME
    elif isinstance(plan, EmbeddingPlan):
        names = EMBEDDING_VENDOR_MAP
        role = f"{ROLE_EMBEDDING}（{OPERATION_LABELS[plan.operation]}）"
        vendor_id = EmbeddingPropertyIds.VENDOR
        model_id = EmbeddingPropertyIds.MODEL_NAME
    else:
        return None
    vendor = plan.properties.get(vendor_id, "")
    return ModelSummary(
        node_name, role, names.get(vendor, vendor), plan.properties.get(model_id, "")
    )


class StudioService:
    """保存したワークフローを管理し、サービス ID からワークフローを選ぶ。

    ロックは 2 つ。更新系（作成・更新・削除・読み込み）は `_lock` で直列にする（サービス ID の
    重複確認がすり抜けないように。DB の読み書きの間も持つ）。メモリ上の対応表は `_maps_lock` で
    守り、短い間だけ持つ。servicerun の execute（イベントループの上で動く）が使う `resolve` は
    `_maps_lock` だけを取るため、画面の保存で DB が遅くても、チャットの呼び出しを止めない。
    """

    def __init__(
        self,
        store: WorkflowStore,
        deps: RuntimeDeps | None = None,
        environ: Mapping[str, str] | None = None,
        *,
        origin: str = EDITOR_ORIGIN,
    ) -> None:
        """保存場所と、アダプタを動かすときの部品を受け取る。

        Parameters
        ----------
        store : WorkflowStore
            保存場所（DB。テストではメモリ上の偽物）。
        deps : RuntimeDeps | None
            アダプタを動かすときの部品（テストでプロバイダ・DB を差し替える）。
        environ : Mapping[str, str] | None
            環境変数（`${名前}` の展開に使う）。None なら os.environ。
        origin : str
            保存先の名前（サービス ID の解決結果に、定義のある場所として出す）。
        """
        self._store = store
        self._origin = origin
        self._deps = deps or RuntimeDeps()
        self._environ = os.environ if environ is None else environ
        self._lock = threading.Lock()
        self._maps_lock = threading.Lock()
        self._raw: dict[str, dict[str, Any]] = {}
        self._graphs: dict[str, FlowDefinition] = {}
        self._workflows: dict[str, FlowWorkflow] = {}
        self._infos: dict[str, WorkflowInfo] = {}
        # 書いたサービス ID（完全一致・末尾 *・受け皿）→ ワークフローの ID
        self._service_ids: dict[str, str] = {}
        # 末尾 * で呼ばれたときの、（ワークフローの ID、接尾辞）→ ワークフロー
        self._suffix_workflows: dict[tuple[str, str], FlowWorkflow] = {}

    def load(self) -> None:
        """保存されたワークフローを読み、サービス ID で呼べるようにする。

        不正なもの・サービス ID が他と重なるものは、警告ログを出して読み飛ばす。
        """
        with self._lock:
            for graph_id, data in self._store.load_all():
                try:
                    graph, plans = self._build(data)
                    if graph.id != graph_id:
                        raise GraphError(
                            f"id（{graph.id}）が保存先の id（{graph_id}）と違います"
                        )
                    self._check_service_ids(graph)
                except (GraphError, StudioConflictError) as e:
                    logger.warning("Workflow skipped: id=%s, error=%s", graph_id, e)
                    continue
                self._activate(graph, data, plans)
            logger.info(
                "Workflows loaded: count=%d, serviceIds=%s",
                len(self._graphs),
                sorted(self._service_ids),
            )

    def list_workflows(self) -> list[dict[str, Any]]:
        """ワークフローの一覧を返す。

        Returns
        -------
        list[dict[str, Any]]
            ID・名前・サービス ID・種類（ID の順）。
        """
        with self._maps_lock:
            items: list[dict[str, Any]] = [
                {
                    "id": g.id,
                    "name": g.name,
                    "serviceIds": list(g.service_ids),
                    "kind": g.kind.value,
                }
                for g in self._graphs.values()
            ]
            return sorted(items, key=lambda item: str(item["id"]))

    def get(self, graph_id: str) -> dict[str, Any]:
        """ワークフローの定義を、秘密情報を伏せて返す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。

        Returns
        -------
        dict[str, Any]
            定義。

        Raises
        ------
        StudioNotFoundError
            ワークフローがないとき。
        """
        with self._maps_lock:
            raw = self._raw.get(graph_id)
            if raw is None:
                raise StudioNotFoundError(graph_id)
            return mask_secrets(raw)

    # ---- サービス ID → ワークフロー ----

    def resolve(
        self, service_id: str, kind: WorkflowKind
    ) -> tuple[Workflow, Resolution]:
        """execute のサービス ID と呼び出しの種類から、動かすワークフローを選ぶ。

        Parameters
        ----------
        service_id : str
            execute のサービス ID。
        kind : WorkflowKind
            呼び出しの種類。

        Returns
        -------
        tuple[Workflow, Resolution]
            ワークフローと、どの登録から選んだか。登録がない・種類が違うときは、
            いつも失敗するワークフロー。

        Raises
        ------
        EmulatorError
            末尾 `*` に当たり、`{name}` を使うワークフローなのに、接尾辞が不正なとき（400。
            接尾辞は保存先のテーブル名などに入るため）。保存先は作らない。
        """
        with self._maps_lock:
            found = match_service_id(service_id, self._service_ids, kind)
            if found is None:
                message = UNREGISTERED_MESSAGE.format(service_id=service_id)
                return FailingWorkflow(message), Resolution(
                    service_id, MatchSource.UNREGISTERED, error=message
                )
            resolution = self._resolution(service_id, found)
            graph = self._graphs[found.workflow_id]
            if graph.kind != kind:
                message = (
                    f"サービス ID「{service_id}」は{KIND_LABELS[graph.kind]}の"
                    f"ワークフロー「{graph.id}」ですが、{KIND_LABELS[kind]}として"
                    "呼ばれました。SecuAiGent 側のサービス ID の入れ場所を確かめてください"
                )
                return FailingWorkflow(message), Resolution(
                    service_id, found.source, resolution.info, found.pattern, message
                )
            if found.suffix is None or not graph.uses_placeholder():
                return self._workflows[graph.id], resolution
            try:
                check_suffix(found.suffix)
            except GraphError as e:
                raise EmulatorError(HTTPStatus.BAD_REQUEST, str(e)) from e
            return self._suffix_workflow(graph, found.suffix), resolution

    def explain(self, service_id: str) -> Resolution:
        """サービス ID が呼ばれたら、どのワークフローで動くかを返す（ワークフローは作らない）。

        受け皿（`*`）はチャットのときだけ使うため、チャットとして当てる。

        Parameters
        ----------
        service_id : str
            サービス ID。

        Returns
        -------
        Resolution
            どのワークフローで動くか。接尾辞が不正なら `error` に理由を入れる。
        """
        with self._maps_lock:
            found = match_service_id(service_id, self._service_ids, WorkflowKind.CHAT)
            if found is None:
                return Resolution(
                    service_id,
                    MatchSource.UNREGISTERED,
                    error=UNREGISTERED_MESSAGE.format(service_id=service_id),
                )
            resolution = self._resolution(service_id, found)
            uses_name = self._graphs[found.workflow_id].uses_placeholder()
            if found.suffix is not None and uses_name:
                try:
                    check_suffix(found.suffix)
                except GraphError as e:
                    return Resolution(
                        service_id, found.source, resolution.info, found.pattern, str(e)
                    )
            return resolution

    def service_id_entries(self) -> dict[str, list[dict[str, Any]]]:
        """登録のあるサービス ID を、書き方ごとに返す（画面の「サービス ID を調べる」）。

        Returns
        -------
        dict[str, list[dict[str, Any]]]
            `services`（完全一致）・`templates`（末尾 `*`）・`catchAll`（受け皿。0 か 1 件）。
            どれもサービス ID の順。
        """
        with self._maps_lock:
            entries: dict[str, list[dict[str, Any]]] = {
                "services": [],
                "templates": [],
                "catchAll": [],
            }
            for pattern in sorted(self._service_ids):
                info = self._infos[self._service_ids[pattern]]
                prefix = wildcard_prefix(pattern)
                if prefix is None:
                    source, group = MatchSource.EXACT, "services"
                elif prefix:
                    source, group = MatchSource.PREFIX, "templates"
                else:
                    source, group = MatchSource.CATCH_ALL, "catchAll"
                entries[group].append(
                    Resolution(pattern, source, info, pattern).to_json()
                )
            return entries

    def _resolution(self, service_id: str, found: Match) -> Resolution:
        """当たった登録の説明を作る。

        Parameters
        ----------
        service_id : str
            サービス ID。
        found : Match
            当たった登録。

        Returns
        -------
        Resolution
            説明。
        """
        return Resolution(
            service_id, found.source, self._infos[found.workflow_id], found.pattern
        )

    def _suffix_workflow(self, graph: FlowDefinition, suffix: str) -> FlowWorkflow:
        """接尾辞を `{name}` に入れたワークフローを作る（作ったものは覚えて使い回す）。

        Parameters
        ----------
        graph : FlowDefinition
            ワークフローの定義。
        suffix : str
            接尾辞（検証済み）。

        Returns
        -------
        FlowWorkflow
            ワークフロー。

        Raises
        ------
        EmulatorError
            接尾辞を入れた定義が不正なとき（400）。
        """
        if not graph.uses_placeholder():
            return self._workflows[graph.id]
        key = (graph.id, suffix)
        cached = self._suffix_workflows.get(key)
        if cached is not None:
            return cached
        try:
            plans = compile_flow(graph, self._environ, suffix)
        except GraphError as e:
            raise EmulatorError(HTTPStatus.BAD_REQUEST, str(e)) from e
        workflow = FlowWorkflow(graph, plans, self._deps)
        if len(self._suffix_workflows) >= MAX_SUFFIX_WORKFLOWS:
            self._suffix_workflows.pop(next(iter(self._suffix_workflows)))
        self._suffix_workflows[key] = workflow
        return workflow

    # ---- 試し実行 ----

    async def run(self, graph_id: str, inputs: RunInputs) -> dict[str, Any]:
        """保存したワークフローを 1 回動かす（画面の試し実行）。

        server-local を通さず、サービス ID で呼ばれたときと同じワークフローを動かす。
        未保存の編集内容は動かさない（保存済みのものだけ）。ノードごとの
        受け取ったもの・渡したものも返す。ノードの失敗は、例外にせず `error` に入れる
        （どこまで動いたかを画面で見せるため）。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        inputs : RunInputs
            入力（ワークフローの種類に合うものを使う）。

        Returns
        -------
        dict[str, Any]
            `output`（outputfile の中身。失敗は None）・`error`（失敗の理由）・
            `steps`（ノードごとの記録）・`serviceId`（呼んだことにしたサービス ID）。

        Raises
        ------
        StudioNotFoundError
            ワークフローがないとき。
        StudioRunError
            入力が足りない・不正なとき、時間切れのとき。
        """
        with self._maps_lock:
            graph = self._graphs.get(graph_id)
            if graph is None:
                raise StudioNotFoundError(graph_id)
            service_id, workflow = self._run_target(graph, inputs.suffix)
        request = WorkflowRequest(
            service_id=service_id,
            params=dict(inputs.params or {}),
            inputs=self._run_slots(graph.kind, inputs),
            stream=None,
        )
        try:
            async with asyncio.timeout(RUN_TIMEOUT_SECONDS):
                trace = await workflow.run_traced(request)
        except TimeoutError as e:
            raise StudioRunError(
                HTTPStatus.GATEWAY_TIMEOUT,
                f"{RUN_TIMEOUT_SECONDS} 秒以内に終わりませんでした",
            ) from e
        return {
            "output": trace.output,
            "error": trace.error,
            "steps": [step.to_json() for step in trace.steps],
            "serviceId": service_id,
        }

    def _run_target(
        self, graph: FlowDefinition, suffix: str | None
    ) -> tuple[str, FlowWorkflow]:
        """試し実行で呼んだことにするサービス ID と、動かすワークフローを決める。

        Parameters
        ----------
        graph : FlowDefinition
            ワークフローの定義。
        suffix : str | None
            接尾辞（完全一致・受け皿のサービス ID がないとき必須）。

        Returns
        -------
        tuple[str, FlowWorkflow]
            サービス ID と、ワークフロー。

        Raises
        ------
        StudioRunError
            接尾辞が要るのにない・不正なとき（400）。
        """
        exact = [s for s in graph.service_ids if wildcard_prefix(s) is None]
        if exact and suffix is None:
            return exact[0], self._workflows[graph.id]
        prefixes = [p for s in graph.service_ids if (p := wildcard_prefix(s))]
        if not prefixes:
            # 受け皿（*）だけのワークフローは、接尾辞なしで動かす
            return graph.service_ids[0], self._workflows[graph.id]
        if suffix is None and CATCH_ALL in graph.service_ids:
            # 受け皿も持つワークフローは、接尾辞がなければ受け皿として動かす
            return CATCH_ALL, self._workflows[graph.id]
        if suffix is None:
            raise _bad_run_input(
                "サービス ID が末尾 * のワークフローは、接尾辞（suffix）を入れて"
                "試してください（例: hr）"
            )
        try:
            if graph.uses_placeholder():
                check_suffix(suffix)
            workflow = self._suffix_workflow(graph, suffix)
        except GraphError as e:
            raise _bad_run_input(str(e)) from e
        except EmulatorError as e:
            raise _bad_run_input(e.message) from e
        return prefixes[0] + suffix, workflow

    @staticmethod
    def _run_slots(kind: WorkflowKind, inputs: RunInputs) -> dict[str, SlotFile]:
        """試し実行の入力を、server-local から呼ばれたときと同じスロットにする。

        Parameters
        ----------
        kind : WorkflowKind
            ワークフローの種類。
        inputs : RunInputs
            入力。

        Returns
        -------
        dict[str, SlotFile]
            入力スロット。

        Raises
        ------
        StudioRunError
            ワークフローの種類に要る入力がないとき（400）。
        """
        params = inputs.params or {}
        if kind == WorkflowKind.CHAT:
            text = inputs.question.strip()
            if not text:
                raise _bad_run_input("質問を入力してください")
            if len(text) > RUN_QUESTION_MAX_LENGTH:
                raise _bad_run_input(f"質問は {RUN_QUESTION_MAX_LENGTH} 文字までです")
            slots = {
                SLOT_QUESTION: SlotFile(
                    "question.txt", "text/plain", text.encode("utf-8")
                )
            }
            if inputs.attachment is not None:
                slots[SLOT_ATTACHMENT] = inputs.attachment
            if inputs.history is not None:
                slots[SLOT_HISTORY] = inputs.history
            return slots
        if (
            kind == WorkflowKind.LEARN
            and inputs.file is None
            and not params.get("filepath")
        ):
            raise _bad_run_input("学習するファイル（file）か filepath を入れてください")
        if kind == WorkflowKind.DELETE and inputs.file is None:
            raise _bad_run_input("削除するパート ID（partIds）を入れてください")
        if kind == WorkflowKind.SYNC and not (params.keys() & {"start", "end"}):
            raise _bad_run_input("同期の start・end を入れてください")
        return {SLOT_FILE: inputs.file} if inputs.file is not None else {}

    # ---- 作成・更新・削除 ----

    def validate(self, data: Any) -> None:
        """保存せずに、定義が正しいかを確かめる。

        Parameters
        ----------
        data : Any
            定義（JSON の値）。

        Raises
        ------
        GraphError
            定義が不正なとき。
        StudioConflictError
            サービス ID が、他のワークフローと重なるとき。
        """
        with self._lock:
            resolved = self._resolve_masked(data)
            self._check_plaintext_secrets(resolved)
            graph, _ = self._build(resolved)
            self._check_service_ids(graph)

    def create(self, data: Any) -> dict[str, Any]:
        """ワークフローを作り、すぐ呼べるようにする。

        Parameters
        ----------
        data : Any
            定義（JSON の値）。

        Returns
        -------
        dict[str, Any]
            作った定義（秘密情報を伏せたもの）。

        Raises
        ------
        GraphError
            定義が不正なとき。
        StudioConflictError
            id・サービス ID が他と重なるとき。
        """
        with self._lock:
            # 作成では引き継ぐ保存済みの値がないため、伏せた値のままの定義は弾く
            checked = restore_masked_values(data, {})
            self._check_plaintext_secrets(checked)
            graph, plans = self._build(checked)
            if graph.id in self._graphs or self._store.exists(graph.id):
                raise StudioConflictError(f"id「{graph.id}」は、すでにあります")
            self._check_service_ids(graph)
            self._write(graph.id, checked)
            self._activate(graph, checked, plans)
            return mask_secrets(checked)

    def update(self, graph_id: str, data: Any) -> dict[str, Any]:
        """ワークフローを更新し、すぐ反映する。

        Parameters
        ----------
        graph_id : str
            更新するワークフローの ID。
        data : Any
            定義（JSON の値）。伏せた値（`********`）は、保存済みの値を引き継ぐ。

        Returns
        -------
        dict[str, Any]
            更新した定義（秘密情報を伏せたもの）。

        Raises
        ------
        StudioNotFoundError
            ワークフローがないとき。
        GraphError
            定義が不正なとき・id が一致しないとき。
        StudioConflictError
            サービス ID が他と重なるとき。
        """
        with self._lock:
            if graph_id not in self._graphs:
                raise StudioNotFoundError(graph_id)
            restored = restore_masked_values(data, self._raw[graph_id])
            self._check_plaintext_secrets(restored)
            graph, plans = self._build(restored)
            if graph.id != graph_id:
                raise GraphError("本文の id が、パスの id と違います")
            self._check_service_ids(graph)
            # 失敗しうる処理（組み立て・保存）を、登録を変える前に済ませる。
            # 途中で失敗しても、元の保存と登録が残る
            self._write(graph_id, restored)
            self._deactivate(graph_id)
            self._activate(graph, restored, plans)
            return mask_secrets(restored)

    def delete(self, graph_id: str) -> None:
        """ワークフローを消し、サービス ID の登録を外す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。

        Raises
        ------
        StudioNotFoundError
            ワークフローがないとき。
        """
        with self._lock:
            if graph_id in self._graphs:
                self._store.delete(graph_id)
                self._deactivate(graph_id)
                return
            # 読み込めなかった定義（版 3 以外・不正な定義）も、保存先にあれば消す。
            # 残っていると、同じ ID・サービス ID で作り直せないため
            if GRAPH_ID_PATTERN.fullmatch(graph_id) is None or not self._store.exists(
                graph_id
            ):
                raise StudioNotFoundError(graph_id)
            self._store.delete(graph_id)

    def _check_plaintext_secrets(self, data: Any) -> None:
        """定義に平文の秘密がないことを確かめる（DB に秘密を入れないため）。

        Parameters
        ----------
        data : Any
            定義（伏せた値を戻した後のもの）。

        Raises
        ------
        GraphError
            平文の秘密があるとき（ノードとプロパティの名前を示す。値は示さない）。
        """
        found = find_plaintext_secrets(data)
        if found:
            where = "、".join(
                f"ノード「{node_id}」の {name}" for node_id, name in found
            )
            raise GraphError(
                f"{where} は平文です。DB には秘密の値を保存しないため、"
                "${環境変数} の参照で書いてください"
            )

    def _write(self, graph_id: str, data: dict[str, Any]) -> None:
        """保存場所に書く。DB の一意制約によるサービス ID の重なりは 409 にする。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        data : dict[str, Any]
            定義。

        Raises
        ------
        StudioConflictError
            サービス ID が、別のワークフローと重なるとき。
        """
        try:
            self._store.write(graph_id, data)
        except ServiceIdConflictError as e:
            raise StudioConflictError(str(e)) from e

    def _resolve_masked(self, data: Any) -> Any:
        """検証のとき、伏せた値を保存済みの値に戻す（保存済みのものがあれば）。

        Parameters
        ----------
        data : Any
            定義（JSON の値）。

        Returns
        -------
        Any
            戻した定義。保存済みの定義がなければ、そのまま。
        """
        graph_id = data.get("id") if isinstance(data, dict) else None
        stored = self._raw.get(graph_id, {}) if isinstance(graph_id, str) else {}
        return restore_masked_values(data, stored)

    def _build(self, data: Any) -> tuple[FlowDefinition, dict[str, Any]]:
        """定義を検証し、アダプタを動かす定義にする。

        Parameters
        ----------
        data : Any
            定義（JSON の値）。

        Returns
        -------
        tuple[FlowDefinition, dict[str, Any]]
            ワークフローの定義と、ノードごとのアダプタを動かす定義（`{name}` を使う
            ワークフローは、検証用の接尾辞で作ったもの）。

        Raises
        ------
        GraphError
            定義が不正なとき。
        """
        flow = parse_flow(data)
        return flow, compile_flow(flow, self._environ)

    def _check_service_ids(self, graph: FlowDefinition) -> None:
        """サービス ID が、他のワークフローと重ならないことを確かめる。

        Parameters
        ----------
        graph : FlowDefinition
            ワークフローの定義。

        Raises
        ------
        StudioConflictError
            他のワークフローが同じサービス ID を使っているとき。
        """
        for other in self._graphs.values():
            if other.id == graph.id:
                continue
            duplicated = set(other.service_ids) & set(graph.service_ids)
            if duplicated:
                raise StudioConflictError(
                    f"サービス ID {sorted(duplicated)} は、ワークフロー「{other.id}」が使っています"
                )

    def _workflow_info(
        self, graph: FlowDefinition, plans: Mapping[str, Any]
    ) -> WorkflowInfo:
        """サービス ID の解決結果に出す、ワークフローの説明を作る。

        Parameters
        ----------
        graph : FlowDefinition
            ワークフローの定義。
        plans : Mapping[str, Any]
            ノードごとのアダプタを動かす定義。

        Returns
        -------
        WorkflowInfo
            保存先・ワークフローの ID と名前・種類・ノードごとのモデル。
        """
        models = [
            summary
            for node in graph.nodes
            if (summary := _summarize(node.name, plans.get(node.id))) is not None
        ]
        return WorkflowInfo(
            self._origin, graph.id, graph.name, graph.kind, tuple(models)
        )

    def _activate(
        self, graph: FlowDefinition, data: dict[str, Any], plans: Mapping[str, Any]
    ) -> None:
        """ワークフローを覚え、サービス ID で呼べるようにする（失敗しない処理だけ）。

        Parameters
        ----------
        graph : FlowDefinition
            ワークフローの定義。
        data : dict[str, Any]
            保存した定義（JSON の値）。
        plans : Mapping[str, Any]
            ノードごとのアダプタを動かす定義。
        """
        workflow = FlowWorkflow(graph, plans, self._deps)
        info = self._workflow_info(graph, plans)
        with self._maps_lock:
            self._graphs[graph.id] = graph
            self._raw[graph.id] = data
            self._workflows[graph.id] = workflow
            self._infos[graph.id] = info
            for service_id in graph.service_ids:
                self._service_ids[service_id] = graph.id

    def _deactivate(self, graph_id: str) -> None:
        """ワークフローのサービス ID の登録を外し、覚えているものを消す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        """
        with self._maps_lock:
            graph = self._graphs.pop(graph_id)
            self._raw.pop(graph_id, None)
            self._workflows.pop(graph_id, None)
            self._infos.pop(graph_id, None)
            for service_id in graph.service_ids:
                self._service_ids.pop(service_id, None)
            for key in [k for k in self._suffix_workflows if k[0] == graph_id]:
                del self._suffix_workflows[key]
