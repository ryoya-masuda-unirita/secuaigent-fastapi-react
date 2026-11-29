"""サービス ID で、どの定義・どのモデルが使われるかの説明（#635・#642）。

サービス ID は、呼ぶ側（クラウドの DB）と呼ばれる側（エミュレーター）に別々に保存され、
一致しないとエラーにならず既定で動く。管理用 API・画面・ログで、どの定義が使われたかを
確かめられるようにする。秘密（API キーなど）は持たない（VENDOR とモデル名だけ）。
"""

import threading
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from embedding_adapter.constants import EMBEDDING_VENDOR_MAP
from embedding_adapter.constants import PropertyIds as EmbeddingPropertyIds
from generative_ai_adapter.constants import PropertyIds
from generative_ai_adapter.vendor import VENDOR_MAP
from retrieval_adapter.constants import VENDOR_NAMES, RetrievalPropertyIds

from waha_emulator.workflow_config import ADAPTER_EMBEDDING, WorkflowDefinition

# 最近の呼び出しを覚えておく数（検証用の道具のため、メモリに上限付きで持つ）
EXECUTION_LOG_SIZE = 100

ROLE_GENERATIVE_AI = "生成AI"
ROLE_RETRIEVAL = "検索（質問の埋め込み）"
ROLE_EMBEDDING = "埋め込み"

DEFAULT_WARNING = (
    "このサービス ID は登録がないため、既定のワークフローで動きます。"
    "SecuAiGent 側のサービス ID の打ち間違いに注意してください"
)
SHADOW_NOTE = "設定ファイルにも同じサービス ID がありますが、エディターで保存したものが優先されます"


class ResolutionSource(StrEnum):
    """サービス ID の定義がどこから来たか。"""

    EDITOR = "editor"
    CONFIG = "config"
    CONFIG_TEMPLATE = "config-template"
    DEFAULT = "default"
    UNSUPPORTED = "unsupported"


class ExecutionKind(StrEnum):
    """execute がどの用途で呼ばれたか（パラメータから見分ける）。"""

    CHAT = "chat"
    LEARNING = "learning"
    SYNC = "sync"


@dataclass(frozen=True)
class ModelSummary:
    """ノード（または役割）1 つが使うモデル。

    Attributes
    ----------
    node : str
        ノードの名前（設定ファイルの定義では役割と同じ）。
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
    """1 つの定義の説明。

    Attributes
    ----------
    origin : str
        定義のある場所（例: `設定ファイル /app/x.json の services`）。
    models : tuple[ModelSummary, ...]
        使うモデル。
    workflow_id : str | None
        エディターで保存したワークフローの ID。
    workflow_name : str | None
        エディターで保存したワークフローの名前。
    """

    origin: str
    models: tuple[ModelSummary, ...] = ()
    workflow_id: str | None = None
    workflow_name: str | None = None


@dataclass(frozen=True)
class Resolution:
    """サービス ID が、どの定義で動くか。

    Attributes
    ----------
    service_id : str
        サービス ID。
    source : ResolutionSource
        定義がどこから来たか。
    info : WorkflowInfo | None
        定義の説明（分からないときは None）。
    template_prefix : str | None
        ひな形に当てはまったときの、前の部分（例: `kb-learn-`）。
    shadows_config : bool
        エディターの保存が、設定ファイルの同じサービス ID を隠しているか。
    error : str | None
        呼んでも動かない理由（ひな形の接尾辞が不正など）。
    """

    service_id: str
    source: ResolutionSource
    info: WorkflowInfo | None = None
    template_prefix: str | None = None
    shadows_config: bool = False
    error: str | None = None

    def notes(self) -> list[str]:
        """画面に出す注意。

        Returns
        -------
        list[str]
            注意の文（なければ空）。
        """
        notes: list[str] = []
        if self.source == ResolutionSource.DEFAULT:
            notes.append(DEFAULT_WARNING)
        if self.shadows_config:
            notes.append(SHADOW_NOTE)
        return notes

    def to_json(self) -> dict[str, Any]:
        """API の応答にする。

        Returns
        -------
        dict[str, Any]
            serviceId・source・origin・workflowId・workflowName・models・
            templatePrefix・shadowsConfig・error・notes。
        """
        info = self.info
        return {
            "serviceId": self.service_id,
            "source": self.source.value,
            "origin": info.origin if info else None,
            "workflowId": info.workflow_id if info else None,
            "workflowName": info.workflow_name if info else None,
            "models": [m.to_json() for m in info.models] if info else [],
            "templatePrefix": self.template_prefix,
            "shadowsConfig": self.shadows_config,
            "error": self.error,
            "notes": self.notes(),
        }


def summarize_definition(
    definition: WorkflowDefinition, node: str | None = None
) -> tuple[ModelSummary, ...]:
    """アダプターを動かす定義から、使うモデルを取り出す（秘密は取り出さない）。

    Parameters
    ----------
    definition : WorkflowDefinition
        アダプターを動かす定義。
    node : str | None
        ノードの名前。None なら役割の名前を使う。

    Returns
    -------
    tuple[ModelSummary, ...]
        生成AI・検索（埋め込み）・埋め込みのうち、定義にあるもの。
    """
    if definition.adapter == ADAPTER_EMBEDDING:
        vendor = definition.properties.get(EmbeddingPropertyIds.VENDOR, "")
        role = f"{ROLE_EMBEDDING}（{definition.operation}）"
        return (
            ModelSummary(
                node or role,
                role,
                EMBEDDING_VENDOR_MAP.get(vendor, vendor),
                definition.properties.get(EmbeddingPropertyIds.MODEL_NAME, ""),
            ),
        )
    models: list[ModelSummary] = []
    if definition.retrieval is not None:
        properties = definition.retrieval.properties
        vendor = properties.get(RetrievalPropertyIds.VENDOR, "")
        models.append(
            ModelSummary(
                node or ROLE_RETRIEVAL,
                ROLE_RETRIEVAL,
                VENDOR_NAMES.get(vendor, vendor),
                properties.get(RetrievalPropertyIds.MODEL_NAME, ""),
            )
        )
    # エディターの検索ノードは、生成AI のプロパティを持たない（検索だけの定義）
    if definition.properties:
        vendor = definition.properties.get(PropertyIds.VENDOR, "")
        models.append(
            ModelSummary(
                node or ROLE_GENERATIVE_AI,
                ROLE_GENERATIVE_AI,
                VENDOR_MAP.get(vendor, vendor),
                definition.properties.get(PropertyIds.MODEL_NAME, ""),
            )
        )
    return tuple(models)


class ExecutionLog:
    """server-local から呼ばれた最近の実行（新しいものから上限まで）。

    再起動で消える。servicerun（イベントループ）と管理用 API から触るため、ロックで守る。
    """

    def __init__(self, size: int = EXECUTION_LOG_SIZE) -> None:
        """覚えておく数を受け取る。

        Parameters
        ----------
        size : int
            覚えておく数。超えたら古いものから捨てる。
        """
        self._entries: deque[dict[str, Any]] = deque(maxlen=size)
        self._lock = threading.Lock()

    def record(self, resolution: Resolution, kind: ExecutionKind) -> None:
        """1 回の呼び出しを記録する。

        Parameters
        ----------
        resolution : Resolution
            どの定義で動いたか。
        kind : ExecutionKind
            チャット・学習・同期のどれか。
        """
        info = resolution.info
        entry = {
            "at": datetime.now(UTC).isoformat(),
            "serviceId": resolution.service_id,
            "kind": kind.value,
            "source": resolution.source.value,
            "workflowId": info.workflow_id if info else None,
            "workflowName": info.workflow_name if info else None,
            "origin": info.origin if info else None,
        }
        with self._lock:
            self._entries.append(entry)

    def recent(self) -> list[dict[str, Any]]:
        """最近の呼び出しを、新しい順に返す。

        Returns
        -------
        list[dict[str, Any]]
            at（UTC の ISO 8601）・serviceId・kind・source・workflowId・
            workflowName・origin。
        """
        with self._lock:
            return list(reversed(self._entries))
