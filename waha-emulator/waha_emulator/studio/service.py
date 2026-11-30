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
from collections.abc import Callable, Mapping
from http import HTTPStatus
from typing import Any

from waha_emulator.sessions import (
    SLOT_ATTACHMENT,
    SLOT_HISTORY,
    SLOT_QUESTION,
    SlotFile,
)
from waha_emulator.studio.db_store import ServiceIdConflictError
from waha_emulator.studio.engine import FlowWorkflow, RunTrace
from waha_emulator.studio.flow import (
    FLOW_VERSION,
    RETIRED_FLOW_VERSION,
    RETIRED_VERSION_MESSAGE,
    FlowDefinition,
    compile_flow,
    parse_flow,
)
from waha_emulator.studio.graph import (
    GraphDefinition,
    compile_graph,
    parse_graph,
)
from waha_emulator.studio.store import ChangeAction, GraphStore, WorkflowStore
from waha_emulator.studio.validation import GraphError
from waha_emulator.workflow_config import WorkflowDefinition
from waha_emulator.workflows.base import Workflow, WorkflowError, WorkflowRequest
from waha_emulator.workflows.registry import WorkflowRegistry
from waha_emulator.workflows.resolution import (
    ModelSummary,
    WorkflowInfo,
    summarize_definition,
)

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

# 版 1（鎖）と版 3（線に沿って値が流れる）のどちらの定義か。id・name・service_ids を持つ
Definition = GraphDefinition | FlowDefinition
# 版 1 は、アダプターを動かす定義 1 つ。版 3 は、生成AI・検索ノードの ID → 定義
Plan = WorkflowDefinition | Mapping[str, WorkflowDefinition]
WorkflowFactory = Callable[[Definition, Plan], Workflow]
# 管理用 API・画面に出す、エディターの保存先の名前（保存先が分からないとき）
EDITOR_ORIGIN = "エディター"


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


# ノードの中の、プロパティ（接続の設定）の場所。版 1 はノード直下、版 3 は config の中
PROPERTY_PATHS: tuple[tuple[str, ...], ...] = (
    ("properties",),
    ("config", "properties"),
)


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
    何もせずそのまま返す（形の誤りは、`parse_graph` が 400 にする）。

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


def _is_retired(data: Any) -> bool:
    """読み込みをやめた版（版 2）の定義かを返す。

    Parameters
    ----------
    data : Any
        保存してある定義（JSON の値）。

    Returns
    -------
    bool
        版 2 なら True。
    """
    return isinstance(data, dict) and data.get("version") == RETIRED_FLOW_VERSION


def _raw_name(data: Any, graph_id: str) -> str:
    """読み込めなかった定義の名前を、一覧に出すために取り出す。

    Parameters
    ----------
    data : Any
        保存してある定義（JSON の値）。
    graph_id : str
        ワークフローの ID（名前がないときに使う）。

    Returns
    -------
    str
        名前。
    """
    name = data.get("name") if isinstance(data, dict) else None
    return name if isinstance(name, str) and name.strip() else graph_id


async def _run_with_trace(workflow: Workflow, request: WorkflowRequest) -> RunTrace:
    """ワークフローを動かし、ノードごとの記録を返す（版 1 は記録なし）。

    Parameters
    ----------
    workflow : Workflow
        動かすワークフロー。
    request : WorkflowRequest
        入力。

    Returns
    -------
    RunTrace
        出力（失敗したら理由）と記録。
    """
    if isinstance(workflow, FlowWorkflow):
        return await workflow.run_traced(request)
    try:
        return RunTrace(await workflow.run(request), None, [])
    except WorkflowError as e:
        return RunTrace(None, str(e), [])


class StudioService:
    """保存したワークフローを管理し、サービス ID で呼べるようにする。

    更新系は 1 つのロックで直列にする（サービス ID の重複確認がすり抜けないように）。
    """

    def __init__(
        self,
        store: WorkflowStore,
        registry: WorkflowRegistry,
        workflow_factory: WorkflowFactory,
        environ: Mapping[str, str] | None = None,
        *,
        origin: str = EDITOR_ORIGIN,
    ) -> None:
        """保存場所・レジストリ・ワークフローを作る関数を受け取る。

        Parameters
        ----------
        store : WorkflowStore
            保存場所（ファイルか DB）。
        registry : WorkflowRegistry
            サービス ID → ワークフローの対応。
        workflow_factory : WorkflowFactory
            定義からワークフローを作る関数。
        environ : Mapping[str, str] | None
            環境変数（`${名前}` の展開に使う）。None なら os.environ。
        origin : str
            保存先の名前（サービス ID の解決結果に、定義のある場所として出す）。
        """
        self._store = store
        self._origin = origin
        self._registry = registry
        self._factory = workflow_factory
        self._environ = os.environ if environ is None else environ
        self._lock = threading.Lock()
        self._raw: dict[str, dict[str, Any]] = {}
        self._graphs: dict[str, Definition] = {}
        # 保存場所にあるが、読み込みをやめた版 2 のワークフロー。ID → (名前, 理由)。
        # 一覧に理由つきで出し、削除だけできるようにする
        self._skipped: dict[str, tuple[str, str]] = {}

    def load(self) -> None:
        """保存されたワークフローを読み、登録する。

        不正なもの・サービス ID が他と重なるものは、警告ログを出して読み飛ばす。
        """
        with self._lock:
            for graph_id, data in self._store.load_all():
                try:
                    graph, definition = self._build(data)
                    if graph.id != graph_id:
                        raise GraphError(
                            f"id（{graph.id}）がファイル名（{graph_id}）と違います"
                        )
                    self._check_service_ids(graph)
                    workflow = self._factory(graph, definition)
                except (GraphError, StudioConflictError) as e:
                    logger.warning("Workflow skipped: id=%s, error=%s", graph_id, e)
                    # 一覧に「開けない（削除だけできる）」と出すのは、読み込みをやめた版 2
                    # だけ。環境変数の未設定・サービス ID の重なりなどは、直せば読めるため、
                    # 削除を促さない（これまでどおりログだけ）
                    if _is_retired(data):
                        self._skipped[graph_id] = (_raw_name(data, graph_id), str(e))
                    continue
                self._activate(graph, workflow, data, definition)

    def list_workflows(self) -> list[dict[str, Any]]:
        """ワークフローの一覧を返す。

        Returns
        -------
        list[dict[str, Any]]
            ID・名前・サービス ID（ID の順）。版 2 で保存されたものは、理由を
            `unsupported` に入れて含める（サービス ID は空）。
        """
        with self._lock:
            items: list[dict[str, Any]] = [
                {"id": g.id, "name": g.name, "serviceIds": list(g.service_ids)}
                for g in self._graphs.values()
            ]
            items += [
                {"id": graph_id, "name": name, "serviceIds": [], "unsupported": reason}
                for graph_id, (name, reason) in self._skipped.items()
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
        with self._lock:
            raw = self._raw.get(graph_id)
            if raw is None:
                raise StudioNotFoundError(graph_id)
            return mask_secrets(raw)

    async def run(
        self,
        graph_id: str,
        question: str,
        attachment: SlotFile | None = None,
        history: SlotFile | None = None,
    ) -> dict[str, Any]:
        """保存したワークフローを、質問 1 つで 1 回動かす（画面の試し実行）。

        server-local を通さず、サービス ID で呼ばれたときと同じワークフローを動かす。
        未保存の編集内容は動かさない（保存済みのものだけ）。版 3 は、ノードごとの
        受け取ったもの・渡したものも返す。ノードの失敗は、例外にせず `error` に入れる
        （どこまで動いたかを画面で見せるため）。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        question : str
            質問。
        attachment : SlotFile | None
            添付ファイル（server-local の `attachmentfile` と同じく渡す）。
        history : SlotFile | None
            会話履歴（server-local の `histories.json` と同じ形）。

        Returns
        -------
        dict[str, Any]
            `output`（outputfile の中身。失敗は None）・`error`（失敗の理由）・
            `steps`（ノードごとの記録。版 1 は空）。

        Raises
        ------
        StudioNotFoundError
            ワークフローがないとき。
        StudioRunError
            質問が空・長すぎるとき、時間切れのとき。
        """
        text = question.strip()
        if not text:
            raise StudioRunError(HTTPStatus.BAD_REQUEST, "質問を入力してください")
        if len(text) > RUN_QUESTION_MAX_LENGTH:
            raise StudioRunError(
                HTTPStatus.BAD_REQUEST,
                f"質問は {RUN_QUESTION_MAX_LENGTH} 文字までです",
            )
        with self._lock:
            graph = self._graphs.get(graph_id)
        if graph is None:
            raise StudioNotFoundError(graph_id)
        workflow = self._registry.resolve(graph.service_ids[0], {})
        inputs = {
            SLOT_QUESTION: SlotFile("question.txt", "text/plain", text.encode("utf-8"))
        }
        if attachment is not None:
            inputs[SLOT_ATTACHMENT] = attachment
        if history is not None:
            inputs[SLOT_HISTORY] = history
        request = WorkflowRequest(
            service_id=graph.service_ids[0], params={}, inputs=inputs, stream=None
        )
        try:
            async with asyncio.timeout(RUN_TIMEOUT_SECONDS):
                trace = await _run_with_trace(workflow, request)
        except TimeoutError as e:
            raise StudioRunError(
                HTTPStatus.GATEWAY_TIMEOUT,
                f"{RUN_TIMEOUT_SECONDS} 秒以内に終わりませんでした",
            ) from e
        return {
            "output": trace.output,
            "error": trace.error,
            "steps": [step.to_json() for step in trace.steps],
        }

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
            graph, definition = self._build(checked)
            if graph.id in self._graphs or self._store.exists(graph.id):
                raise StudioConflictError(f"id「{graph.id}」は、すでにあります")
            self._check_service_ids(graph)
            # 失敗しうる処理（ワークフローの組み立て・保存）を、登録を変える前に済ませる
            workflow = self._factory(graph, definition)
            self._write(graph.id, checked)
            self._activate(graph, workflow, checked, definition)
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
            graph, definition = self._build(restored)
            if graph.id != graph_id:
                raise GraphError("本文の id が、パスの id と違います")
            self._check_service_ids(graph)
            # 失敗しうる処理（ワークフローの組み立て・保存）を、登録を変える前に済ませる。
            # 途中で失敗しても、元の保存と登録が残る
            workflow = self._factory(graph, definition)
            self._write(graph_id, restored)
            self._deactivate(graph_id)
            self._activate(graph, workflow, restored, definition)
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
            if graph_id in self._skipped:
                # 版 2 で保存されたものは、保存場所から消すだけ
                self._store.delete(graph_id)
                del self._skipped[graph_id]
                return
            if graph_id not in self._graphs:
                raise StudioNotFoundError(graph_id)
            self._store.delete(graph_id)
            self._deactivate(graph_id)

    def import_files(self, source: GraphStore) -> int:
        """JSON ファイルのワークフローのうち、保存場所にまだない ID のものを取り込む。

        DB に切り替える前に保存したファイルを移すために使う（何度呼んでも重複しない）。
        一度でも保存したことがある ID（エディターで消したものを含む）は取り込まない。
        不正な定義・平文の秘密を含む定義・サービス ID が重なる定義は、警告ログを出して
        読み飛ばす（元のファイルは消さないので、直してから再起動すれば取り込める）。
        `load()` の前に呼ぶ。

        Parameters
        ----------
        source : GraphStore
            取り込み元のディレクトリ。

        Returns
        -------
        int
            取り込んだ数。
        """
        imported = 0
        with self._lock:
            for graph_id, data in source.load_all():
                # 消したワークフローを、残ったファイルから取り込み直さない
                if self._store.known(graph_id):
                    logger.info(
                        "Workflow import skipped (already saved or deleted): id=%s",
                        graph_id,
                    )
                    continue
                try:
                    self._check_plaintext_secrets(data)
                    graph, definition = self._build(data)
                    if graph.id != graph_id:
                        raise GraphError(
                            f"id（{graph.id}）がファイル名（{graph_id}）と違います"
                        )
                    self._factory(graph, definition)
                    self._write(graph_id, data, action=ChangeAction.IMPORT)
                except ValueError as e:
                    # 定義の不正（GraphError）・重なり（StudioConflictError）・DB に入らない値
                    # （StoreDataError）。1 つのファイルのせいで起動できなくならないよう読み飛ばす
                    logger.warning(
                        "Workflow import skipped: id=%s, error=%s", graph_id, e
                    )
                    continue
                imported += 1
        logger.info("Workflow files imported: count=%d", imported)
        return imported

    def _check_plaintext_secrets(self, data: Any) -> None:
        """保存場所が平文の秘密を拒むとき、定義に平文の秘密がないことを確かめる。

        Parameters
        ----------
        data : Any
            定義（伏せた値を戻した後のもの）。

        Raises
        ------
        GraphError
            平文の秘密があるとき（ノードとプロパティの名前を示す。値は示さない）。
        """
        if not self._store.rejects_plaintext_secrets:
            return
        found = find_plaintext_secrets(data)
        if found:
            where = "、".join(
                f"ノード「{node_id}」の {name}" for node_id, name in found
            )
            raise GraphError(
                f"{where} は平文です。DB には秘密の値を保存しないため、"
                "${環境変数} の参照で書いてください"
            )

    def _write(
        self, graph_id: str, data: dict[str, Any], *, action: ChangeAction | None = None
    ) -> None:
        """保存場所に書く。DB の一意制約によるサービス ID の重なりは 409 にする。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        data : dict[str, Any]
            定義。
        action : ChangeAction | None
            変更履歴に残す操作。None なら保存場所が決める。

        Raises
        ------
        StudioConflictError
            サービス ID が、別のワークフローと重なるとき。
        """
        try:
            self._store.write(graph_id, data, action=action)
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

    def _build(self, data: Any) -> tuple[Definition, Plan]:
        """定義を検証し、アダプターを動かす定義にする。

        `version` が 3 なら版 3（線に沿って値が流れる）、2 は読み込みをやめた版として弾き、
        それ以外は版 1（鎖）として読む。

        Parameters
        ----------
        data : Any
            定義（JSON の値）。

        Returns
        -------
        tuple[Definition, Plan]
            ワークフローの定義と、アダプターを動かす定義。

        Raises
        ------
        GraphError
            定義が不正なとき。
        """
        version = data.get("version") if isinstance(data, dict) else None
        if version == FLOW_VERSION:
            flow = parse_flow(data)
            return flow, compile_flow(flow, self._environ)
        if version == RETIRED_FLOW_VERSION:
            raise GraphError(RETIRED_VERSION_MESSAGE)
        graph = parse_graph(data)
        return graph, compile_graph(graph, self._environ)

    def _check_service_ids(self, graph: Definition) -> None:
        """サービス ID が、他のワークフローと重ならないことを確かめる。

        Parameters
        ----------
        graph : GraphDefinition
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

    def _workflow_info(self, graph: Definition, plan: Plan) -> WorkflowInfo:
        """サービス ID の解決結果に出す、ワークフローの説明を作る。

        Parameters
        ----------
        graph : Definition
            ワークフローの定義。
        plan : Plan
            アダプターを動かす定義（版 1 は 1 つ、版 3 は生成AI・検索ノードごと）。

        Returns
        -------
        WorkflowInfo
            保存先・ワークフローの ID と名前・ノードごとのモデル。
        """
        models: list[ModelSummary] = []
        if isinstance(graph, FlowDefinition) and isinstance(plan, Mapping):
            # ノードの並び（画面で置いた順）で出す
            for node in graph.nodes:
                node_plan = plan.get(node.id)
                if node_plan is not None:
                    models.extend(summarize_definition(node_plan, node.name))
        elif isinstance(plan, WorkflowDefinition):
            models.extend(summarize_definition(plan))
        return WorkflowInfo(self._origin, tuple(models), graph.id, graph.name)

    def _activate(
        self, graph: Definition, workflow: Workflow, data: dict[str, Any], plan: Plan
    ) -> None:
        """ワークフローを覚え、サービス ID に登録する（失敗しない処理だけ）。

        Parameters
        ----------
        graph : GraphDefinition
            ワークフローの定義。
        workflow : Workflow
            組み立て済みのワークフロー。
        data : dict[str, Any]
            保存した定義（JSON の値）。
        plan : Plan
            アダプターを動かす定義（モデルの説明に使う）。
        """
        info = self._workflow_info(graph, plan)
        for service_id in graph.service_ids:
            if self._registry.has_registered(service_id):
                logger.warning(
                    "Saved workflow shadows a configured service: id=%s, serviceId=%s",
                    graph.id,
                    service_id,
                )
            self._registry.set_dynamic(service_id, workflow, info)
        self._graphs[graph.id] = graph
        self._raw[graph.id] = data

    def _deactivate(self, graph_id: str) -> None:
        """ワークフローのサービス ID の登録を外し、覚えているものを消す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        """
        graph = self._graphs.pop(graph_id)
        self._raw.pop(graph_id, None)
        for service_id in graph.service_ids:
            self._registry.remove_dynamic(service_id)
