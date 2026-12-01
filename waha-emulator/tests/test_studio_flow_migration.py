"""版 3 の暗黙の入力を明示的な接続に移す。"""

from copy import deepcopy
from typing import Any

import pytest

from tests.studio_support import chat_flow_data, embedding_flow_data, flow_data
from waha_emulator.workflows.flow_migration import migrate_v3
from waha_emulator.workflows.validation import GraphError


def data_edges(result: dict[str, Any]) -> set[tuple[str, str, str, str]]:
    """データ線を比較しやすい組にする。"""
    return {
        (e["source"], e["sourceHandle"], e["target"], e["targetHandle"])
        for e in result["edges"]
        if e["kind"] == "data"
    }


def test_migration_preserves_legacy_chat_inputs_without_mutation() -> None:
    """既存フラグと暗黙の textData を線にし、元データは変更しない。"""
    original = chat_flow_data()
    before = deepcopy(original)
    result = migrate_v3(original)
    assert original == before
    assert result["version"] == 4
    assert data_edges(result) == {
        ("start", "question", "answer", "text"),
        ("start", "history", "answer", "history"),
        ("start", "attachment", "answer", "attachment"),
        ("start", "textData", "answer", "textData"),
        ("answer", "answer", "end", "text"),
    }
    config = next(n["config"] for n in result["nodes"] if n["id"] == "answer")
    assert "includeHistory" not in config
    assert "includeAttachment" not in config


def test_migration_keeps_question_and_retrieval_routing() -> None:
    """検索資料と元質問を接続し、RAG で使えない添付は接続しない。"""
    original = flow_data(retrieval=True)
    polish = next(n for n in original["nodes"] if n["id"] == "polish")
    polish["config"].update(includeQuestion=True, includeAttachment=True)
    edges = data_edges(migrate_v3(original))
    assert ("ret", "documents", "draft", "documents") in edges
    assert ("ret", "documents", "polish", "documents") in edges
    assert ("start", "question", "polish", "question") in edges
    assert ("start", "attachment", "polish", "attachment") not in edges


def test_migration_handles_embedding_and_rejects_invalid_graph() -> None:
    """学習用の入力を保持し、不正な旧データを変換しない。"""
    original = embedding_flow_data("learn", "learn")
    assert data_edges(migrate_v3(original)) == {
        ("start", "file", "embed", "file"),
        ("start", "parameters", "embed", "parameters"),
        ("embed", "result", "end", "result"),
    }
    original["edges"] = []
    with pytest.raises(GraphError):
        migrate_v3(original)


@pytest.mark.parametrize(
    "original",
    [
        chat_flow_data(),
        flow_data(retrieval=True),
        embedding_flow_data("learn", "learn"),
    ],
)
def test_migrated_graph_passes_v4_parser(original: dict[str, Any]) -> None:
    """旧版から変換した接続が版 4 の検証を通り、実行線も維持される。"""
    from waha_emulator.workflows.flow_v4 import parse_flow_v4

    result = migrate_v3(original)
    flow = parse_flow_v4(result)
    assert flow.data_edges is not None
    assert len(flow.edges) == len(original["edges"])
    assert len(flow.data_edges) == len(data_edges(result))


def test_v4_parser_rejects_legacy_flags_and_malformed_edges() -> None:
    """旧チェック項目や不正なデータ線を新版の保存時に拒否する。"""
    from waha_emulator.workflows.flow_v4 import parse_flow_v4

    result = migrate_v3(chat_flow_data())
    node = next(n for n in result["nodes"] if n["id"] == "answer")
    node["config"]["includeHistory"] = True
    with pytest.raises(GraphError):
        parse_flow_v4(result)
    del node["config"]["includeHistory"]
    result["edges"].append({"kind": "data", "source": "start", "target": "answer"})
    with pytest.raises(GraphError):
        parse_flow_v4(result)


def test_branch_and_explicit_source_survive_migration() -> None:
    """分岐を維持し、固定文や明示された上流出力を正しく表す。"""
    from tests.studio_support import rag_check_flow_data
    from waha_emulator.workflows.flow_v4 import parse_flow_v4

    original = rag_check_flow_data()
    migrated = migrate_v3(original)
    flow = parse_flow_v4(migrated)
    assert {e.handle for e in flow.edges if e.source == "check"} == {"true", "false"}
    edges = data_edges(migrated)
    assert ("answer", "answer", "end-ok", "text") in edges
    assert not any(e[2] == "end-ng" for e in edges)
    assert ("ret", "documents", "judge", "documents") in edges


def test_v4_rejects_input_to_fixed_text_end() -> None:
    """固定文の終了にデータ線をつなぐ矛盾を拒否する。"""
    from tests.studio_support import rag_check_flow_data
    from waha_emulator.workflows.flow_v4 import parse_flow_v4

    graph = migrate_v3(rag_check_flow_data())
    graph["edges"].append(
        {
            "kind": "data",
            "source": "start",
            "sourceHandle": "question",
            "target": "end-ng",
            "targetHandle": "text",
        }
    )
    with pytest.raises(GraphError, match="固定文"):
        parse_flow_v4(graph)
