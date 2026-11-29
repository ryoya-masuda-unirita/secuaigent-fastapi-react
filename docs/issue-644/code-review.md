# code-review 結果

`/code-review medium 647` の結果。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔴 致命的 | `waha-emulator/waha_emulator/studio/service.py` | エディターで消したワークフローが、保存先ディレクトリに JSON が残っていると、再起動時に取り込み直されて復活する | 対応済み |
| 2 | 🟡 注意 | `waha-emulator/waha_emulator/studio/service.py` | 以前に保存した RAG のワークフロー（`VDB_PASSWORD` が平文）は取り込みで読み飛ばされ、警告ログしか残らない | 対応済み（手順書） |
| 3 | 🟡 注意 | `onprem/docker-compose.yml` | onprem の既定では、検索ノードの `VDB_PASSWORD` を `${…}` で書いても参照先の環境変数がなく、検索ノード付きのワークフローを保存できない | 対応済み |
| 4 | 🟡 注意 | `waha-emulator/waha_emulator/studio/db_store.py` | `psycopg.connect` に接続の時間切れがなく、DB が応答しないとロックを持ったまま長く止まり、同じロックを待つ非同期の試し実行がイベントループを止める | 対応済み（一部） |
| 5 | 🔵 提案 | `waha-emulator/waha_emulator/studio/db_store.py` | id の主キー違反（同じ id の作成の競合）も「サービス ID の重なり」と表示される | 対応済み |
| 6 | 🟡 注意 | `waha-emulator/waha_emulator/studio/service.py` | 取り込みで DB に入らない値（jsonb に入らない NUL など）があると例外が抜け、エミュレーターが起動しなくなる | 対応済み |
| 7 | 🔵 提案 | `waha-emulator/waha_emulator/studio/service.py` | 空・null の秘密の値も平文とみなして 400 にする | 対応済み |
| 8 | 🔵 提案 | `waha-emulator/waha_emulator/config.py` | `pg_` で始まるスキーマ名は設定の検証を通るが、PostgreSQL が予約しているため起動時に DB のエラーになる | 対応済み |

## 詳細

### 1. 消したワークフローの復活（🔴 致命的）→ 対応済み

保存場所に `known(graph_id)`（今あるか、変更履歴に残っているか）を足し、取り込みは `exists` ではなく `known` で判定するようにした。DB は `workflows` と `workflow_history` の両方を見る（ファイル保存は `exists` と同じ）。単体テスト `test_import_files_does_not_restore_deleted_workflow`・実 DB テスト `test_known_includes_deleted_workflow` を追加。onprem でも、消した db-check の JSON を置いて作り直し、`Workflow import skipped (already saved or deleted): id=db-check` で取り込まれないことを確かめた。

### 2. 平文を含む既存ファイルの読み飛ばし（🟡 注意）→ 対応済み（手順書）

平文の秘密を DB に入れない方針（Issue の決定事項）と、1 つのファイルのせいで起動できなくしない方針（fable に相談して決めた）から、読み飛ばす動きは変えない。onprem の README に、検索ノードの `VDB_PASSWORD` が対象になること、`docker compose logs waha-emulator | grep 'import skipped'` で読み飛ばしを確かめること、`${…}` に直して再起動すれば取り込めることを書いた。

### 3. onprem で検索ノードを保存できない（🟡 注意）→ 対応済み

compose でエミュレーターに `SECUAIGENT_ONPREM_DB_PASSWORD`（既定 `secuaigent_onprem_password`）を渡し、README に `VDB_PASSWORD` を `${SECUAIGENT_ONPREM_DB_PASSWORD}` と書くことを追記した。onprem で、この参照を使った検索ノード付きの定義の検証が 200 になることを確かめた。画面の新規ノードの既定値（`db.invalid` などのプレースホルダー）は、どのみち書き換えが必要なため変えない（画面の変更はスコープ外）。

### 4. DB が応答しないときの停止（🟡 注意）→ 対応済み（一部）

`psycopg.connect` に `connect_timeout=5`（`CONNECT_TIMEOUT_SECONDS`）を付け、止まる時間を区切った。非同期の試し実行（`run`）がスレッドのロックを取る作りは以前からのもの（ロックの中は辞書を 1 回読むだけ）で、時間切れを付けたことで長く止まらなくなるため、作りは変えない。

### 5. id の主キー違反の表示（🔵 提案）→ 対応済み

`UniqueViolation` の制約名が `workflows_pkey` なら「id「…」は、すでにあります」にした（409 のまま）。

### 6. 取り込みで DB に入らない値（🟡 注意）→ 対応済み

`DbGraphStore.write` で `psycopg.DataError` を `StoreDataError`（`ValueError` の子）にし、取り込みでは `ValueError` を読み飛ばすようにした。接続できないなどの DB の障害（`OperationalError`）はそのまま起動を失敗させる。テスト `test_import_files_skips_value_the_store_rejects`・`test_value_rejected_by_jsonb_raises_store_data_error` を追加。

### 7. 空の秘密の値（🔵 提案）→ 対応済み

`find_plaintext_secrets` で、空文字・null の値を対象外にした。テスト `test_db_store_allows_empty_secret_value` を追加。

### 8. `pg_` のスキーマ名（🔵 提案）→ 対応済み

`validate_studio_db_schema` で `pg_` で始まる名前を弾くようにした。`test_studio_db_schema_rejects_unsafe_name` に追加。
