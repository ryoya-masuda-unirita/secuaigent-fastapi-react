"""埋め込みノード（学習・削除・同期）のテスト。

アダプタが書くベクトルDB は、メモリ上の偽物（行のリスト）に差し替える。実際の
PostgreSQL・埋め込み API には接続しない（実 DB での確認は docs/issue-300/08）。
server-local の WahaClient と、server-local が TSV を読む関数を通した結合テストも含む。
"""

import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from app.clients.waha_client import SLOT_FILE as WAHA_SLOT_FILE
from app.clients.waha_client import SLOT_OUTPUT
from app.core.jsonutil import java_split
from app.schemas.message import UploadedFile
from app.services import file_service
from embedding_adapter.app import App
from embedding_adapter.constants import PropertyIds
from embedding_adapter.controller.embedding_controller import EmbeddingController
from embedding_adapter.domain import Embedding, VectorDBConfig
from embedding_adapter.model import AbstractEmbeddingModel, AbstractVectorStoreService

from tests.studio_support import embedding_flow_data
from waha_emulator.servicerun.sessions import SlotFile
from waha_emulator.studio.context import WorkflowError, WorkflowRequest
from waha_emulator.studio.flow import FlowNode
from waha_emulator.studio.nodes import embedding as embedding_node
from waha_emulator.studio.nodes.embedding import (
    EmbeddingPlan,
    EmbeddingRunner,
    compile_plan,
    learn_output,
    parse_adapter_tsv,
    parse_config,
)
from waha_emulator.studio.validation import GraphError

ECHO_PROPERTIES = {
    "VENDOR": "Echo",
    "URL": "http://echo.invalid",
    "API_KEY": "echo",
    "MODEL_NAME": "echo",
    "TENANT_ID": "tenant-a",
    "VDB_VENDOR": "PostgreSQL(PGVector)",
    "VDB_TABLE_NAME": "docs",
}


class FakeVectorDb:
    """メモリ上のベクトルDB（行の一覧）。"""

    def __init__(self) -> None:
        """空のテーブルを作る。"""
        self.rows: list[dict[str, str]] = []


class FakeModel(AbstractEmbeddingModel):
    """固定のベクトルを返す偽の埋め込みモデル。"""

    def create_embedding(self, text: str | None) -> list[float]:
        """固定のベクトルを返す。

        Parameters
        ----------
        text : str | None
            入力（使わない）。

        Returns
        -------
        list[float]
            ベクトル。
        """
        return [0.1]


class FakeStore(AbstractVectorStoreService):
    """偽のベクトルDB に行を書くストア。"""

    def __init__(self, db: FakeVectorDb) -> None:
        """書き込み先を受け取る。

        Parameters
        ----------
        db : FakeVectorDb
            書き込み先。
        """
        self._db = db

    def add(self, embedding: Embedding) -> str:
        """行を追加して行 ID を返す。

        Parameters
        ----------
        embedding : Embedding
            追加するチャンク。

        Returns
        -------
        str
            行 ID。
        """
        row_id = str(uuid.uuid4())
        self._db.rows.append(
            {
                "id": row_id,
                "fileid": embedding.file_unique_id or "",
                "filepath": embedding.source_file_path or "",
                "content": embedding.content or "",
            }
        )
        return row_id

    def delete(self, id: str) -> None:
        """ファイル ID の行をすべて消す。

        Parameters
        ----------
        id : str
            ファイル ID。
        """
        self._db.rows = [r for r in self._db.rows if r["fileid"] != id]

    def update(self, embedding: Embedding) -> None:
        """何もしない。

        Parameters
        ----------
        embedding : Embedding
            チャンク。
        """

    def search(self, query: str, top_k: int) -> list[Embedding]:
        """空の結果を返す。

        Parameters
        ----------
        query : str
            検索文字列。
        top_k : int
            件数。

        Returns
        -------
        list[Embedding]
            空のリスト。
        """
        return []


class FakeCursor:
    """`fetchall` だけを持つ偽のカーソル。"""

    def __init__(self, rows: list[tuple[str, ...]]) -> None:
        """結果の行を受け取る。

        Parameters
        ----------
        rows : list[tuple[str, ...]]
            結果の行。
        """
        self._rows = rows

    def fetchall(self) -> list[tuple[str, ...]]:
        """結果の行を返す。

        Returns
        -------
        list[tuple[str, ...]]
            結果の行。
        """
        return self._rows


class FakeConnection:
    """ワークフローが投げる 2 種類の SELECT に答える偽の接続。"""

    def __init__(self, db: FakeVectorDb) -> None:
        """偽のベクトルDB を受け取る。

        Parameters
        ----------
        db : FakeVectorDb
            偽のベクトルDB。
        """
        self._db = db

    def execute(self, sql: str, params: tuple[Any, ...]) -> FakeCursor:
        """行 ID からファイル ID を引く SELECT と、同期の SELECT に答える。

        Parameters
        ----------
        sql : str
            SQL。
        params : tuple[Any, ...]
            パラメータ。

        Returns
        -------
        FakeCursor
            結果。
        """
        if sql.startswith("UPDATE"):
            logical_path, file_ids = params
            for row in self._db.rows:
                if row["fileid"] in file_ids:
                    row["filepath"] = logical_path
            return FakeCursor([])
        if "ANY(%s)" in sql:
            wanted = set(params[0])
            return FakeCursor(
                [
                    (r["id"], r["fileid"])
                    for r in self._db.rows
                    if r["id"] in wanted or r["fileid"] in wanted
                ]
            )
        offset, limit = params
        ordered = sorted(self._db.rows, key=lambda r: (r["fileid"], r["id"]))
        page = ordered[offset : offset + limit]
        return FakeCursor([(r["filepath"], r["id"], r["fileid"]) for r in page])

    def close(self) -> None:
        """何もしない。"""


class StubbedEmbeddingWorkflow(EmbeddingRunner):
    """DB・埋め込み API の代わりに偽物を差し込む、埋め込みノードの処理。"""

    def __init__(
        self,
        plan: EmbeddingPlan,
        db: FakeVectorDb,
        source_allowed_dir: Path | None = None,
    ) -> None:
        """偽の DB を受け取る。

        Parameters
        ----------
        plan : EmbeddingPlan
            埋め込みノードの定義。
        db : FakeVectorDb
            偽のベクトルDB。
        source_allowed_dir : Path | None
            `filepath` を読んでよいディレクトリ。
        """
        super().__init__(plan, source_allowed_dir, lambda config: FakeConnection(db))
        self.db = db
        self.schema_calls = 0

    def _new_app(self, job_dir: Path, output_type: int) -> App:
        """偽のコントローラーを差し込んだ App を作る。

        Parameters
        ----------
        job_dir : Path
            ジョブのディレクトリ。
        output_type : int
            出力モード。

        Returns
        -------
        App
            アダプタ。
        """
        app = super()._new_app(job_dir, output_type)
        app.embedding_controller = EmbeddingController(
            "",
            app.proxy_setting,
            app.access_credential,
            app.vector_db_config,
            app.image_explanation_mode,
            embedding_model=FakeModel(),
            vector_db_model=FakeStore(self.db),
        )
        return app

    def _ensure_graphrag_schema(self, config: VectorDBConfig) -> None:
        """スキーマの用意を呼んだ回数だけ数える。

        Parameters
        ----------
        config : VectorDBConfig
            ベクトルDB の設定。
        """
        self.schema_calls += 1


def node_of(operation: str, **extra: Any) -> FlowNode:
    """埋め込みノードを作る（設定は parse_config で検証する）。

    Parameters
    ----------
    operation : str
        learn・delete・sync。
    **extra : Any
        `config` に足す・上書きする項目（registerMode・defaultSplitLength・properties）。

    Returns
    -------
    FlowNode
        ノード。
    """
    raw = {"operation": operation, "properties": ECHO_PROPERTIES, **extra}
    return FlowNode(
        "embed", "embedding", "埋め込み", config=parse_config(raw, "ノード「embed」")
    )


def definition(operation: str, **extra: Any) -> EmbeddingPlan:
    """埋め込みノードの、アダプタを動かす定義を作る。

    Parameters
    ----------
    operation : str
        learn・delete・sync。
    **extra : Any
        `config` に足す項目（registerMode など）。

    Returns
    -------
    EmbeddingPlan
        定義。
    """
    return compile_plan(node_of(operation, **extra), {})


def request(
    params: dict[str, str] | None = None,
    upload: tuple[str, bytes] | None = None,
) -> WorkflowRequest:
    """ワークフローへの入力を作る。

    Parameters
    ----------
    params : dict[str, str] | None
        execute のクエリパラメータ。
    upload : tuple[str, bytes] | None
        file スロットのファイル名と中身。

    Returns
    -------
    WorkflowRequest
        入力。
    """
    inputs = {}
    if upload is not None:
        inputs["file"] = SlotFile(upload[0], "text/plain", upload[1])
    return WorkflowRequest(
        service_id="svc", params=params or {}, inputs=inputs, stream=None
    )


async def learn(workflow: EmbeddingRunner, text: str, split: str = "30") -> str:
    """ファイルをアップロードして学習する。

    Parameters
    ----------
    workflow : EmbeddingRunner
        学習の処理。
    text : str
        ファイルの中身。
    split : str
        splitLength。

    Returns
    -------
    str
        学習結果の TSV。
    """
    return await workflow.run(
        request({"splitLength": split}, ("規程.txt", text.encode("utf-8")))
    )


TEXT = (
    "第1条 目的\n本規程は経費精算の手順を定める。\n第2条 申請\n申請は月末までに行う。\n"
)


async def test_learn_returns_file_id_and_part_ids_per_chunk() -> None:
    """学習はチャンクごとに「ファイル ID・パート ID」の TSV を返し、DB に行が入ること"""
    db = FakeVectorDb()
    output = await learn(StubbedEmbeddingWorkflow(definition("learn"), db), TEXT)

    lines = [line.split("\t") for line in output.splitlines()]
    assert len(lines) == len(db.rows) >= 2
    assert {line[0] for line in lines} == {f'"{db.rows[0]["fileid"]}"'}
    assert [line[1].strip('"') for line in lines] == [r["id"] for r in db.rows]
    assert {r["filepath"] for r in db.rows} == {"規程.txt"}


async def test_learn_uses_default_split_length_when_param_is_blank() -> None:
    """splitLength が空なら、定義の defaultSplitLength で分割すること"""
    db = FakeVectorDb()
    workflow = StubbedEmbeddingWorkflow(definition("learn", defaultSplitLength=5), db)
    await workflow.run(
        request({"splitLength": ""}, ("a.txt", b"aaaaa\nbbbbb\nccccc\n"))
    )
    assert len(db.rows) == 3


@pytest.mark.parametrize("split", ["abc", "0", "-3"])
async def test_learn_rejects_invalid_split_length(split: str) -> None:
    """splitLength が数値でない・0 以下なら失敗すること"""
    workflow = StubbedEmbeddingWorkflow(definition("learn"), FakeVectorDb())
    with pytest.raises(WorkflowError, match="splitLength"):
        await learn(workflow, TEXT, split)


async def test_learn_reads_filepath_under_allowed_dir(tmp_path: Path) -> None:
    """file がなければ、許可されたディレクトリの中の filepath を読んで学習すること"""
    source = tmp_path / "server" / "手順.txt"
    source.parent.mkdir()
    source.write_text(TEXT, encoding="utf-8")
    db = FakeVectorDb()
    workflow = StubbedEmbeddingWorkflow(
        definition("learn"), db, source_allowed_dir=tmp_path
    )

    await workflow.run(request({"splitLength": "30", "filepath": str(source)}))

    assert db.rows and db.rows[0]["filepath"] == str(source.resolve())


async def test_learn_filepath_is_rejected_outside_allowed_dir(tmp_path: Path) -> None:
    """許可されたディレクトリの外の filepath は読まないこと"""
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    workflow = StubbedEmbeddingWorkflow(
        definition("learn"), FakeVectorDb(), source_allowed_dir=allowed
    )
    with pytest.raises(WorkflowError, match="許可されたディレクトリの外"):
        await workflow.run(request({"filepath": str(outside)}))


async def test_learn_filepath_requires_allowed_dir_setting(tmp_path: Path) -> None:
    """SOURCE_ALLOWED_DIR がなければ、filepath による学習は失敗すること"""
    source = tmp_path / "a.txt"
    source.write_text("x", encoding="utf-8")
    workflow = StubbedEmbeddingWorkflow(definition("learn"), FakeVectorDb())
    with pytest.raises(WorkflowError, match="SOURCE_ALLOWED_DIR"):
        await workflow.run(request({"filepath": str(source)}))


async def test_learn_without_file_fails() -> None:
    """file も filepath もなければ失敗すること"""
    workflow = StubbedEmbeddingWorkflow(definition("learn"), FakeVectorDb())
    with pytest.raises(WorkflowError, match="学習するファイルがありません"):
        await workflow.run(request({"splitLength": "10"}))


async def test_learn_fails_when_nothing_was_registered() -> None:
    """アダプタが 1 行も登録しなかったら（空のファイルなど）失敗すること"""
    workflow = StubbedEmbeddingWorkflow(
        definition("learn", registerMode="add"), FakeVectorDb()
    )
    with pytest.raises(WorkflowError):
        await workflow.run(request({"splitLength": "10"}, ("empty.txt", b"")))


async def test_adapter_failure_is_reported_with_prefix() -> None:
    """アダプタが失敗したら「埋め込みアダプタの実行に失敗しました」の理由になること"""
    workflow = StubbedEmbeddingWorkflow(definition("learn"), FakeVectorDb())
    with pytest.raises(WorkflowError, match="埋め込みアダプタの実行に失敗しました"):
        await workflow.run(request({"splitLength": "10"}, ("a.docx", b"not a zip")))


async def test_delete_resolves_part_ids_to_file_ids_and_deletes_the_file() -> None:
    """削除はパート ID からファイル ID を引き、そのファイルの行をすべて消すこと"""
    db = FakeVectorDb()
    learn_workflow = StubbedEmbeddingWorkflow(definition("learn"), db)
    await learn(learn_workflow, TEXT)
    other = await learn(learn_workflow, "別のファイル\n")
    kept_file_id = other.splitlines()[0].split("\t")[0].strip('"')
    first_part = db.rows[0]["id"]
    delete_workflow = StubbedEmbeddingWorkflow(definition("delete"), db)

    output = await delete_workflow.run(
        request(upload=("ids.txt", f"{first_part}\n".encode()))
    )

    assert output == ""
    assert {r["fileid"] for r in db.rows} == {kept_file_id}
    assert delete_workflow.schema_calls == 1


async def test_delete_without_ids_fails() -> None:
    """削除する ID がなければ失敗すること"""
    workflow = StubbedEmbeddingWorkflow(definition("delete"), FakeVectorDb())
    with pytest.raises(WorkflowError, match="削除するパート ID"):
        await workflow.run(request())
    with pytest.raises(WorkflowError, match="削除するパート ID"):
        await workflow.run(request(upload=("ids.txt", b"\n \n")))


async def test_sync_lists_registered_rows_with_paging() -> None:
    """同期は登録済みの行を「パス・パート ID・ファイル ID」で返し、start/end で区切ること"""
    db = FakeVectorDb()
    await learn(StubbedEmbeddingWorkflow(definition("learn"), db), TEXT, "10")
    sync = StubbedEmbeddingWorkflow(definition("sync"), db)

    full = await sync.run(request({"start": "0", "end": "100"}))
    page = await sync.run(request({"start": "1", "end": "2"}))

    lines = [line.split("\t") for line in full.splitlines()]
    assert len(lines) == len(db.rows)
    assert all(len(line) == 3 for line in lines)
    assert page.splitlines() == full.splitlines()[1:2]


async def test_sync_and_delete_require_postgresql() -> None:
    """削除・同期は PostgreSQL(PGVector) 以外では失敗すること"""
    plan = definition(
        "sync", properties={**ECHO_PROPERTIES, "VDB_VENDOR": "Azure AI Search"}
    )
    workflow = StubbedEmbeddingWorkflow(plan, FakeVectorDb())
    with pytest.raises(WorkflowError, match="PostgreSQL"):
        await workflow.run(request({"start": "0", "end": "10"}))


def test_parse_adapter_tsv_handles_multiline_text_and_skips_empty_part_ids() -> None:
    """アダプタの TSV は本文の改行を含めて読み、パート ID が空の行は除くこと"""
    text = '"/a.txt"\t"行1\n行2\n"\t"p1"\t"f1"\n"/a.txt"\t"本文"\t""\t"f1"\n'
    chunks = parse_adapter_tsv(text)
    assert [(c.path, c.part_id, c.file_id) for c in chunks] == [("/a.txt", "p1", "f1")]
    assert learn_output(chunks) == '"f1"\t"p1"\r\n'


@pytest.mark.parametrize(
    ("operation", "extra", "output_type"),
    [
        ("learn", {}, 3),
        ("learn", {"registerMode": "new"}, 3),
        ("learn", {"registerMode": "add"}, 1),
        ("delete", {}, 2),
        ("sync", {}, 0),
    ],
)
def test_compile_plan_sets_output_type_by_operation(
    operation: str, extra: dict[str, Any], output_type: int
) -> None:
    """学習は登録方法（new: 新規登録 3・add: 追加登録 1）、削除は 2 の出力モードになること"""
    plan = definition(operation, **extra)

    assert plan.operation == operation
    assert plan.output_type == output_type


def test_parse_config_fills_learn_defaults_and_leaves_others_empty() -> None:
    """学習は登録方法・分割文字数の既定値を入れ、削除・同期では None にすること"""
    learn_config = node_of("learn").config
    sync_config = node_of("sync").config

    assert learn_config["registerMode"] == "new"
    assert learn_config["defaultSplitLength"] == 1000
    assert sync_config["registerMode"] is None
    assert sync_config["defaultSplitLength"] is None
    assert definition("sync").default_split_length == 1000
    assert definition("learn", defaultSplitLength=5).default_split_length == 5


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ({"properties": {}}, "operation"),
        ({"operation": "unknown"}, "operation"),
        ({"operation": "learn", "registerMode": "replace"}, "registerMode"),
        ({"operation": "delete", "registerMode": "new"}, "learn のときだけ"),
        ({"operation": "sync", "defaultSplitLength": 10}, "learn のときだけ"),
        ({"operation": "learn", "defaultSplitLength": 0}, "defaultSplitLength"),
        ({"operation": "learn", "defaultSplitLength": True}, "defaultSplitLength"),
        ({"operation": "learn", "defaultSplitLength": "10"}, "defaultSplitLength"),
        ({"operation": "learn", "properties": []}, "properties"),
    ],
)
def test_parse_config_rejects_invalid_settings(
    raw: dict[str, Any], message: str
) -> None:
    """何をするか・登録方法・分割文字数の誤りを、理由付きで弾くこと"""
    with pytest.raises(GraphError, match=message):
        parse_config(raw, "ノード「embed」")


@pytest.mark.parametrize(
    "properties",
    [
        {"NOPE": "1"},
        {"OUTPUT_DIR": "C:\\x"},
        {"VENDOR": "Unknown"},
        {"URL": "ftp://x"},
    ],
)
def test_compile_plan_rejects_invalid_properties(properties: dict[str, str]) -> None:
    """未知の名前・エミュレーターが決める名前・不正な値の接続は、ノード名付きで弾くこと"""
    with pytest.raises(GraphError, match="ノード「embed」"):
        definition("learn", properties={**ECHO_PROPERTIES, **properties})


def test_compile_plan_expands_environment_references() -> None:
    """接続の値の ${環境変数} を展開し、ない環境変数は弾くこと"""
    node = node_of("learn", properties={**ECHO_PROPERTIES, "VDB_PASSWORD": "${PW}"})

    assert "secret" in compile_plan(node, {"PW": "secret"}).properties.values()
    with pytest.raises(GraphError, match="PW"):
        compile_plan(node, {})


def _stub_runner_factory(
    db: FakeVectorDb,
) -> Callable[..., StubbedEmbeddingWorkflow]:
    """埋め込みノードが作る処理を、偽の DB を使うものに差し替える関数を返す。

    Parameters
    ----------
    db : FakeVectorDb
        偽のベクトルDB。

    Returns
    -------
    Callable[..., StubbedEmbeddingWorkflow]
        `EmbeddingRunner(plan, source_allowed_dir, connection_opener)` の代わり。
    """

    def factory(
        plan: EmbeddingPlan, source_allowed_dir: Path | None, opener: Any
    ) -> StubbedEmbeddingWorkflow:
        """偽の DB を使う処理を作る。

        Parameters
        ----------
        plan : EmbeddingPlan
            埋め込みノードの定義。
        source_allowed_dir : Path | None
            `filepath` を読んでよいディレクトリ。
        opener : Any
            接続を開く関数（使わない。偽の DB につなぐ）。

        Returns
        -------
        StubbedEmbeddingWorkflow
            偽の DB を使う処理。
        """
        return StubbedEmbeddingWorkflow(plan, db, source_allowed_dir)

    return factory


async def test_server_local_learn_sync_delete_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """server-local から、埋め込みのワークフローで学習→同期→削除でき、TSV が読めること"""
    # server-local を読み込む結合テストの部品（ほかのテストの読み込みを、それに縛らない）
    from tests.test_server_local_roundtrip import connected

    db = FakeVectorDb()
    monkeypatch.setattr(embedding_node, "EmbeddingRunner", _stub_runner_factory(db))
    workflows = [
        embedding_flow_data(f"{op}-flow", op, service_ids=[f"{op}-svc"])
        for op in ("learn", "sync", "delete")
    ]
    async with connected(tmp_path, workflows=workflows) as env:
        job = await file_service._run_waha_create_job(
            env.waha,
            service_name="learn-svc",
            upload=UploadedFile("規程.txt", "text/plain", TEXT.encode("utf-8")),
            split_length="30",
            reference="/mnt/file-server",
        )
        file_id, part_ids = job.file_id, job.part_ids
        assert part_ids == [r["id"] for r in db.rows] and len(part_ids) >= 2
        assert {r["fileid"] for r in db.rows} == {file_id}

        session_id = await env.waha.start_session()
        await env.waha.execute_sync(session_id, "sync-svc", 0, 100)
        await env.waha.get_results(session_id)
        tsv = await env.waha.download_file(session_id, SLOT_OUTPUT)
        await env.waha.end_session(session_id)
        fields = [
            file_service._split_fields(line)
            for line in java_split(
                file_service._strip_bom(tsv), file_service.LINE_SEPARATOR
            )
        ]
        assert sorted((f[1], f[2]) for f in fields) == sorted(
            (p, file_id) for p in part_ids
        )
        assert {f[0] for f in fields} == {"/mnt/file-server/規程.txt"}

        await file_service._run_waha_delete_job(
            env.waha, service_name="delete-svc", part_ids=part_ids
        )
        assert db.rows == []
    assert WAHA_SLOT_FILE == "file"


async def test_delete_accepts_file_ids_and_skips_unknown_ids() -> None:
    """削除はファイル ID でも消せ、どちらにも当たらない ID は飛ばして成功にすること"""
    db = FakeVectorDb()
    workflow = StubbedEmbeddingWorkflow(definition("learn"), db)
    await learn(workflow, TEXT)
    file_id = db.rows[0]["fileid"]
    delete_workflow = StubbedEmbeddingWorkflow(definition("delete"), db)

    await delete_workflow.run(
        request(upload=("ids.txt", f"{file_id}\nalready-deleted-part\n".encode()))
    )

    assert db.rows == []


async def test_delete_with_only_unknown_ids_deletes_nothing() -> None:
    """どの行にも当たらない ID だけの削除は、何も消さず成功にすること"""
    db = FakeVectorDb()
    await learn(StubbedEmbeddingWorkflow(definition("learn"), db), TEXT)
    count = len(db.rows)
    delete_workflow = StubbedEmbeddingWorkflow(definition("delete"), db)

    await delete_workflow.run(request(upload=("ids.txt", b"no-such-id\n")))

    assert len(db.rows) == count
    assert delete_workflow.schema_calls == 0


async def test_learn_removes_partial_rows_when_adapter_fails_midway() -> None:
    """学習が途中で失敗したら、登録済みの行を消して再試行で重複しないようにすること"""
    db = FakeVectorDb()

    class FailingStore(FakeStore):
        """2 件目の追加で失敗するストア。"""

        def add(self, embedding: Embedding) -> str:
            """1 件目は追加し、2 件目は失敗する。

            Parameters
            ----------
            embedding : Embedding
                追加するチャンク。

            Returns
            -------
            str
                行 ID。

            Raises
            ------
            RuntimeError
                2 件目のとき。
            """
            if len(self._db.rows) >= 1:
                raise RuntimeError("embedding api down")
            return super().add(embedding)

    class FailingWorkflow(StubbedEmbeddingWorkflow):
        """FailingStore を差し込むワークフロー。"""

        def _new_app(self, job_dir: Path, output_type: int) -> App:
            """失敗するストアを差し込んだ App を作る。

            Parameters
            ----------
            job_dir : Path
                ジョブのディレクトリ。
            output_type : int
                出力モード。

            Returns
            -------
            App
                アダプタ。
            """
            app = EmbeddingRunner._new_app(self, job_dir, output_type)
            app.embedding_controller = EmbeddingController(
                "",
                app.proxy_setting,
                app.access_credential,
                app.vector_db_config,
                app.image_explanation_mode,
                embedding_model=FakeModel(),
                vector_db_model=FailingStore(self.db),
            )
            return app

    workflow = FailingWorkflow(definition("learn"), db)
    with pytest.raises(WorkflowError, match="embedding api down"):
        await learn(workflow, TEXT, "10")

    assert db.rows == []


def test_parse_adapter_tsv_reads_paths_with_quotes_when_source_is_known() -> None:
    """入力ファイルのパスが分かっていれば、`"` を含むパスの行も読めること"""
    path = '/in/a"b.txt'
    text = f'"{path}"\t"本文\n"\t"p1"\t"f1"\n'
    assert parse_adapter_tsv(text)[0].path != path
    assert [c.part_id for c in parse_adapter_tsv(text, path)] == ["p1"]


def _pg_config(table: str) -> VectorDBConfig:
    """PostgreSQL のベクトルDB の設定を作る（テーブル名だけを変える）。

    Parameters
    ----------
    table : str
        VDB_TABLE_NAME。

    Returns
    -------
    VectorDBConfig
        ベクトルDB の設定。
    """
    app = App()
    app.set_property(PropertyIds.VDB_VENDOR, "1")
    app.set_property(PropertyIds.VDB_TABLE_NAME, table)
    return app.vector_db_config


def test_quote_table_adds_vector_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    """スキーマのないテーブル名には、アダプタと同じ VECTOR_DB_SCHEMA のスキーマを付けること"""
    monkeypatch.setenv("VECTOR_DB_SCHEMA", "vector")

    assert embedding_node._quote_table(_pg_config("docs_hr")) == "vector.docs_hr"
    assert embedding_node._quote_table(_pg_config("other.docs")) == "other.docs"


def test_quote_table_defaults_to_public(monkeypatch: pytest.MonkeyPatch) -> None:
    """VECTOR_DB_SCHEMA がなければ、移植元どおり public を付けること"""
    monkeypatch.delenv("VECTOR_DB_SCHEMA", raising=False)

    assert embedding_node._quote_table(_pg_config("docs")) == "public.docs"
