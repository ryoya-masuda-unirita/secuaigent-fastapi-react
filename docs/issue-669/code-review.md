# code-review 結果

`/code-review medium` を `origin/develop...HEAD`（`server/tests`・`secuaigent-server-local/tests`）に対して実行した。テストが壊れる不具合の指摘はなかった（🔴 なし）。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `server/tests/integration/conftest.py` | `override_file_storage` の後片付けが `del` のため、`override_get_session` の `clear()` が先に走ると KeyError になる（既存の問題。共通の conftest に移したことで使えるテストが増える） | 対応済み |
| 2 | 🔵 提案 | `server/tests/integration/test_file_vectorization_api.py` | fixture の import を消した後も、ファイル全体の `# ruff: noqa: F401, F811` とその説明のコメントが残っている | 対応済み |
| 3 | 🔵 提案 | `server/tests/integration/factories.py` | `exceed_credit_quota` が `ValueError` を送出するのに `Raises` の節がない | 対応済み |
| 4 | 🔵 提案 | `server/tests/integration/conftest.py` | 新しく足した共通の fixture の docstring に `Parameters`・`Returns` の節がない | 対応済み |
| 5 | 🔵 提案 | `server/tests/integration/factories.py` | 削除した `test_users.py` の `_create_active_subscription` にあった「開始日を UTC の日付で作る理由」のコメントが失われた | 対応済み |
| 6 | 🔵 提案 | `server/tests/integration/test_migration_issue307.py` | fixture ではない補助関数の引数まで `sqlite_connection` に改名され、fixture の注入のように読める | 対応済み |

## 詳細

### 1. `override_file_storage` の後片付け（🟡 注意）→ 対応済み

`del app.dependency_overrides[get_file_storage]` を `app.dependency_overrides.pop(get_file_storage, None)` に変えた。`override_get_redis_client` と同じ書き方で、他の fixture が先に `clear()` していても失敗しない。理由をコメントで残した。

### 2. 残った noqa とコメント（🔵 提案）→ 対応済み

`test_file_vectorization_api.py` の先頭の `# ruff: noqa: F401, F811` と「他の結合テストのフィクスチャを、引数の名前で使い回す」のコメントを削除した。fixture は conftest から引数の名前で解決される。

### 3. `Raises` の節（🔵 提案）→ 対応済み

`exceed_credit_quota` の docstring に `Raises`（上限のないプランを渡したときの `ValueError`）を足した。

### 4. 共通の fixture の docstring（🔵 提案）→ 対応済み

integration の conftest に足した `admin_user`・`member_user`・`admin_headers`・`member_headers`・ファイル API の fixture・`sqlite_connection` に、NumPy 形式の `Parameters`・`Returns`（`sqlite_connection` は `Yields`）を足した。

### 5. UTC の理由のコメント（🔵 提案）→ 対応済み

`create_active_subscription` の docstring に、請求期間を UTC の日付で判定するため開始日も UTC で作る理由を戻した。

### 6. 307 の補助関数の引数名（🔵 提案）→ 対応済み

`test_migration_issue307.py` の改名を戻し、433・442 と同じく、`sqlite_connection` を受けて返す `connection` fixture をファイルに置いた。補助関数とテストは元どおり `connection` を使う。

## 修正後の確認

- server `uv run pytest -q`: 1703 passed, 44 warnings
- server `uv run mypy app tests`: Success: no issues found in 268 source files
- server `ruff check`・`ruff format --check`: 成功
