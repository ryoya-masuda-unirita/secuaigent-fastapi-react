"""ノードの種類 → 処理のファイルの対応。画面のノード 1 つが、ファイル 1 つに当たる。

| 画面のノード | `type` | ファイル |
|---|---|---|
| 開始 | `start` | `start.py` |
| 生成AI | `llm` | `llm.py` |
| 検索 | `retrieval` | `retrieval.py` |
| 条件分岐 | `branch` | `branch.py` |
| 埋め込み（学習・削除・同期） | `embedding` | `embedding.py` |
| 終了 | `end` | `end.py` |
"""

from collections.abc import Mapping

from waha_emulator.studio.context import NodeSpec
from waha_emulator.studio.nodes import branch, embedding, end, llm, retrieval, start

NODES: Mapping[str, NodeSpec] = {
    spec.type: spec
    for spec in (
        start.SPEC,
        llm.SPEC,
        retrieval.SPEC,
        branch.SPEC,
        embedding.SPEC,
        end.SPEC,
    )
}
