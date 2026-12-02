"""ノードと線で組んだワークフローの管理用 API（画面 `ui/` が使う）。

`main.py` で管理API専用の認証dependencyを適用する。servicerun API（server-local が
呼ぶ経路）とはパスと認証キーを分ける。ワークフローの保存先は DB だけ
（`WAHA_STUDIO_DATABASE_URL`）。

| API | 画面 |
|---|---|
| `/admin/workflows`（作成・取得・更新・削除・検証・試し実行） | ワークフローの切り替え・保存・試し実行 |
| `/admin/property-catalog` | サイドパネルの接続先・詳細設定の候補 |
| `/admin/service-ids`・`/admin/service-ids/resolve`・`/admin/executions` | サービス ID を調べる |
"""

from http import HTTPStatus
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Request, Response

from waha_emulator.servicerun.executions import ExecutionLog
from waha_emulator.workflows.catalog import property_catalog
from waha_emulator.workflows.flow_migration import migrate_to_v5, migrate_v3
from waha_emulator.workflows.service import (
    StudioConflictError,
    StudioNotFoundError,
    StudioRevisionConflictError,
    StudioRunError,
    StudioService,
    parse_run_inputs,
)
from waha_emulator.workflows.validation import GraphError

ADMIN_PATH = "/admin/workflows"
NOT_FOUND_MESSAGE = "ワークフローがありません"
REVISION_REQUIRED_MESSAGE = "revision は1以上の整数で指定してください"
REVISION_CONFLICT_CODE = "revision_conflict"
REVISION_CONFLICT_MESSAGE = "別の画面でワークフローが更新されました。編集内容を退避するか、最新を読み込んでください"

router = APIRouter(prefix=ADMIN_PATH)
# 候補は /admin/workflows の下ではないため、別のルーターにする
catalog_router = APIRouter(prefix="/admin")

# サービス ID の解決・最近の呼び出し（#635・#642）
service_router = APIRouter(prefix="/admin")
SERVICE_ID_REQUIRED_MESSAGE = "サービス ID を入れてください"

# 定義の形の検証は parse_flow に任せるため、本文は何でも受け取る
DefinitionBody = Annotated[Any, Body()]


def _service(request: Request) -> StudioService:
    """アプリの状態から、ワークフローの管理を取り出す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    StudioService
        ワークフローの管理。
    """
    service: StudioService = request.app.state.studio
    return service


def _bad_request(error: GraphError) -> HTTPException:
    """定義の不正を 400 にする。

    Parameters
    ----------
    error : GraphError
        定義の不正。

    Returns
    -------
    HTTPException
        400 の例外。
    """
    return HTTPException(HTTPStatus.BAD_REQUEST, str(error))


def _conflict(error: StudioConflictError) -> HTTPException:
    """id・サービス ID の重なりを 409 にする。

    Parameters
    ----------
    error : StudioConflictError
        重なりのエラー。

    Returns
    -------
    HTTPException
        409 の例外。
    """
    return HTTPException(HTTPStatus.CONFLICT, str(error))


def _not_found() -> HTTPException:
    """ワークフローがないことを 404 にする。

    Returns
    -------
    HTTPException
        404 の例外。
    """
    return HTTPException(HTTPStatus.NOT_FOUND, NOT_FOUND_MESSAGE)


@router.get("")
def list_workflows(request: Request) -> list[dict[str, Any]]:
    """ワークフローの一覧を返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    list[dict[str, Any]]
        ID・名前・サービス ID。
    """
    return _service(request).list_workflows()


@router.post("", status_code=HTTPStatus.CREATED)
def create_workflow(request: Request, body: DefinitionBody) -> dict[str, Any]:
    """ワークフローを作る。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    body : Any
        定義。

    Returns
    -------
    dict[str, Any]
        作った定義（秘密情報を伏せたもの）。

    Raises
    ------
    HTTPException
        定義が不正（400）、id・サービス ID が重なる（409）とき。
    """
    try:
        return _service(request).create(body)
    except GraphError as e:
        raise _bad_request(e) from e
    except StudioConflictError as e:
        raise _conflict(e) from e


@router.post("/validate")
def validate_workflow(request: Request, body: DefinitionBody) -> dict[str, bool]:
    """保存せずに、定義が正しいかを確かめる。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    body : Any
        定義。

    Returns
    -------
    dict[str, bool]
        正しければ `{"ok": true}`。

    Raises
    ------
    HTTPException
        定義が不正（400）、サービス ID が重なる（409）とき。
    """
    try:
        _service(request).validate(body)
    except GraphError as e:
        raise _bad_request(e) from e
    except StudioConflictError as e:
        raise _conflict(e) from e
    return {"ok": True}


@router.post("/migrate")
def migrate_workflow(
    body: DefinitionBody, target_version: Literal["4", "5"] = "4"
) -> dict[str, Any]:
    """旧版の定義を保存せずに指定版へ変換する。

    Parameters
    ----------
    body : Any
        版 3 または版 4 のワークフロー。
    target_version : Literal["4", "5"]
        移行先の版。

    Returns
    -------
    dict[str, Any]
        変換したワークフロー。

    Raises
    ------
    HTTPException
        定義が不正なとき。
    """
    if not isinstance(body, dict):
        raise HTTPException(
            HTTPStatus.BAD_REQUEST, "ワークフローの定義はオブジェクトにしてください"
        )
    revision = body.get("revision")
    definition = {key: value for key, value in body.items() if key != "revision"}
    try:
        migrated = (
            migrate_to_v5(definition)
            if target_version == "5"
            else migrate_v3(definition)
        )
        return {
            **migrated,
            **({"revision": revision} if type(revision) is int else {}),
        }
    except GraphError as e:
        raise _bad_request(e) from e


@router.get("/{graph_id}")
def get_workflow(request: Request, graph_id: str) -> dict[str, Any]:
    """ワークフローの定義を返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    graph_id : str
        ワークフローの ID。

    Returns
    -------
    dict[str, Any]
        定義（秘密情報を伏せたもの）。

    Raises
    ------
    HTTPException
        ワークフローがないとき（404）。
    """
    try:
        return _service(request).get(graph_id)
    except StudioNotFoundError as e:
        raise _not_found() from e


@router.put("/{graph_id}")
def update_workflow(
    request: Request, graph_id: str, body: DefinitionBody
) -> dict[str, Any]:
    """ワークフローを更新する。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    graph_id : str
        ワークフローの ID。
    body : Any
        定義。

    Returns
    -------
    dict[str, Any]
        更新した定義（秘密情報を伏せたもの）。

    Raises
    ------
    HTTPException
        ワークフローがない（404）、定義が不正（400）、サービス ID が重なる（409）とき。
    """
    revision = body.get("revision") if isinstance(body, dict) else None
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise HTTPException(HTTPStatus.BAD_REQUEST, REVISION_REQUIRED_MESSAGE)
    definition = {key: value for key, value in body.items() if key != "revision"}
    try:
        return _service(request).update(graph_id, definition, revision)
    except StudioNotFoundError as e:
        raise _not_found() from e
    except GraphError as e:
        raise _bad_request(e) from e
    except StudioConflictError as e:
        raise _conflict(e) from e
    except StudioRevisionConflictError as e:
        raise HTTPException(
            HTTPStatus.CONFLICT,
            {
                "code": REVISION_CONFLICT_CODE,
                "message": REVISION_CONFLICT_MESSAGE,
            },
        ) from e


@router.delete("/{graph_id}", status_code=HTTPStatus.NO_CONTENT)
def delete_workflow(request: Request, graph_id: str) -> Response:
    """ワークフローを消す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    graph_id : str
        ワークフローの ID。

    Returns
    -------
    Response
        本文のない 204。

    Raises
    ------
    HTTPException
        ワークフローがないとき（404）。
    """
    try:
        _service(request).delete(graph_id)
    except StudioNotFoundError as e:
        raise _not_found() from e
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.post("/{graph_id}/run")
async def run_workflow(
    request: Request, graph_id: str, body: DefinitionBody
) -> dict[str, Any]:
    """保存したワークフローを 1 回動かす（画面の試し実行）。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    graph_id : str
        ワークフローの ID。
    body : Any
        チャットは `{"question", "attachment", "history"}`（`attachment` は `filename`・
        `contentType`・base64 の `data`、`history` は `role`・`content` の配列）。
        学習は `file`（`attachment` と同じ形）・`splitLength`・`filepath`、同期は `start`・
        `end`、削除は `partIds`（文字列の配列）。サービス ID が末尾 `*` なら `suffix`。
        server-local から呼ばれたときと同じスロット・パラメータに渡す。

    Returns
    -------
    dict[str, Any]
        `output`（outputfile の中身。失敗は null）・`error`（ノードの失敗の理由）・
        `steps`（ノードごとの受け取ったもの・渡したもの）・`serviceId`。ノードの失敗も
        200 で返す。

    Raises
    ------
    HTTPException
        本文が不正・入力が足りない（400）、ワークフローがない（404）、時間切れ（504）。
    """
    try:
        inputs = parse_run_inputs(body)
        return await _service(request).run(graph_id, inputs)
    except StudioNotFoundError as e:
        raise _not_found() from e
    except StudioRunError as e:
        raise HTTPException(e.status, str(e)) from e


@catalog_router.get("/property-catalog")
def get_property_catalog() -> dict[str, Any]:
    """ノードに書けるプロパティ名・VENDOR・環境変数の候補を返す（画面の選択肢に使う）。

    Returns
    -------
    dict[str, Any]
        `generativeAi`・`retrieval`（プロパティ名）、`vendors`（VENDOR ごとの欄）、
        `envVars`（環境変数の名前。値は返さない）。
    """
    return property_catalog()


@service_router.get("/service-ids")
def list_service_ids(request: Request) -> dict[str, Any]:
    """登録のあるサービス ID を、書き方（完全一致・末尾 `*`・受け皿）ごとに返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    dict[str, Any]
        `services`（完全一致）・`templates`（末尾 `*`）・`catchAll`（受け皿。0 か 1 件）。
        どれも解決結果の形（ワークフロー・種類・モデル）。
    """
    return _service(request).service_id_entries()


@service_router.get("/service-ids/resolve")
def resolve_service_id(
    request: Request, service_id: Annotated[str, Query(alias="serviceId")] = ""
) -> dict[str, Any]:
    """サービス ID が呼ばれたら、どのワークフロー・どのモデルで動くかを返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    service_id : str
        サービス ID（クエリの `serviceId`）。前後の空白は除く。

    Returns
    -------
    dict[str, Any]
        解決結果（`source` は `exact`・`prefix`・`catch-all`・`unregistered`）。

    Raises
    ------
    HTTPException
        サービス ID が空のとき（400）。
    """
    value = service_id.strip()
    if not value:
        raise HTTPException(HTTPStatus.BAD_REQUEST, SERVICE_ID_REQUIRED_MESSAGE)
    return _service(request).explain(value).to_json()


@service_router.get("/executions")
def list_executions(request: Request) -> dict[str, Any]:
    """server-local から呼ばれた最近の実行を、新しい順に返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    dict[str, Any]
        `executions`（時刻・サービス ID・用途・使われた定義）。
    """
    log: ExecutionLog = request.app.state.execution_log
    return {"executions": log.recent()}
