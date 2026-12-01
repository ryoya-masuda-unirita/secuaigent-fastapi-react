"""DB 保存の決まり（平文の秘密の拒否・一意制約の重なり）のテスト（#644・#652）。

実 DB は使わず、同じ形のメモリ上の保存場所（`tests/fake_store.py`）で代える。実 DB は
`test_studio_db_store.py`（WAHA_STUDIO_TEST_DATABASE_URL のときだけ）。
"""

import pytest

from tests.fake_store import MemoryStore
from tests.studio_support import RETRIEVAL_PROPERTIES, flow_data
from waha_emulator.workflows.db_store import ChangeAction
from waha_emulator.workflows.service import (
    MASK,
    StudioConflictError,
    StudioService,
    find_plaintext_secrets,
)
from waha_emulator.workflows.validation import GraphError

PLAINTEXT_KEY = "sk-plain-secret-value"
BEDROCK_PROPERTIES = {
    "VENDOR": "Bedrock",
    "URL": "https://bedrock.invalid/anthropic",
    "API_KEY": "${BEDROCK_API_KEY}",
    "MODEL_NAME": "anthropic.claude-haiku-4-5",
}
ENVIRON = {"BEDROCK_API_KEY": "key-from-env", "WAHA_TEST_VDB_PASSWORD": "password"}


def _db_service(store: MemoryStore | None = None) -> tuple[StudioService, MemoryStore]:
    """メモリ上の保存場所で、管理を作る。

    Parameters
    ----------
    store : MemoryStore | None
        保存場所。None なら空のものを作る。

    Returns
    -------
    tuple[StudioService, MemoryStore]
        管理と保存場所。
    """
    store = store or MemoryStore()
    return StudioService(store, environ=ENVIRON), store


def test_db_store_rejects_plaintext_secret_on_create_update_validate() -> None:
    """平文の API_KEY を作成・更新・検証のどれでも 400（GraphError）にし、値は示さないこと"""
    service, store = _db_service()
    plain = flow_data(
        "wf-1", properties={**BEDROCK_PROPERTIES, "API_KEY": PLAINTEXT_KEY}
    )

    for call in (service.create, service.validate):
        with pytest.raises(GraphError) as error:
            call(plain)
        assert "ノード「draft」の API_KEY" in str(error.value)
        assert PLAINTEXT_KEY not in str(error.value)
    assert store.data == {}

    service.create(flow_data("wf-1", properties=BEDROCK_PROPERTIES))
    with pytest.raises(GraphError, match="API_KEY"):
        service.update("wf-1", plain)
    assert (
        store.data["wf-1"]["nodes"][1]["config"]["properties"]["API_KEY"]
        == "${BEDROCK_API_KEY}"
    )


def test_db_store_accepts_env_reference_secret() -> None:
    """`${環境変数}` の参照だけの API_KEY は保存でき、そのまま保存場所に入り、作成の履歴が残ること"""
    service, store = _db_service()

    service.create(flow_data("polish", properties=BEDROCK_PROPERTIES))

    saved = store.data["polish"]["nodes"][1]["config"]["properties"]
    assert saved["API_KEY"] == "${BEDROCK_API_KEY}"
    assert store.history == [("polish", ChangeAction.CREATE)]


def test_isolated_retrieval_survives_reload_and_validates_when_connected() -> None:
    """仮置きの検索を保持し、接続時には環境変数を検証する。"""
    service, store = _db_service()
    data = flow_data("draft")
    retrieval = next(n for n in flow_data(retrieval=True)["nodes"] if n["id"] == "ret")
    retrieval["config"]["properties"]["VDB_PASSWORD"] = "${NOT_CONFIGURED}"
    data["nodes"].append(retrieval)

    service.create(data)
    reloaded, _ = _db_service(store)
    reloaded.load()
    assert any(node["id"] == "ret" for node in reloaded.get("draft")["nodes"])

    data["edges"][0] = {"source": "start", "target": "ret"}
    data["edges"].insert(1, {"source": "ret", "target": "draft"})
    with pytest.raises(GraphError, match="NOT_CONFIGURED"):
        reloaded.update("draft", data)


def test_db_store_records_update_and_delete_history() -> None:
    """更新・削除のたびに、変更履歴が残ること"""
    service, store = _db_service()
    service.create(flow_data("wf-1"))

    service.update("wf-1", flow_data("wf-1", service_ids=["renamed"]))
    service.delete("wf-1")

    assert store.history == [
        ("wf-1", ChangeAction.CREATE),
        ("wf-1", ChangeAction.UPDATE),
        ("wf-1", ChangeAction.DELETE),
    ]


def test_db_store_allows_echo_api_key_but_not_other_secrets() -> None:
    """Echo のノードの API_KEY（ダミー）は許すが、検索ノードの VDB_PASSWORD の平文は弾くこと"""
    service, _ = _db_service()
    with_password = flow_data("with-retrieval", retrieval=True)
    ret = next(n for n in with_password["nodes"] if n["id"] == "ret")
    ret["config"]["properties"]["VDB_PASSWORD"] = "password"

    service.create(flow_data("echo-only"))
    with pytest.raises(GraphError, match="ノード「ret」の VDB_PASSWORD"):
        service.create(with_password)


def test_db_store_keeps_masked_echo_key_on_update() -> None:
    """取得で伏せた Echo の API_KEY をそのまま送り返しても、更新できること"""
    service, store = _db_service()
    service.create(flow_data("wf-1"))
    fetched = service.get("wf-1")
    assert fetched["nodes"][1]["config"]["properties"]["API_KEY"] == MASK

    service.update("wf-1", fetched)

    assert store.data["wf-1"]["nodes"][1]["config"]["properties"]["API_KEY"] == "echo"


def test_db_store_conflict_from_unique_constraint_is_409() -> None:
    """保存場所の一意制約でサービス ID が弾かれたら StudioConflictError（409）になること"""
    # 読み込まずに入れておく（管理が知らない行。DB の一意制約だけが重なりに気づく）
    store = MemoryStore([flow_data("other", service_ids=["shared"])])
    service, _ = _db_service(store)

    with pytest.raises(StudioConflictError):
        service.create(flow_data("wf-1", service_ids=["shared"]))


def test_find_plaintext_secrets_lists_node_and_name() -> None:
    """平文の秘密を（ノード、名前）で返し、参照・Echo のキー・秘密でない名前は含めないこと"""
    data = flow_data("wf-1", retrieval=True)
    data["nodes"][1]["config"]["properties"]["VDB_PASSWORD"] = "${VDB_PASSWORD}"
    data["nodes"][2]["config"]["properties"]["CLIENT_SECRET"] = "plain"

    assert find_plaintext_secrets(data) == [("draft", "CLIENT_SECRET")]
    assert find_plaintext_secrets({"nodes": "broken"}) == []
    assert find_plaintext_secrets(RETRIEVAL_PROPERTIES) == []


def test_db_store_allows_empty_secret_value() -> None:
    """空の秘密の値（キーの要らないベンダー）は平文とみなさないこと"""
    data = flow_data("wf-1", properties={**BEDROCK_PROPERTIES, "API_KEY": ""})
    data["nodes"][1]["config"]["properties"]["TOKEN"] = None

    assert find_plaintext_secrets(data) == []
