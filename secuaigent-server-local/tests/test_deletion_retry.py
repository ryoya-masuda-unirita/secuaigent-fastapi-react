"""削除再試行の対象照合テスト。"""

from app.services.deletion_retry import DeletionRetryPolicy


def test_target_is_stable_for_part_order() -> None:
    """パートの取得順が違っても同じ対象になること"""
    policy = DeletionRetryPolicy("http://waha/", frozenset({"delete"}))
    first = policy.target_for("delete", "index", False, ["p2", "p1"])
    second = policy.target_for("delete", "index", False, ["p1", "p2"])
    assert first == second
    assert first is not None and len(first) == 64


def test_target_changes_with_delete_inputs() -> None:
    """削除対象を決める値が変われば照合値も変わること"""
    policy = DeletionRetryPolicy("http://waha/", frozenset({"delete", "other"}))
    base = policy.target_for("delete", "index", False, ["p1"])
    assert base != policy.target_for("other", "index", False, ["p1"])
    assert base != policy.target_for("delete", "other-index", False, ["p1"])
    assert base != policy.target_for("delete", "index", True, ["p1"])
    assert base != policy.target_for("delete", "index", False, ["p2"])


def test_unconfigured_service_is_not_retryable() -> None:
    """設定にないサービスは再試行対象を作らないこと"""
    policy = DeletionRetryPolicy("http://waha/", frozenset())
    assert policy.target_for("delete", "index", False, ["p1"]) is None
