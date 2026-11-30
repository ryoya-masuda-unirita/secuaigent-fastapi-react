"""ノードと線で組んだワークフローの管理用 API。

検証用の道具のため、認証は持たない。ワークフローの管理（`router`・`catalog_router`）は、
保存先（`WAHA_STUDIO_DIR` か `WAHA_STUDIO_DATABASE_URL`）を設定したときだけ載せる。
サービス ID の解決・最近の呼び出し（`service_router`）は読むだけで、いつも載せる。
servicerun API（server-local が呼ぶ経路）とは別のパスに置く。
"""

from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query, Request, Response

from waha_emulator.studio.catalog import property_catalog
from waha_emulator.studio.service import (
    StudioConflictError,
    StudioNotFoundError,
    StudioRunError,
    StudioService,
    parse_run_attachment,
    parse_run_history,
)
from waha_emulator.studio.validation import GraphError
from waha_emulator.workflows.registry import WorkflowRegistry
from waha_emulator.workflows.resolution import ExecutionLog

ADMIN_PATH = "/admin/workflows"
NOT_FOUND_MESSAGE = "ワークフローがありません"

router = APIRouter(prefix=ADMIN_PATH)
# 候補は /admin/workflows の下ではないため、別のルーターにする
catalog_router = APIRouter(prefix="/admin")

# サービス ID の解決・最近の呼び出し（#635・#642）。読むだけで、保存先がなくても載せる
service_router = APIRouter(prefix="/admin")
SERVICE_ID_REQUIRED_MESSAGE = "サービス ID を入れてください"

# 定義の形の検証は parse_graph に任せるため、本文は何でも受け取る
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
    try:
        return _service(request).update(graph_id, body)
    except StudioNotFoundError as e:
        raise _not_found() from e
    except GraphError as e:
        raise _bad_request(e) from e
    except StudioConflictError as e:
        raise _conflict(e) from e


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
    """保存したワークフローを、質問 1 つで 1 回動かす（画面の試し実行）。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    graph_id : str
        ワークフローの ID。
    body : Any
        `{"question": "...", "attachment": {...}, "history": [...]}`。`attachment`
        （`filename`・`contentType`・base64 の `data`）と `history`（`role`・`content`
        の配列）は省略できる。server-local から呼ばれたときと同じスロットに渡す。

    Returns
    -------
    dict[str, Any]
        `output`（outputfile の中身。失敗は null）・`error`（ノードの失敗の理由）・
        `steps`（ノードごとの受け取ったもの・渡したもの）。ノードの失敗も 200 で返す。

    Raises
    ------
    HTTPException
        本文が不正・質問が空か長い・添付ファイルか会話履歴が不正（400）、ワークフローがない（404）、時間切れ（504）。
    """
    question = body.get("question") if isinstance(body, dict) else None
    if not isinstance(question, str):
        raise HTTPException(HTTPStatus.BAD_REQUEST, "question（文字列）が必要です")
    try:
        attachment = parse_run_attachment(body.get("attachment"))
        history = parse_run_history(body.get("history"))
        return await _service(request).run(graph_id, question, attachment, history)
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


def _registry(request: Request) -> WorkflowRegistry:
    """アプリの状態から、サービス ID → ワークフローの対応を取り出す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    WorkflowRegistry
        サービス ID → ワークフロー。
    """
    registry: WorkflowRegistry = request.app.state.workflow_registry
    return registry


@service_router.get("/service-ids")
def list_service_ids(request: Request) -> dict[str, Any]:
    """登録のあるサービス ID・ひな形・既定の、使われる定義とモデルを返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。

    Returns
    -------
    dict[str, Any]
        `services`（サービス ID ごとの解決結果。サービス ID の順）、
        `templates`（ひな形の前の部分・定義のある場所・モデル）、`default`（既定の解決結果）。
    """
    registry = _registry(request)
    templates = [
        {
            "prefix": prefix,
            "origin": info.origin if info else None,
            "models": [m.to_json() for m in info.models] if info else [],
        }
        for prefix, info in registry.template_entries()
    ]
    return {
        "services": [entry.to_json() for entry in registry.entries()],
        "templates": templates,
        "default": registry.default_resolution().to_json(),
    }


@service_router.get("/service-ids/resolve")
def resolve_service_id(
    request: Request, service_id: Annotated[str, Query(alias="serviceId")] = ""
) -> dict[str, Any]:
    """サービス ID がチャットで呼ばれたら、どの定義・どのモデルで動くかを返す。

    Parameters
    ----------
    request : Request
        FastAPI のリクエスト。
    service_id : str
        サービス ID（クエリの `serviceId`）。前後の空白は除く。

    Returns
    -------
    dict[str, Any]
        解決結果（`source` は `editor`・`config`・`config-template`・`default`）。

    Raises
    ------
    HTTPException
        サービス ID が空のとき（400）。
    """
    value = service_id.strip()
    if not value:
        raise HTTPException(HTTPStatus.BAD_REQUEST, SERVICE_ID_REQUIRED_MESSAGE)
    return _registry(request).explain(value).to_json()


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
