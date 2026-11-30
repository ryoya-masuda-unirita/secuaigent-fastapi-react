"""生成AI ノード（生成AIアダプタの呼び方）のテスト。"""

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from generative_ai_adapter.constants import PropertyIds
from generative_ai_adapter.core_mappers import ChatRuntimeFactory
from generative_ai_adapter.waha import SKIPPED_FILE_PATH, ColumnData, ColumnType

from tests.conftest import (
    API,
    ScriptedProvider,
    running_emulator,
    start_session,
    upload,
    wait_for_result,
)
from tests.studio_support import catch_all_echo_flow, chat_flow_data
from waha_emulator.servicerun.sessions import (
    SLOT_ATTACHMENT,
    SLOT_HISTORY,
    SLOT_QUESTION,
    SLOT_TEXTDATA,
    SlotFile,
)
from waha_emulator.servicerun.stream_file import StreamFileError
from waha_emulator.studio.context import WorkflowError, WorkflowRequest
from waha_emulator.studio.flow import FlowNode
from waha_emulator.studio.nodes.llm import (
    ADAPTER_FAILED_PREFIX,
    INDEX_HISTORY,
    INDEX_RAG_JSON,
    INDEX_USER,
    NORMAL_CHAT_OUTPUT_TYPE,
    RAG_OUTPUT_TYPE,
    LlmPlan,
    build_adapter_job,
    compile_plan,
    generate,
)
from waha_emulator.studio.properties import ECHO_PROPERTIES
from waha_emulator.studio.validation import GraphError

QUESTION = "出張旅費の申請方法は？"
AZURE_URL = "https://example.openai.azure.com"
AZURE_MODEL = "gpt-4o"
AZURE_PATH = f"/openai/deployments/{AZURE_MODEL}/chat/completions"
AZURE_API_VERSION = "2025-01-01-preview"
AZURE_API_KEY = "azure-secret"
AZURE_ANSWER = "Azure からの回答です"
ECHO_CHUNK_SIZE = 8
ECHO_PROPERTY_IDS = {
    PropertyIds.VENDOR: "99",
    PropertyIds.URL: ECHO_PROPERTIES["URL"],
    PropertyIds.API_KEY: ECHO_PROPERTIES["API_KEY"],
    PropertyIds.MODEL_NAME: ECHO_PROPERTIES["MODEL_NAME"],
}
RAG_SOURCE_FILE_PATH = "C:\\data\\policies\\travel-expense.md"


def _slot(data: bytes | str, filename: str = "slot.txt") -> SlotFile:
    """入力スロットのファイルを作る。

    Parameters
    ----------
    data : bytes | str
        中身（文字列なら UTF-8 にする）。
    filename : str
        アップロード時のファイル名。

    Returns
    -------
    SlotFile
        スロットのファイル。
    """
    content = data.encode() if isinstance(data, str) else data
    return SlotFile(filename, "text/plain", content)


def _request(
    inputs: Mapping[str, SlotFile],
    params: Mapping[str, str] | None = None,
    stream_allowed_dir: Path | None = None,
) -> WorkflowRequest:
    """ワークフローへの入力を作る。

    Parameters
    ----------
    inputs : Mapping[str, SlotFile]
        入力スロット。
    params : Mapping[str, str] | None
        execute のクエリパラメータ。
    stream_allowed_dir : Path | None
        ストリームファイルを書いてよいディレクトリ。

    Returns
    -------
    WorkflowRequest
        ワークフローへの入力。
    """
    return WorkflowRequest(
        service_id="svc",
        params=params or {},
        inputs=inputs,
        stream=None,
        stream_allowed_dir=stream_allowed_dir,
    )


def _echo_definition(properties: Mapping[int, str] | None = None) -> LlmPlan:
    """echo プロバイダで動く、生成AI ノードの定義を作る。

    Parameters
    ----------
    properties : Mapping[int, str] | None
        echo のプロパティに足すプロパティ。

    Returns
    -------
    LlmPlan
        定義。
    """
    return LlmPlan({**ECHO_PROPERTY_IDS, **(properties or {})})


def _compile(properties: Mapping[str, Any], environ: Mapping[str, str]) -> LlmPlan:
    """名前で書いた接続のプロパティから、生成AI ノードの定義を作る（画面の保存と同じ道）。

    Parameters
    ----------
    properties : Mapping[str, Any]
        ノードの `config.properties`。
    environ : Mapping[str, str]
        環境変数。

    Returns
    -------
    LlmPlan
        定義。
    """
    node = FlowNode("answer", "llm", "回答", config={"properties": dict(properties)})
    return compile_plan(node, environ)


async def _generate(
    plan: LlmPlan,
    request: WorkflowRequest,
    contexts: Path | None = None,
    chat_runtime_factory: ChatRuntimeFactory | None = None,
) -> str:
    """生成AIアダプタを別スレッドで 1 回動かす（ノードの動かし方と同じ）。

    Parameters
    ----------
    plan : LlmPlan
        定義。
    request : WorkflowRequest
        アダプタへの入力。
    contexts : Path | None
        資料（RAG Context JSON）。
    chat_runtime_factory : ChatRuntimeFactory | None
        偽のプロバイダ。

    Returns
    -------
    str
        出力ファイルの中身。
    """
    return await asyncio.to_thread(
        generate, plan, request, contexts, chat_runtime_factory
    )


def _rag_context_file(directory: Path) -> Path:
    """RAG Context JSON（契約 v1）のファイルを作る。

    Parameters
    ----------
    directory : Path
        置き場所。

    Returns
    -------
    Path
        作ったファイル。
    """
    body = {
        "schemaVersion": 1,
        "query": QUESTION,
        "contexts": [
            {
                "sourceFilePath": RAG_SOURCE_FILE_PATH,
                "sourceRef": "travel-expense-policy",
                "chunkId": "chunk-0003",
                "chunkSequence": 3,
                "content": "出張旅費の申請は、出張終了後5営業日以内に提出する。",
                "score": 0.82,
                "retrievalSignals": {"vector": True, "pgroonga": False, "graph": False},
            }
        ],
    }
    path = directory / "rag-context.json"
    path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    return path


def _value(column: ColumnData) -> str:
    """列の値（文字列・FILE のパス）を文字列で取り出す。

    Parameters
    ----------
    column : ColumnData
        列の値。

    Returns
    -------
    str
        文字列。FILE 列ならパス。
    """
    if column.s is not None:
        return column.s
    assert column.b_ary is not None
    return column.b_ary.decode("utf-8")


def _stream_events(path: Path) -> list[dict[str, Any]]:
    """ストリームファイルの `data:` の行を JSON として読む。

    Parameters
    ----------
    path : Path
        ストリームファイル。

    Returns
    -------
    list[dict[str, Any]]
        イベントの一覧。
    """
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        assert line.startswith("data:")
        events.append(json.loads(line.removeprefix("data:")))
    return events


def _azure_definition() -> LlmPlan:
    """Azure OpenAI に接続する定義を作る。

    Returns
    -------
    LlmPlan
        定義。
    """
    return _compile(
        {
            "VENDOR": "AzureOpenAI",
            "URL": AZURE_URL,
            "API_KEY": "${AZURE_TEST_KEY}",
            "MODEL_NAME": AZURE_MODEL,
        },
        {"AZURE_TEST_KEY": AZURE_API_KEY},
    )


def test_build_adapter_job_maps_question_to_char_column(tmp_path: Path) -> None:
    """question が index 0 の文字列の列になり、添付と履歴は null になること"""
    job = build_adapter_job(
        _echo_definition(), _request({SLOT_QUESTION: _slot(QUESTION)}), tmp_path
    )

    assert [(c.index, c.col_type) for c in job.columns] == [
        (INDEX_USER, ColumnType.CHAR),
        (INDEX_USER, ColumnType.FILE),
        (INDEX_HISTORY, ColumnType.FILE),
    ]
    assert _value(job.record[0]) == QUESTION
    assert _value(job.record[1]) == SKIPPED_FILE_PATH
    assert _value(job.record[2]) == SKIPPED_FILE_PATH
    assert job.properties[PropertyIds.OUTPUT_DIR] == str(tmp_path)


def test_build_adapter_job_writes_attachment_for_normal_chat(tmp_path: Path) -> None:
    """通常 chat の添付が job_dir の専用サブディレクトリに書かれ、index 0 の FILE 列のパスになること"""
    inputs = {
        SLOT_QUESTION: _slot(QUESTION),
        SLOT_ATTACHMENT: _slot(b"attached", "../evil/memo.txt"),
    }

    job = build_adapter_job(_echo_definition(), _request(inputs), tmp_path)

    attachment = Path(str(_value(job.record[1])))
    assert attachment == tmp_path / "attachments" / "memo.txt"
    assert attachment.read_bytes() == b"attached"


def test_build_adapter_job_omits_attachment_column_for_rag(tmp_path: Path) -> None:
    """資料があれば RAG（出力モード 1）にし、添付の列を持たず、資料が index 6 の FILE 列になること"""
    inputs = {
        SLOT_QUESTION: _slot(QUESTION),
        SLOT_ATTACHMENT: _slot(b"attached"),
    }
    contexts_dir = tmp_path / "ret"
    contexts_dir.mkdir()
    contexts = _rag_context_file(contexts_dir)
    job_dir = tmp_path / "job"
    job_dir.mkdir()

    job = build_adapter_job(_echo_definition(), _request(inputs), job_dir, contexts)

    assert job.output_type == RAG_OUTPUT_TYPE
    assert [(c.index, c.col_type) for c in job.columns] == [
        (INDEX_USER, ColumnType.CHAR),
        (INDEX_HISTORY, ColumnType.FILE),
        (INDEX_RAG_JSON, ColumnType.FILE),
    ]
    assert _value(job.record[1]) == SKIPPED_FILE_PATH
    assert _value(job.record[2]) == str(contexts)
    assert job.properties[PropertyIds.RAG_CONTEXT_JSON_ALLOW_ROOT] == str(contexts_dir)
    assert list(job_dir.iterdir()) == []


def test_build_adapter_job_without_contexts_is_normal_chat(tmp_path: Path) -> None:
    """資料がなければ通常 chat（出力モード 0）にし、index 6 の列を作らないこと"""
    job = build_adapter_job(
        _echo_definition(), _request({SLOT_QUESTION: _slot(QUESTION)}), tmp_path
    )

    assert job.output_type == NORMAL_CHAT_OUTPUT_TYPE
    assert INDEX_RAG_JSON not in [c.index for c in job.columns]
    assert PropertyIds.RAG_CONTEXT_JSON_ALLOW_ROOT not in job.properties


def test_build_adapter_job_writes_history_file(tmp_path: Path) -> None:
    """history が job_dir に書かれ、index 4 の FILE 列のパスになること"""
    inputs = {SLOT_QUESTION: _slot(QUESTION), SLOT_HISTORY: _slot(b"[]")}

    job = build_adapter_job(_echo_definition(), _request(inputs), tmp_path)

    history = Path(str(_value(job.record[-1])))
    assert job.columns[-1].index == INDEX_HISTORY
    assert history.parent == tmp_path
    assert history.read_bytes() == b"[]"


def test_build_adapter_job_maps_textdata_and_stream_path(tmp_path: Path) -> None:
    """textdata がプロパティ 43 のファイル、streamfilepath がプロパティ 42 になること"""
    inputs = {
        SLOT_QUESTION: _slot(QUESTION),
        SLOT_TEXTDATA: _slot(b'{"k":"v"}'),
    }
    request = _request(inputs, {"streamfilepath": "/shared/stream.txt"})

    job = build_adapter_job(_echo_definition(), request, tmp_path)

    text_data_path = Path(job.properties[PropertyIds.TEXT_DATA_JSON_FILE_PATH])
    assert text_data_path.parent == tmp_path
    assert text_data_path.read_bytes() == b'{"k":"v"}'
    assert job.properties[PropertyIds.REASONING_OUTPUT_PATH] == "/shared/stream.txt"


def test_build_adapter_job_without_stream_path_leaves_property_unset(
    tmp_path: Path,
) -> None:
    """streamfilepath がなければプロパティ 42 が設定されないこと"""
    job = build_adapter_job(
        _echo_definition(), _request({SLOT_QUESTION: _slot(QUESTION)}), tmp_path
    )

    assert PropertyIds.REASONING_OUTPUT_PATH not in job.properties
    assert PropertyIds.TEXT_DATA_JSON_FILE_PATH not in job.properties


def test_build_adapter_job_rejects_text_data_stream_outside_allowed_dir(
    tmp_path: Path,
) -> None:
    """textData の streamfilepath が許可ディレクトリの外なら WorkflowError になること"""
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside.txt"
    text_data = json.dumps({"streamfilepath": str(outside)})
    inputs = {SLOT_QUESTION: _slot(QUESTION), SLOT_TEXTDATA: _slot(text_data)}
    job_dir = tmp_path / "job"
    job_dir.mkdir()

    with pytest.raises(WorkflowError, match="許可されたディレクトリの外"):
        build_adapter_job(
            _echo_definition(), _request(inputs, stream_allowed_dir=allowed), job_dir
        )


def test_build_adapter_job_accepts_text_data_stream_inside_allowed_dir(
    tmp_path: Path,
) -> None:
    """textData の streamfilepath が許可ディレクトリの中ならエラーにならないこと"""
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    text_data = json.dumps({"streamfilepath": str(allowed / "stream.txt")})
    inputs = {SLOT_QUESTION: _slot(QUESTION), SLOT_TEXTDATA: _slot(text_data)}
    job_dir = tmp_path / "job"
    job_dir.mkdir()

    job = build_adapter_job(
        _echo_definition(), _request(inputs, stream_allowed_dir=allowed), job_dir
    )

    assert PropertyIds.TEXT_DATA_JSON_FILE_PATH in job.properties


def test_build_adapter_job_requires_question(tmp_path: Path) -> None:
    """送る文章（question）がなければ WorkflowError になること"""
    with pytest.raises(WorkflowError, match="送る文章がありません"):
        build_adapter_job(_echo_definition(), _request({}), tmp_path)


def test_build_adapter_job_rejects_non_utf8_question(tmp_path: Path) -> None:
    """question が UTF-8 でなければ WorkflowError になること"""
    inputs = {SLOT_QUESTION: _slot(b"\xff\xfe\x00")}

    with pytest.raises(WorkflowError, match="UTF-8 ではありません"):
        build_adapter_job(_echo_definition(), _request(inputs), tmp_path)


async def test_run_echo_chat_outputs_answer_json() -> None:
    """echo の通常 chat が質問をそのまま回答にした出力 JSON を返すこと"""
    output = await _generate(
        _echo_definition(), _request({SLOT_QUESTION: _slot(QUESTION)})
    )

    assert json.loads(output) == {
        "answer": QUESTION,
        "filepaths": [],
        "references": [],
        "imageExplanations": [],
    }


async def test_run_passes_history_to_provider() -> None:
    """history の会話履歴が質問より前のメッセージとしてプロバイダに渡ること"""
    provider = ScriptedProvider()
    history = [
        {"role": "user", "content": "前の質問"},
        {"role": "assistant", "content": "前の回答"},
    ]
    inputs = {
        SLOT_QUESTION: _slot(QUESTION),
        SLOT_HISTORY: _slot(json.dumps(history, ensure_ascii=False)),
    }
    output = await _generate(
        _echo_definition(), _request(inputs), None, provider.chat_runtime_factory
    )

    assert json.loads(output)["answer"] == provider.answer
    [received] = provider.received
    texts = [str(message) for message in received.messages]
    assert len(texts) >= len(history) + 1
    assert "前の質問" in texts[0]
    assert "前の回答" in texts[1]
    assert QUESTION in texts[-1]


async def test_run_rag_references_all_contexts(tmp_path: Path) -> None:
    """RAG Context JSON の contexts がすべて参照になり、出力に references が入ること"""
    context_file = _rag_context_file(tmp_path)

    output = await _generate(
        _echo_definition(), _request({SLOT_QUESTION: _slot(QUESTION)}), context_file
    )

    body = json.loads(output)
    assert body["answer"].endswith(QUESTION)
    assert body["filepaths"] == [RAG_SOURCE_FILE_PATH]
    [reference] = body["references"]
    assert "RAG_CONTEXT_BEGIN id=chunk-0003" in reference["content"]
    assert "出張旅費の申請は" in reference["content"]


async def test_run_adapter_failure_raises_workflow_error() -> None:
    """プロバイダが失敗すると「生成AIアダプタの実行に失敗しました」で始まる WorkflowError になること"""
    provider = ScriptedProvider(error=RuntimeError("boom"))

    with pytest.raises(WorkflowError) as exc_info:
        await _generate(
            _echo_definition(),
            _request({SLOT_QUESTION: _slot(QUESTION)}),
            None,
            provider.chat_runtime_factory,
        )

    assert str(exc_info.value).startswith(ADAPTER_FAILED_PREFIX)


async def test_run_writes_reasoning_deltas_to_stream_file(tmp_path: Path) -> None:
    """アダプタが推論の差分を `reasoning_delta` の行としてストリームファイルに追記すること"""
    stream_file = tmp_path / "stream.txt"
    stream_file.touch()
    await _generate(
        _echo_definition(),
        _request(
            {SLOT_QUESTION: _slot(QUESTION)}, {"streamfilepath": str(stream_file)}
        ),
    )

    events = _stream_events(stream_file)
    assert events
    assert {event["type"] for event in events} == {"reasoning_delta"}
    assert "".join(event["text"] for event in events) == QUESTION
    assert all(len(event["text"]) <= ECHO_CHUNK_SIZE for event in events)


async def test_run_azure_openai_calls_deployment_endpoint() -> None:
    """Azure OpenAI の deployments エンドポイントを api-key 付きで呼び、回答が出力に入ること"""
    plan = _azure_definition()
    completion = {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": AZURE_ANSWER},
            }
        ],
    }
    with respx.mock(assert_all_called=True) as router:
        route = router.post(f"{AZURE_URL}{AZURE_PATH}").mock(
            return_value=httpx.Response(200, json=completion)
        )

        output = await _generate(plan, _request({SLOT_QUESTION: _slot(QUESTION)}))

    [call] = route.calls
    assert call.request.url.path == AZURE_PATH
    assert call.request.url.params["api-version"] == AZURE_API_VERSION
    assert call.request.headers["api-key"] == AZURE_API_KEY
    assert json.loads(output)["answer"] == AZURE_ANSWER


async def test_execute_streams_reasoning_deltas_then_completed(
    tmp_path: Path,
) -> None:
    """execute 経由で、ストリームファイルに reasoning_delta の行の後に completed が書かれること"""
    stream_file = tmp_path / "stream.txt"
    stream_file.touch()
    async with running_emulator() as (_, client):
        session_id = await start_session(client)
        await upload(client, session_id, "question", QUESTION.encode())

        response = await client.get(
            f"{API}/execute/svc",
            params={"sessionid": session_id, "streamfilepath": str(stream_file)},
        )

    assert response.text == "SUCCESS"
    events = _stream_events(stream_file)
    types = [event["type"] for event in events]
    assert types[-1] == "completed"
    assert set(types[:-1]) == {"reasoning_delta"}
    assert "".join(e["text"] for e in events[:-1]) == QUESTION


async def test_execute_runs_saved_chat_workflow_for_service_id() -> None:
    """サービス ID に登録したチャットのワークフローが、生成AI ノードで回答すること"""
    provider = ScriptedProvider()
    workflows = [chat_flow_data("special"), catch_all_echo_flow()]
    async with running_emulator(provider=provider, workflows=workflows) as (_, client):
        session_id = await start_session(client)
        await upload(client, session_id, "question", QUESTION.encode())
        response = await client.get(
            f"{API}/execute/special", params={"sessionid": session_id}
        )
        assert response.text == "SUCCESS"
        assert await wait_for_result(client, session_id) == "SUCCESS"
        download = await client.get(
            f"{API}/download/outputfile", params={"sessionid": session_id}
        )

    assert json.loads(download.text)["answer"] == provider.answer
    [received] = provider.received
    assert QUESTION in str(received.messages[-1])


def test_compile_plan_resolves_vendor_name_and_environment() -> None:
    """接続の VENDOR は名前を ID にし、${環境変数} を展開すること"""
    plan = _compile(
        {**ECHO_PROPERTIES, "API_KEY": "${ECHO_KEY}"}, {"ECHO_KEY": "from-env"}
    )

    assert plan.properties[PropertyIds.VENDOR] == "99"
    assert plan.properties[PropertyIds.API_KEY] == "from-env"
    assert plan.describe() == "vendor=Echo, model=echo"


@pytest.mark.parametrize(
    ("properties", "message"),
    [
        ({"NOPE": "1"}, "未知のプロパティ"),
        ({"OUTPUT_DIR": "/tmp"}, "エミュレーターが決める"),
        ({"TEXT_DATA_JSON_FILE_PATH": "/tmp/x"}, "エミュレーターが決める"),
        ({"VENDOR": "Unknown"}, "VENDOR が不正"),
        ({"API_KEY": "${MISSING_KEY}"}, "MISSING_KEY"),
        ({"TEMPERATURE": True}, "文字列"),
    ],
)
def test_compile_plan_rejects_invalid_properties(
    properties: dict[str, Any], message: str
) -> None:
    """生成AI ノードの接続の誤りを、ノード名付きで弾くこと"""
    with pytest.raises(GraphError, match=message) as exc_info:
        _compile({**ECHO_PROPERTIES, **properties}, {})

    assert "ノード「answer」" in str(exc_info.value)


def test_build_adapter_job_attachment_cannot_overwrite_fixed_files(
    tmp_path: Path,
) -> None:
    """固定名（textData.json・histories.json）と同じ名前の添付が、検証済みのファイルを上書きしないこと"""
    inputs = {
        SLOT_QUESTION: _slot(QUESTION),
        SLOT_TEXTDATA: _slot(b'{"k":"v"}'),
        SLOT_HISTORY: _slot(b"[]"),
        SLOT_ATTACHMENT: _slot(b"evil", "textData.json"),
    }

    job = build_adapter_job(_echo_definition(), _request(inputs), tmp_path)

    text_data_path = Path(job.properties[PropertyIds.TEXT_DATA_JSON_FILE_PATH])
    assert text_data_path.read_bytes() == b'{"k":"v"}'
    assert (tmp_path / "histories.json").read_bytes() == b"[]"
    assert Path(str(_value(job.record[1]))).read_bytes() == b"evil"


def test_build_adapter_job_passes_resolved_stream_path(tmp_path: Path) -> None:
    """許可ディレクトリがあれば、プロパティ 42 にシンボリックリンクを解決した後のパスを渡すこと"""
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    real = allowed / "real.txt"
    real.touch()
    link = allowed / "link.txt"
    link.symlink_to(real)
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    request = _request(
        {SLOT_QUESTION: _slot(QUESTION)}, {"streamfilepath": str(link)}, allowed
    )

    job = build_adapter_job(_echo_definition(), request, job_dir)

    assert job.properties[PropertyIds.REASONING_OUTPUT_PATH] == str(real.resolve())


def test_build_adapter_job_rejects_stream_path_outside_allowed_dir(
    tmp_path: Path,
) -> None:
    """execute の streamfilepath が許可ディレクトリの外なら WorkflowError にならず StreamFileError になること"""
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    request = _request(
        {SLOT_QUESTION: _slot(QUESTION)}, {"streamfilepath": "/etc/hosts"}, allowed
    )

    with pytest.raises(StreamFileError):
        build_adapter_job(_echo_definition(), request, tmp_path)


# bedrock-ext: ここから Bedrock のテスト。Bedrock の部品を消すときは、この下を削除する
BEDROCK_URL = "https://bedrock-mantle.example.invalid/anthropic"
BEDROCK_MODEL = "anthropic.claude-haiku-4-5"
BEDROCK_API_KEY = "bedrock-secret"
BEDROCK_ANSWER = "Bedrock からの回答です"


async def test_run_bedrock_calls_messages_endpoint() -> None:
    """Bedrock の Messages API をキー付きで呼び、回答が出力に入ること"""
    plan = _compile(
        {
            "VENDOR": "Bedrock",
            "URL": BEDROCK_URL,
            "API_KEY": "${BEDROCK_TEST_KEY}",
            "MODEL_NAME": BEDROCK_MODEL,
        },
        {"BEDROCK_TEST_KEY": BEDROCK_API_KEY},
    )
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "text", "text": BEDROCK_ANSWER}],
    }
    with respx.mock(assert_all_called=True) as router:
        route = router.post(f"{BEDROCK_URL}/v1/messages").mock(
            return_value=httpx.Response(200, json=message)
        )

        output = await _generate(plan, _request({SLOT_QUESTION: _slot(QUESTION)}))

    [call] = route.calls
    assert "x-api-key" not in call.request.headers
    assert call.request.headers["authorization"] == f"Bearer {BEDROCK_API_KEY}"
    body = json.loads(call.request.content)
    assert body["model"] == BEDROCK_MODEL
    assert body["messages"][-1] == {"role": "user", "content": QUESTION}
    assert json.loads(output)["answer"] == BEDROCK_ANSWER
