# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | ドキュメントを作成 | `docs/issue-668/00`〜`07` |
| 2 | 未使用のメソッドを削除し、`_TABLE` を SQL で使う | `server/app/repositories/*`・`server/app/core/pgvector_store.py`・`server/tests/unit/test_pgvector_store.py` |
| 3 | 不要なテスト設定を削除 | `server/tests/conftest.py`・`server/tests/unit/conftest.py`・`server/tests/integration/conftest.py`・`server/pyproject.toml`・`server/tests/**/test_*.py` |
| 4 | 動作確認を記録 | `docs/issue-668/06`・`08` |

## 各コミットメッセージ案

```text
#668 issue-668 ドキュメントを作成
    - docs/issue-668 の 00〜07 を作成
```

```text
#668 issue-668 server の使われていないメソッドを削除
    - AssistantRepository・IndexRepository の create・update を削除
    - MessageFeedbackRepository.find_by_ids_and_tenant_id を削除
    - PgVectorStoreClient.ensure_table を削除し、テストを add_rows 経由に書き換え
    - 操作ガードの SQL のテーブル名を _TABLE から取る
```

```text
#668 issue-668 不要なテスト設定を削除
    - integration の event_loop fixture、unit の未使用 jwt fixture を削除
    - sys.path.insert と E402 の除外を削除
    - asyncio_mode = "auto" で不要な @pytest.mark.asyncio を削除
```
