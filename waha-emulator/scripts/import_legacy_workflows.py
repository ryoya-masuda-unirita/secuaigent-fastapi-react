"""以前の設定ファイル（サービス ID → アダプタの設定の JSON）の定義を、版 3 のワークフローにして DB に入れる（#653）。

一度きりの取り込み用。エミュレーターは設定ファイルを読まなくなったため、手元に残った
`workflows.json` などを、エディターで組んだのと同じワークフローに変換して、管理用 API
（`POST /admin/workflows`）で保存する。保存の検証（接続のプロパティ・平文の秘密・サービス ID の
重なり）は、エミュレーターがいつもどおり行う。

| 設定ファイル | 版 3 のワークフロー |
|---|---|
| `default` | ID `default`・サービス ID `*`（受け皿。登録のないチャットを受ける） |
| `services` のチャット（outputType 0） | 開始 → 生成AI（会話履歴・添付ファイルを渡す）→ 終了 |
| `services` の RAG（outputType 1 と `retrieval`） | 開始 → 検索 → 生成AI（会話履歴を渡す）→ 終了 |
| `services` の埋め込み（`adapter: embedding`） | 開始 → 埋め込み（`operation` そのまま）→ 終了 |
| キーが `*` で終わるひな形（`kb-learn-*` など） | サービス ID も `kb-learn-*` のまま（`{name}` は接続の値に残る） |

版 3 で表せないもの（outputType 2 の本文だけの出力、固定の `ragContextJson`）と、置き換え先の
ない平文の秘密は、理由を出して飛ばす。

使い方（エミュレーターを起動しておく）::

    cd waha-emulator
    WAHA_ADMIN_AUTH_KEY=... uv run python scripts/import_legacy_workflows.py ../onprem/config/workflows.json
    uv run python scripts/import_legacy_workflows.py ../onprem/config/workflows.json --dry-run
    uv run python scripts/import_legacy_workflows.py workflows.json --out ./converted
    uv run python scripts/import_legacy_workflows.py ../onprem/workflows/bedrock   # 版 3 の JSON の置き場

ディレクトリを渡すと、中の `*.json`（版 3 のワークフロー）をそのまま保存する。
"""

import argparse
import itertools
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FLOW_VERSION = 3
DEFAULT_URL = "http://127.0.0.1:18091"
WORKFLOWS_PATH = "/admin/workflows"
ADMIN_AUTH_HEADER = "X-Waha-Admin-Key"
ADMIN_AUTH_KEY_ENV = "WAHA_ADMIN_AUTH_KEY"
REQUEST_TIMEOUT_SECONDS = 30
# onprem の compose が、エミュレーターに secuaigent-onprem-db のパスワードを渡している名前
DEFAULT_SECRET_ENV = {"VDB_PASSWORD": "SECUAIGENT_ONPREM_DB_PASSWORD"}
SECRET_NAME_SUFFIXES = ("API_KEY", "PASSWORD", "SECRET", "TOKEN")
ENV_REFERENCE_ONLY = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
ECHO_VENDOR = "echo"
WORKFLOW_ID_INVALID = re.compile(r"[^a-z0-9_-]+")
MAX_WORKFLOW_ID_LENGTH = 64
WILDCARD = "*"
TEMPLATE_ID_SUFFIX = "template"
CATCH_ALL_ID = "default"
CATCH_ALL_NAME = "既定（受け皿 *。登録のないチャット）"
OPERATION_LABELS = {"learn": "学習", "sync": "同期", "delete": "削除"}
ADAPTER_EMBEDDING = "embedding"
NORMAL_CHAT = 0
RAG = 1
PLAIN_ANSWER = 2
LEARN_ADD_OUTPUT_TYPE = 1
NODE_SPACING = 300
JSON_INDENT = 2
HTTP_CONFLICT = 409
EXIT_OK = 0
EXIT_FAILED = 1


@dataclass
class Conversion:
    """変換の結果。

    Attributes
    ----------
    workflows : list[dict[str, Any]]
        版 3 のワークフロー（保存の形）。
    skipped : list[tuple[str, str]]
        飛ばした定義（設定ファイルのキー、理由）。
    """

    workflows: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


class SkipError(ValueError):
    """版 3 で表せない定義（理由を出して飛ばす）。"""


def workflow_id(key: str, taken: set[str]) -> str:
    """設定ファイルのキーから、ワークフローの ID（英小文字・数字・-・_）を作る。

    Parameters
    ----------
    key : str
        `services` のキー（サービス ID か、`*` で終わるひな形）。
    taken : set[str]
        使った ID（重なれば番号を付ける）。

    Returns
    -------
    str
        ワークフローの ID。
    """
    base = key[: -len(WILDCARD)] + TEMPLATE_ID_SUFFIX if key.endswith(WILDCARD) else key
    base = WORKFLOW_ID_INVALID.sub("-", base.lower()).strip("-") or "workflow"
    base = base[:MAX_WORKFLOW_ID_LENGTH]
    candidate, number = base, 2
    while candidate in taken:
        suffix = f"-{number}"
        candidate = base[: MAX_WORKFLOW_ID_LENGTH - len(suffix)] + suffix
        number += 1
    taken.add(candidate)
    return candidate


def _is_secret(name: str) -> bool:
    """プロパティの名前が、秘密（API キー・パスワードなど）のものかを返す。

    Parameters
    ----------
    name : str
        プロパティの名前。

    Returns
    -------
    bool
        秘密なら True。
    """
    return name.upper().endswith(SECRET_NAME_SUFFIXES)


def convert_properties(
    raw: Any, secret_env: Mapping[str, str], where: str
) -> dict[str, str]:
    """接続のプロパティを写し、平文の秘密を `${環境変数}` の参照に置き換える。

    Parameters
    ----------
    raw : Any
        設定ファイルの `properties`。
    secret_env : Mapping[str, str]
        プロパティ名 → 置き換える環境変数の名前。
    where : str
        理由に出す場所。

    Returns
    -------
    dict[str, str]
        ノードの `config.properties`。

    Raises
    ------
    SkipError
        オブジェクトでない、または置き換え先のない平文の秘密があるとき。
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise SkipError(f"{where}: properties がオブジェクトではありません")
    is_echo = str(raw.get("VENDOR", "")).strip().lower() == ECHO_VENDOR
    properties: dict[str, str] = {}
    for name, value in raw.items():
        text = str(value)
        plaintext = (
            _is_secret(name)
            and text.strip()
            and ENV_REFERENCE_ONLY.fullmatch(text) is None
            and not (is_echo and name.upper() == "API_KEY")
        )
        if plaintext:
            env = secret_env.get(name)
            if env is None:
                raise SkipError(
                    f"{where}: {name} が平文です（DB には秘密を保存しません。"
                    f"--secret-env {name}=環境変数名 で置き換えてください）"
                )
            text = f"${{{env}}}"
        properties[name] = text
    return properties


def _node(
    node_id: str, node_type: str, name: str, index: int, config: dict[str, Any]
) -> dict[str, Any]:
    """版 3 のノードを作る（横に並べる）。

    Parameters
    ----------
    node_id : str
        ノード ID。
    node_type : str
        ノードの種類。
    name : str
        画面に出す名前。
    index : int
        左からの位置。
    config : dict[str, Any]
        ノードの設定。

    Returns
    -------
    dict[str, Any]
        ノード。
    """
    node: dict[str, Any] = {
        "id": node_id,
        "type": node_type,
        "name": name,
        "position": {"x": index * NODE_SPACING, "y": 0},
    }
    if config:
        node["config"] = config
    return node


def _chain(nodes: list[dict[str, Any]]) -> list[dict[str, str]]:
    """ノードを並べた順に、線でつなぐ。

    Parameters
    ----------
    nodes : list[dict[str, Any]]
        ノード。

    Returns
    -------
    list[dict[str, str]]
        線。
    """
    return [
        {"source": a["id"], "target": b["id"]} for a, b in itertools.pairwise(nodes)
    ]


def _graph_nodes(
    raw: dict[str, Any], secret_env: Mapping[str, str], where: str
) -> list[dict[str, Any]]:
    """1 つの定義から、版 3 のノード（開始から終了まで）を作る。

    Parameters
    ----------
    raw : dict[str, Any]
        設定ファイルの 1 つの定義。
    secret_env : Mapping[str, str]
        プロパティ名 → 置き換える環境変数の名前。
    where : str
        理由に出す場所。

    Returns
    -------
    list[dict[str, Any]]
        ノード（並べた順に線でつなぐ）。

    Raises
    ------
    SkipError
        版 3 で表せないとき。
    """
    start = _node("start", "start", "開始", 0, {})
    if raw.get("adapter") == ADAPTER_EMBEDDING:
        operation = raw.get("operation")
        config: dict[str, Any] = {
            "operation": operation,
            "properties": convert_properties(raw.get("properties"), secret_env, where),
        }
        if operation == "learn":
            add = raw.get("outputType") == LEARN_ADD_OUTPUT_TYPE
            config["registerMode"] = "add" if add else "new"
            if "defaultSplitLength" in raw:
                config["defaultSplitLength"] = raw["defaultSplitLength"]
        embed = _node("embed", "embedding", "埋め込み", 1, config)
        return [start, embed, _node("end", "end", "終了", 2, {})]
    output_type = raw.get("outputType", NORMAL_CHAT)
    if output_type == PLAIN_ANSWER:
        raise SkipError(f"{where}: outputType 2（本文だけの出力）は版 3 で表せません")
    if raw.get("ragContextJson") is not None:
        raise SkipError(f"{where}: 固定の ragContextJson は版 3 で表せません")
    llm_properties = convert_properties(raw.get("properties"), secret_env, where)
    if output_type == RAG:
        retrieval = raw.get("retrieval")
        if not isinstance(retrieval, dict):
            raise SkipError(f"{where}: outputType 1 に retrieval がありません")
        search = _node(
            "search",
            "retrieval",
            "検索",
            1,
            {
                "properties": convert_properties(
                    retrieval.get("properties"), secret_env, where
                )
            },
        )
        answer = _node(
            "answer",
            "llm",
            "回答",
            2,
            {"properties": llm_properties, "includeHistory": True},
        )
        return [start, search, answer, _node("end", "end", "終了", 3, {})]
    # 設定ファイルの定義は、会話履歴・添付ファイルをいつも生成AIアダプタに渡していた
    answer = _node(
        "answer",
        "llm",
        "回答",
        1,
        {
            "properties": llm_properties,
            "includeHistory": True,
            "includeAttachment": True,
        },
    )
    return [start, answer, _node("end", "end", "終了", 2, {})]


def _workflow_name(key: str, nodes: list[dict[str, Any]]) -> str:
    """画面に出すワークフローの名前を作る（種類とサービス ID。`examples/` と同じ付け方）。

    Parameters
    ----------
    key : str
        設定ファイルのキー（`default` かサービス ID）。
    nodes : list[dict[str, Any]]
        変換したノード。

    Returns
    -------
    str
        名前（例: `学習 kb-learn-*`）。
    """
    if key == "default":
        return CATCH_ALL_NAME
    types = {node["type"] for node in nodes}
    if "embedding" in types:
        operation = next(n for n in nodes if n["type"] == "embedding")["config"]
        return f"{OPERATION_LABELS[operation['operation']]} {key}"
    return f"{'RAG チャット' if 'retrieval' in types else 'チャット'} {key}"


def convert_config(
    data: Any, secret_env: Mapping[str, str] | None = None
) -> Conversion:
    """設定ファイルの JSON（読み込み済み）を、版 3 のワークフローにする。

    Parameters
    ----------
    data : Any
        設定ファイルの JSON（`default`・`services`）。
    secret_env : Mapping[str, str] | None
        プロパティ名 → 平文の秘密を置き換える環境変数の名前。None なら既定
        （`VDB_PASSWORD` → `SECUAIGENT_ONPREM_DB_PASSWORD`）。

    Returns
    -------
    Conversion
        版 3 のワークフローと、飛ばした定義。

    Raises
    ------
    TypeError
        設定ファイルの形でないとき。
    """
    if not isinstance(data, dict) or not isinstance(data.get("services", {}), dict):
        raise TypeError(
            "設定ファイル（default・services を持つオブジェクト）ではありません"
        )
    env = DEFAULT_SECRET_ENV if secret_env is None else secret_env
    entries: list[tuple[str, Any, list[str]]] = []
    if "default" in data:
        entries.append(("default", data["default"], [WILDCARD]))
    for key, raw in data.get("services", {}).items():
        entries.append((key, raw, [key]))
    result = Conversion()
    taken: set[str] = set()
    for key, raw, service_ids in entries:
        where = key
        try:
            if not isinstance(raw, dict):
                raise SkipError(f"{where}: 定義がオブジェクトではありません")
            if key == "default" and raw.get("adapter") == ADAPTER_EMBEDDING:
                raise SkipError(f"{where}: 受け皿（*）はチャットだけです")
            nodes = _graph_nodes(raw, env, where)
        except SkipError as e:
            result.skipped.append((key, str(e)))
            continue
        graph_id = CATCH_ALL_ID if key == "default" else workflow_id(key, taken)
        taken.add(graph_id)
        result.workflows.append(
            {
                "version": FLOW_VERSION,
                "id": graph_id,
                "name": _workflow_name(key, nodes),
                "serviceIds": service_ids,
                "nodes": nodes,
                "edges": _chain(nodes),
            }
        )
    return result


def load_definitions(path: Path, secret_env: Mapping[str, str]) -> Conversion:
    """設定ファイルを変換する。ディレクトリなら、中の版 3 の JSON をそのまま読む。

    Parameters
    ----------
    path : Path
        設定ファイル、または版 3 の JSON を置いたディレクトリ。
    secret_env : Mapping[str, str]
        プロパティ名 → 平文の秘密を置き換える環境変数の名前。

    Returns
    -------
    Conversion
        保存するワークフローと、飛ばした定義。

    Raises
    ------
    OSError
        読めないとき。
    ValueError
        JSON でないとき。
    TypeError
        設定ファイルの形でないとき。
    """
    if path.is_dir():
        result = Conversion()
        for file in sorted(path.glob("*.json")):
            data = json.loads(file.read_text(encoding="utf-8"))
            if (
                not isinstance(data, dict)
                or not isinstance(data.get("id"), str)
                or not isinstance(data.get("serviceIds"), list)
            ):
                result.skipped.append(
                    (
                        file.name,
                        "版 3 のワークフロー（id・serviceIds を持つ）ではありません",
                    )
                )
                continue
            result.workflows.append(data)
        return result
    return convert_config(json.loads(path.read_text(encoding="utf-8")), secret_env)


def post_workflow(base_url: str, workflow: Mapping[str, Any]) -> tuple[int, str]:
    """管理用 API でワークフローを保存する。

    Parameters
    ----------
    base_url : str
        エミュレーターの URL（例: `http://127.0.0.1:18091`）。
    workflow : Mapping[str, Any]
        版 3 のワークフロー。

    Returns
    -------
    tuple[int, str]
        HTTP の状態コードと、応答の本文（失敗のときは理由）。

    Raises
    ------
    ValueError
        `WAHA_ADMIN_AUTH_KEY` が未設定のとき。
    urllib.error.URLError
        エミュレーターにつながらないとき。
    """
    admin_key = os.environ.get(ADMIN_AUTH_KEY_ENV)
    if not admin_key:
        raise ValueError(f"{ADMIN_AUTH_KEY_ENV} を設定してください")
    request = urllib.request.Request(
        base_url.rstrip("/") + WORKFLOWS_PATH,
        data=json.dumps(workflow, ensure_ascii=False).encode("utf-8"),
        headers={
            "content-type": "application/json",
            ADMIN_AUTH_HEADER: admin_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(
            request, timeout=REQUEST_TIMEOUT_SECONDS
        ) as response:
            return int(response.status), response.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return int(e.code), e.read().decode("utf-8", errors="replace")


def _secret_env(values: Sequence[str]) -> dict[str, str]:
    """`--secret-env NAME=ENV` を、プロパティ名 → 環境変数の名前にする。

    Parameters
    ----------
    values : Sequence[str]
        コマンドラインの値。

    Returns
    -------
    dict[str, str]
        既定に、指定したものを重ねた対応。

    Raises
    ------
    SystemExit
        `NAME=ENV` の形でないとき。
    """
    mapping = dict(DEFAULT_SECRET_ENV)
    for value in values:
        name, sep, env = value.partition("=")
        if not sep or not name or not env:
            raise SystemExit(f"--secret-env は NAME=ENV の形にしてください: {value}")
        mapping[name] = env
    return mapping


def main(argv: Sequence[str] | None = None) -> int:
    """設定ファイルを変換して、エミュレーターに保存する。

    Parameters
    ----------
    argv : Sequence[str] | None
        コマンドラインの引数。None なら `sys.argv`。

    Returns
    -------
    int
        終了コード。飛ばした定義・すでにあるものだけなら 0、保存に失敗したものがあれば 1。
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "path", type=Path, help="設定ファイル、または版 3 の JSON の置き場"
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="エミュレーターの URL")
    parser.add_argument("--dry-run", action="store_true", help="変換の結果を出すだけ")
    parser.add_argument(
        "--out", type=Path, help="変換した版 3 の JSON を書くディレクトリ"
    )
    parser.add_argument(
        "--secret-env",
        action="append",
        default=[],
        metavar="NAME=ENV",
        help="平文の秘密のプロパティを ${ENV} に置き換える（既定 VDB_PASSWORD=SECUAIGENT_ONPREM_DB_PASSWORD）",
    )
    args = parser.parse_args(argv)
    conversion = load_definitions(args.path, _secret_env(args.secret_env))
    for key, reason in conversion.skipped:
        print(f"skip  {key}: {reason}")
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        for workflow in conversion.workflows:
            target = args.out / f"{workflow['id']}.json"
            target.write_text(
                json.dumps(workflow, ensure_ascii=False, indent=JSON_INDENT) + "\n",
                encoding="utf-8",
            )
            print(f"write {target}")
        return EXIT_OK
    failed = 0
    for workflow in conversion.workflows:
        label = f"{workflow['id']} {workflow['serviceIds']}"
        if args.dry_run:
            print(f"plan  {label}")
            continue
        try:
            status, body = post_workflow(args.url, workflow)
        except ValueError as e:
            print(f"error {e}")
            return EXIT_FAILED
        except urllib.error.URLError as e:
            print(f"error エミュレーター（{args.url}）につながりません: {e.reason}")
            return EXIT_FAILED
        if status < 300:
            print(f"saved {label}")
        elif status == HTTP_CONFLICT:
            print(f"exist {label}: {body}")
        else:
            failed += 1
            print(f"error {label}: HTTP {status} {body}")
    return EXIT_FAILED if failed else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
