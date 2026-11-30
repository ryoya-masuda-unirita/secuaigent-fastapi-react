import copy
import os
import re
from typing import Any

import pytest
from embedding_adapter.constants import OUTPUT_TYPE_VDB_ADD, OUTPUT_TYPE_VDB_NEW
from embedding_adapter.constants import PropertyIds as EmbeddingPropertyIds
from generative_ai_adapter.constants import PropertyIds
from retrieval_adapter.constants import RetrievalPropertyIds

from tests.studio_support import (
    chat_flow_data,
    embedding_flow_data,
    flow_data,
    rag_check_flow_data,
)
from waha_emulator.studio.flow import compile_flow, parse_flow
from waha_emulator.studio.nodes.embedding import EmbeddingPlan
from waha_emulator.studio.nodes.llm import LlmPlan
from waha_emulator.studio.nodes.retrieval import RetrievalPlan
from waha_emulator.studio.properties import ECHO_PROPERTIES
from waha_emulator.studio.service_ids import WorkflowKind
from waha_emulator.studio.validation import GraphError

RAG_OUTPUT_TYPE = 1


def _node(data: dict[str, Any], node_id: str) -> dict[str, Any]:
    """ID でノードを取り出す。

    Parameters
    ----------
    data : dict[str, Any]
        定義。
    node_id : str
        ノードの ID。

    Returns
    -------
    dict[str, Any]
        ノード。
    """
    return next(n for n in data["nodes"] if n["id"] == node_id)


def _edit(data: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """トップレベルの項目を差し替えたコピーを返す。

    Parameters
    ----------
    data : dict[str, Any]
        定義。
    **changes : Any
        差し替える項目。

    Returns
    -------
    dict[str, Any]
        差し替えた定義。
    """
    return {**copy.deepcopy(data), **changes}


def _variant(base: dict[str, Any], mutate: Any) -> dict[str, Any]:
    """定義のコピーを作って、変更を加える。

    Parameters
    ----------
    base : dict[str, Any]
        元の定義。
    mutate : Any
        コピーを受け取って変更する関数。

    Returns
    -------
    dict[str, Any]
        変更した定義。
    """
    copied = copy.deepcopy(base)
    mutate(copied)
    return copied


def test_parse_flow_accepts_polish_workflow() -> None:
    """推敲のワークフロー（開始 → 下書き → 推敲 → 終了）を読み、省略した項目に既定値を入れること"""
    flow = parse_flow(flow_data())

    assert [node.id for node in flow.nodes] == ["start", "draft", "polish", "end"]
    draft = flow.node("draft")
    assert draft.config["instruction"] == "次の質問に回答してください"
    assert draft.config["source"] is None
    assert draft.config["includeQuestion"] is False
    assert draft.config["includeHistory"] is False
    assert draft.config["includeAttachment"] is False
    assert flow.node("end").config == {"source": None, "fixedText": None}
    assert flow.next_id("start") == "draft"


def test_parse_flow_accepts_llm_without_instruction() -> None:
    """生成AI の指示は省略でき、空の文字列として持つこと（前から来た文章だけを送る）"""
    data = flow_data()
    _node(data, "draft")["config"].pop("instruction")

    flow = parse_flow(data)

    assert flow.node("draft").config["instruction"] == ""


def test_parse_flow_accepts_source_of_upstream_start_and_llm() -> None:
    """入力にするノードに、上流の開始・生成AI のノードを選べること"""
    data = flow_data()
    _node(data, "polish")["config"]["source"] = "start"
    _node(data, "end")["config"] = {"source": "draft"}

    flow = parse_flow(data)

    assert flow.node("polish").config["source"] == "start"
    assert flow.node("end").config["source"] == "draft"


def test_parse_flow_accepts_rag_check_workflow() -> None:
    """根拠チェック付きの RAG（検索・分岐・2 つの終了。決まった文・入力の選択）を読めること"""
    flow = parse_flow(rag_check_flow_data())

    assert [n.id for n in flow.nodes if n.type == "end"] == ["end-ok", "end-ng"]
    assert flow.next_id("check", "true") == "end-ok"
    assert flow.next_id("check", "false") == "end-ng"
    assert flow.node("end-ng").config["fixedText"].startswith("根拠となる文書")
    assert flow.node("check").config == {
        "source": None,
        "operator": "contains",
        "value": "OK",
    }


def test_parse_flow_accepts_empty_operator_without_value() -> None:
    """演算子 empty は、value なしで書け、value は空の文字列として持つこと"""
    data = rag_check_flow_data()
    _node(data, "check")["config"] = {"operator": "empty"}

    flow = parse_flow(data)

    assert flow.node("check").config["value"] == ""


def _invalid_cases() -> list[tuple[Any, str]]:
    """不正な定義と、エラーメッセージに含まれる文字列の組を作る。

    Returns
    -------
    list[tuple[Any, str]]
        （不正な定義、メッセージの一部）。
    """
    base = flow_data()
    cases: list[tuple[Any, str]] = [
        ("not an object", "オブジェクト"),
        (_edit(base, version=1), "version"),
        (_edit(base, version=2), "version"),
        (_edit(base, version=True), "version"),
        (_edit(base, version=3.0), "version"),
        (_edit(base, unknown=1), "未知の項目"),
        (_edit(base, id="Upper"), "id は"),
        (_edit(base, name=""), "name"),
        (_edit(base, serviceIds=[]), "serviceIds"),
        (_edit(base, nodes="x"), "配列"),
        (_edit(base, edges="x"), "配列"),
    ]

    def variant(mutate: Any) -> dict[str, Any]:
        """推敲の定義のコピーに、変更を加える。

        Parameters
        ----------
        mutate : Any
            コピーを受け取って変更する関数。

        Returns
        -------
        dict[str, Any]
            変更した定義。
        """
        return _variant(base, mutate)

    def draft(d: dict[str, Any]) -> dict[str, Any]:
        """下書きのノードの設定を返す。

        Parameters
        ----------
        d : dict[str, Any]
            定義。

        Returns
        -------
        dict[str, Any]
            設定。
        """
        config: dict[str, Any] = _node(d, "draft")["config"]
        return config

    cases += [
        (variant(lambda d: d["nodes"][1].update(id="bad id")), "英数字"),
        (variant(lambda d: d["nodes"][1].update(id="a" * 65)), "英数字"),
        (variant(lambda d: d["nodes"][1].update(type="template")), "type は"),
        (variant(lambda d: d["nodes"][1].update(extra=1)), "未知の項目"),
        (
            variant(
                lambda d: d["nodes"].__setitem__(2, {**d["nodes"][2], "id": "draft"})
            ),
            "重複",
        ),
        (
            variant(lambda d: d["nodes"][1].update(position={"x": "a", "y": 0})),
            "position.x",
        ),
        (variant(lambda d: d["nodes"][1].update(config="x")), "config はオブジェクト"),
        (variant(lambda d: draft(d).update(instruction=1)), "instruction"),
        (variant(lambda d: draft(d).update(instruction="x" * 20001)), "instruction"),
        # 版 2 の項目は、未知の項目として弾く
        (variant(lambda d: draft(d).update(prompt="{{question}}")), "未知の項目"),
        (variant(lambda d: draft(d).update(outputType=2)), "未知の項目"),
        (variant(lambda d: draft(d).update(inheritContext=True)), "未知の項目"),
        (variant(lambda d: draft(d).update(includeHistory="yes")), "includeHistory"),
        (variant(lambda d: draft(d).update(includeQuestion=1)), "includeQuestion"),
        (variant(lambda d: draft(d).update(properties=[])), "properties"),
        (variant(lambda d: draft(d).update(source="bad id")), "config.source は"),
        (variant(lambda d: draft(d).update(source="none")), "がありません"),
        (variant(lambda d: draft(d).update(source="polish")), "より前に動きません"),
        (variant(lambda d: draft(d).update(source="draft")), "より前に動きません"),
        (variant(lambda d: _node(d, "start").update(config={"x": 1})), "未知の項目"),
        (
            variant(lambda d: _node(d, "end").update(config={"output": "x"})),
            "未知の項目",
        ),
        (
            variant(lambda d: _node(d, "end").update(config={"fixedText": ""})),
            "fixedText",
        ),
        (
            variant(
                lambda d: _node(d, "end").update(
                    config={"fixedText": "x", "source": "draft"}
                )
            ),
            "同時に書けません",
        ),
        (
            variant(lambda d: d["nodes"].append({"id": "s2", "type": "start"})),
            "start ノードは 1 つ",
        ),
        (variant(lambda d: d["nodes"].pop(0)), "start ノードは 1 つ"),
        (variant(lambda d: d["nodes"].pop()), "end ノードは 1 つ以上"),
    ]
    many = variant(lambda d: None)
    many["nodes"] += [{"id": f"t{i}", "type": "llm"} for i in range(50)]
    cases.append((many, "50 個まで"))
    cases += [
        (
            variant(
                lambda d: d["edges"].__setitem__(
                    0, {"source": "start", "target": "none"}
                )
            ),
            "存在しないノード",
        ),
        (
            variant(lambda d: d["edges"].__setitem__(0, {"source": "start"})),
            "source と target",
        ),
        (
            variant(
                lambda d: d["edges"].append({"source": "polish", "target": "start"})
            ),
            "start ノードへ",
        ),
        (
            variant(lambda d: d["edges"].append({"source": "end", "target": "draft"})),
            "end ノードから",
        ),
        (
            variant(
                lambda d: d["edges"].append({"source": "start", "target": "polish"})
            ),
            "複数の線は出せません",
        ),
    ]
    # 合流（複数の線が入る）は弾くため、輪は、開始から離れた 2 つのノードの間にしか作れない
    cycle = variant(lambda d: None)
    cycle["nodes"] += [
        {"id": "loop-a", "type": "llm"},
        {"id": "loop-b", "type": "llm"},
    ]
    cycle["edges"] += [
        {"source": "loop-a", "target": "loop-b"},
        {"source": "loop-b", "target": "loop-a"},
    ]
    cases.append((cycle, "輪"))
    unreachable = variant(lambda d: d["nodes"].append({"id": "lone", "type": "end"}))
    cases.append((unreachable, "到達できません"))
    dead_end = variant(lambda d: None)
    dead_end["edges"] = [
        {"source": "start", "target": "draft"},
        {"source": "draft", "target": "polish"},
    ]
    cases.append((dead_end, "行き止まり"))
    return cases


@pytest.mark.parametrize(("data", "message"), _invalid_cases())
def test_parse_flow_rejects_invalid_definition(data: Any, message: str) -> None:
    """不正な定義を弾き、メッセージに、どの項目かが出ること"""
    with pytest.raises(GraphError, match=re.escape(message)):
        parse_flow(data)


def _only_on_true_branch(data: dict[str, Any]) -> None:
    """「はい」の枝にだけ生成AI を足し、「いいえ」の終了が、それを入力に選ぶようにする。

    Parameters
    ----------
    data : dict[str, Any]
        根拠チェックの定義（書き換える）。
    """
    data["nodes"].append(
        {"id": "ok-only", "type": "llm", "config": {"properties": ECHO_PROPERTIES}}
    )
    data["edges"] = [e for e in data["edges"] if e["target"] != "end-ok"]
    data["edges"].append(
        {"source": "check", "target": "ok-only", "sourceHandle": "true"}
    )
    data["edges"].append({"source": "ok-only", "target": "end-ok"})
    _node(data, "end-ng")["config"] = {"source": "ok-only"}


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda d: d["edges"].pop(),
            "「はい」（true）と「いいえ」（false）の線を 1 本ずつ",
        ),
        (
            lambda d: d["edges"][-1].update(sourceHandle="true"),
            "「はい」（true）と「いいえ」（false）の線を 1 本ずつ",
        ),
        (lambda d: d["edges"][-1].pop("sourceHandle"), "1 本ずつ"),
        (lambda d: d["edges"][-1].update(sourceHandle="maybe"), "sourceHandle は"),
        (lambda d: d["edges"][-1].update(sourceHandle=[]), "sourceHandle は"),
        (
            lambda d: d["edges"][0].update(sourceHandle="true"),
            "sourceHandle は書けません",
        ),
        (
            lambda d: d["edges"].__setitem__(
                5, {"source": "check", "target": "end-ok", "sourceHandle": "false"}
            ),
            "複数の線が入っています",
        ),
        (
            lambda d: _node(d, "check")["config"].update(operator="starts"),
            "operator は",
        ),
        (
            lambda d: _node(d, "check")["config"].update(operator=["contains"]),
            "operator は",
        ),
        (lambda d: _node(d, "check")["config"].pop("value"), "config.value が必要"),
        (
            lambda d: _node(d, "check")["config"].update(operator="empty"),
            "value は書けません",
        ),
        (
            lambda d: _node(d, "check")["config"].update(variable="judge.text"),
            "未知の項目",
        ),
        (
            lambda d: _node(d, "end-ok")["config"].update(source="ret"),
            "開始か生成AI のノード",
        ),
        (
            lambda d: _node(d, "end-ok")["config"].update(source="check"),
            "開始か生成AI のノード",
        ),
        (
            lambda d: _node(d, "ret")["config"].update(query="{{question}}"),
            "未知の項目",
        ),
        (
            # 「はい」の枝にだけあるノードの出力は、「いいえ」の枝の終了からは使えない
            _only_on_true_branch,
            "入力にするノード「ok-only」は、このノードより前に動きません",
        ),
    ],
)
def test_parse_flow_rejects_invalid_rag_workflow(mutate: Any, message: str) -> None:
    """検索・条件分岐・複数の終了まわりの不正な定義を、どのノードのどこかを示して弾くこと"""
    with pytest.raises(GraphError, match=re.escape(message)):
        parse_flow(_variant(rag_check_flow_data(), mutate))


def test_compile_flow_builds_adapter_definition_per_llm_node() -> None:
    """生成AI ノードごとに、生成AIアダプタのプロパティを持つ定義を作ること"""
    plans = compile_flow(parse_flow(flow_data()), {})

    assert set(plans) == {"draft", "polish"}
    assert isinstance(plans["draft"], LlmPlan)
    assert plans["draft"].properties[PropertyIds.URL] == "http://echo.invalid"


def test_compile_flow_builds_definitions_for_retrieval_nodes() -> None:
    """検索ノードは、検索アダプタの設定を持つ定義になること"""
    plans = compile_flow(parse_flow(rag_check_flow_data()), os.environ)

    assert set(plans) == {"ret", "answer", "judge"}
    assert isinstance(plans["ret"], RetrievalPlan)
    assert plans["ret"].properties[RetrievalPropertyIds.VDB_TABLE_NAME] == "vectors"
    assert isinstance(plans["answer"], LlmPlan)


def test_compile_flow_expands_environment_references() -> None:
    """プロパティの `${名前}` が環境変数に展開されること"""
    data = flow_data()
    _node(data, "draft")["config"]["properties"]["MODEL_NAME"] = "${MODEL}"

    plans = compile_flow(parse_flow(data), {"MODEL": "gpt"})

    assert plans["draft"].properties[PropertyIds.MODEL_NAME] == "gpt"


def test_compile_flow_rejects_missing_environment_variable_with_node_name() -> None:
    """参照した環境変数がないとき、どのノードかを示して弾くこと"""
    data = flow_data()
    _node(data, "polish")["config"]["properties"]["API_KEY"] = "${NOPE}"

    with pytest.raises(GraphError, match="ノード「polish」"):
        compile_flow(parse_flow(data), {})


def test_compile_flow_rejects_unknown_property_with_node_name() -> None:
    """未知のプロパティを、どのノードかを示して弾くこと"""
    data = flow_data()
    _node(data, "draft")["config"]["properties"]["NO_SUCH"] = "x"

    with pytest.raises(GraphError, match="ノード「draft」"):
        compile_flow(parse_flow(data), {})


def test_parse_flow_accepts_fixed_text_with_null_source() -> None:
    """終了の決まった文は、source が null なら一緒に書けること（null は入力元なしと同じ）"""
    data = flow_data()
    _node(data, "end")["config"] = {"fixedText": "固定", "source": None}

    flow = parse_flow(data)

    assert flow.node("end").config["fixedText"] == "固定"


@pytest.mark.parametrize(
    ("operation", "kind"),
    [
        ("learn", WorkflowKind.LEARN),
        ("delete", WorkflowKind.DELETE),
        ("sync", WorkflowKind.SYNC),
    ],
)
def test_parse_flow_sets_kind_from_embedding_operation(
    operation: str, kind: WorkflowKind
) -> None:
    """埋め込みノードのあるワークフローの種類が、その operation になること"""
    flow = parse_flow(embedding_flow_data("kb", operation))

    assert flow.kind == kind


def test_parse_flow_without_embedding_is_chat() -> None:
    """埋め込みノードのないワークフローは、チャットになること"""
    assert parse_flow(flow_data()).kind == WorkflowKind.CHAT


def test_parse_flow_fills_learn_defaults() -> None:
    """学習の登録方法・分割文字数を省くと、新規登録・1000 文字になること"""
    flow = parse_flow(embedding_flow_data("kb", "learn"))

    config = flow.node("embed").config
    assert config["registerMode"] == "new"
    assert config["defaultSplitLength"] == 1000


def _embedding_variant(operation: str, mutate: Any) -> dict[str, Any]:
    """埋め込みのワークフローの定義を作り、変更を加えて返す。

    Parameters
    ----------
    operation : str
        `learn`・`delete`・`sync`。
    mutate : Any
        定義を受け取って書き換える関数。

    Returns
    -------
    dict[str, Any]
        書き換えた定義。
    """
    data = embedding_flow_data("kb", operation)
    mutate(data)
    return data


@pytest.mark.parametrize(
    ("operation", "mutate", "message"),
    [
        (
            "learn",
            lambda d: d["nodes"][1]["config"].update(operation="index"),
            "operation は learn",
        ),
        (
            "delete",
            lambda d: d["nodes"][1]["config"].update(registerMode="new"),
            "registerMode は operation が learn",
        ),
        (
            "sync",
            lambda d: d["nodes"][1]["config"].update(defaultSplitLength=10),
            "defaultSplitLength は operation が learn",
        ),
        (
            "learn",
            lambda d: d["nodes"][1]["config"].update(registerMode="replace"),
            "registerMode は new",
        ),
        (
            "learn",
            lambda d: d["nodes"][1]["config"].update(defaultSplitLength=0),
            "defaultSplitLength は 1〜",
        ),
        (
            "learn",
            lambda d: d["nodes"][1]["config"].update(defaultSplitLength=True),
            "defaultSplitLength は 1〜",
        ),
        (
            "learn",
            lambda d: d["nodes"][1]["config"].update(source="start"),
            "未知の項目",
        ),
        (
            "learn",
            lambda d: d["nodes"][1]["config"].update(properties=[]),
            "properties はオブジェクト",
        ),
    ],
)
def test_parse_flow_rejects_invalid_embedding_config(
    operation: str, mutate: Any, message: str
) -> None:
    """埋め込みノードの不正な設定を、理由とノードの名前つきで弾くこと"""
    with pytest.raises(GraphError, match=re.escape(message)):
        parse_flow(_embedding_variant(operation, mutate))


def _add_llm_between(data: dict[str, Any]) -> None:
    """埋め込みの前に生成AI ノードを差し込む（混ぜてはいけない形にする）。

    Parameters
    ----------
    data : dict[str, Any]
        埋め込みのワークフローの定義（書き換える）。
    """
    data["nodes"].append(
        {"id": "llm", "type": "llm", "config": {"properties": dict(ECHO_PROPERTIES)}}
    )
    data["edges"] = [
        {"source": "start", "target": "llm"},
        {"source": "llm", "target": "embed"},
        {"source": "embed", "target": "end"},
    ]


def _add_second_embedding(data: dict[str, Any]) -> None:
    """埋め込みノードを 2 つ並べる。

    Parameters
    ----------
    data : dict[str, Any]
        埋め込みのワークフローの定義（書き換える）。
    """
    second = copy.deepcopy(data["nodes"][1])
    second["id"] = "embed-2"
    data["nodes"].append(second)
    data["edges"] = [
        {"source": "start", "target": "embed"},
        {"source": "embed", "target": "embed-2"},
        {"source": "embed-2", "target": "end"},
    ]


@pytest.mark.parametrize("mutate", [_add_llm_between, _add_second_embedding])
def test_parse_flow_rejects_embedding_mixed_with_other_nodes(mutate: Any) -> None:
    """学習・削除・同期のワークフローに、ほかのノード・2 つ目の埋め込みを混ぜると弾くこと"""
    with pytest.raises(GraphError, match="開始 → 埋め込み → 終了"):
        parse_flow(_embedding_variant("learn", mutate))


@pytest.mark.parametrize("end_config", [{"fixedText": "完了"}, {"source": "start"}])
def test_parse_flow_rejects_end_config_in_embedding_flow(
    end_config: dict[str, Any],
) -> None:
    """学習・削除・同期のワークフローの終了に、決まった文・入力にするノードを書くと弾くこと"""
    data = embedding_flow_data("kb", "sync")
    data["nodes"][2]["config"] = end_config

    with pytest.raises(GraphError, match="埋め込みの結果をそのまま返します"):
        parse_flow(data)


@pytest.mark.parametrize(
    ("register_mode", "output_type"),
    [("new", OUTPUT_TYPE_VDB_NEW), ("add", OUTPUT_TYPE_VDB_ADD)],
)
def test_compile_flow_builds_embedding_plan(
    register_mode: str, output_type: int
) -> None:
    """埋め込みノードは、登録方法に応じた出力モードと、埋め込みアダプタのプロパティを持つこと"""
    data = embedding_flow_data(
        "kb", "learn", registerMode=register_mode, defaultSplitLength=500
    )

    plans = compile_flow(parse_flow(data), os.environ)

    plan = plans["embed"]
    assert isinstance(plan, EmbeddingPlan)
    assert plan.operation == "learn"
    assert plan.output_type == output_type
    assert plan.default_split_length == 500
    assert plan.properties[EmbeddingPropertyIds.TENANT_ID] == "tenant-a"


def test_compile_flow_rejects_reserved_embedding_property() -> None:
    """エミュレーターが決める OUTPUT_DIR を、埋め込みノードに書くと弾くこと"""
    data = embedding_flow_data("kb", "sync")
    data["nodes"][1]["config"]["properties"]["OUTPUT_DIR"] = "/tmp"

    with pytest.raises(GraphError, match="ノード「embed」: OUTPUT_DIR"):
        compile_flow(parse_flow(data), os.environ)


@pytest.mark.parametrize(
    ("service_ids", "message"),
    [
        (["kb-*-x"], "* は末尾に 1 つだけ"),
        (["kb-**"], "* は末尾に 1 つだけ"),
        ([" kb"], "前後に空白"),
    ],
)
def test_parse_flow_rejects_invalid_service_id_pattern(
    service_ids: list[str], message: str
) -> None:
    """サービス ID の書き方が不正なとき、parse_flow で弾くこと"""
    with pytest.raises(GraphError, match=re.escape(message)):
        parse_flow(chat_flow_data("chat", service_ids=service_ids))


def test_parse_flow_rejects_catch_all_for_embedding() -> None:
    """受け皿（*）は、学習・削除・同期のワークフローには書けないこと"""
    with pytest.raises(GraphError, match="受け皿"):
        parse_flow(embedding_flow_data("kb", "delete", service_ids=["*"]))


def test_parse_flow_accepts_catch_all_for_chat() -> None:
    """受け皿（*）は、チャットのワークフローに書けること"""
    flow = parse_flow(chat_flow_data("default", service_ids=["*"]))

    assert flow.service_ids == ("*",)


@pytest.mark.parametrize(
    "service_ids", [["kb-learn"], ["kb-learn-*", "kb-learn"], ["*"]]
)
def test_parse_flow_rejects_placeholder_without_prefix_wildcard(
    service_ids: list[str],
) -> None:
    """接続の値に {name} を使うのに、末尾 * でないサービス ID があれば弾くこと"""
    data = embedding_flow_data("kb", "learn", service_ids=service_ids)
    if service_ids == ["*"]:
        data = chat_flow_data("kb", service_ids=service_ids)
        data["nodes"][1]["config"]["properties"]["MODEL_NAME"] = "m_{name}"
    else:
        data["nodes"][1]["config"]["properties"]["VDB_TABLE_NAME"] = "docs_{name}"

    with pytest.raises(GraphError, match="すべて末尾 \\*"):
        parse_flow(data)


def test_compile_flow_substitutes_suffix_into_properties() -> None:
    """{name} を、接尾辞（省けば検証用の x）に置き換えた定義を作ること"""
    data = embedding_flow_data("kb", "learn", service_ids=["kb-learn-*"])
    data["nodes"][1]["config"]["properties"]["VDB_TABLE_NAME"] = "docs_{name}"
    flow = parse_flow(data)

    sample = compile_flow(flow, os.environ)["embed"]
    named = compile_flow(flow, os.environ, "hr")["embed"]

    assert flow.uses_placeholder()
    assert sample.properties[EmbeddingPropertyIds.VDB_TABLE_NAME] == "docs_x"
    assert named.properties[EmbeddingPropertyIds.VDB_TABLE_NAME] == "docs_hr"
    # 元の定義は書き換えない
    assert flow.node("embed").config["properties"]["VDB_TABLE_NAME"] == "docs_{name}"
