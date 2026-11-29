# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔴 致命的 | `README.md` | 作り直し手順の `docker compose -p naw-onprem down -v` では、ファイルから消えた `vector-db` のコンテナが孤立して残り、15432 を掴んだまま新しい DB が起動できない | 対応済み |
| 2 | 🟡 注意 | `generative-ai-core/.../vector/schema.py` | `VECTOR_DB_SCHEMA` のスキーマが DB に無いと、最初のテーブル作成で失敗する（初期化 SQL を流していない DB） | 対応済み |
| 3 | 🟡 注意 | `onprem/docker-compose.yml` | compose のエミュレーターだけ `vector`、ホストで起動したエミュレーターは `public` を見るため、同じ DB でデータが分かれる | 対応済み（手順に明記） |
| 4 | 🔵 提案 | `generative-ai-core/tests/test_retrieval_real_postgres.py` | 実 DB テストが `public` 固定でテーブルを作り、`VECTOR_DB_SCHEMA` を設定した環境で失敗する | 対応済み |
| 5 | 🔵 提案 | `onprem/docker-compose.yml` | 固定の `container_name` で、別のプロジェクト名での並行起動ができない | 対応しない |
| 6 | 🔵 提案 | `docs/local-dev.md`・`secuaigent-infra/README.md` | 古いコンテナ名・ディレクトリ名が残っている | 対応済み |

## 詳細

### 1. 作り直し手順で古いオンプレの DB が残る（🔴 致命的）→ 対応済み

手順どおりに進めると新しい compose が起動できないため、致命的とした。`--remove-orphans` を付け、`naw-onprem_vector-db-data` は `down -v` で消えないことを README に書いた。動作確認でも `--remove-orphans` 付きで止めている。

### 2. スキーマが無いと学習が失敗する（🟡 注意）→ 対応済み

`PgVectorSchemaInitializer.initialize` で、スキーマが `public` 以外なら `CREATE SCHEMA IF NOT EXISTS` をテーブルの前に流すようにした。`public` では流さない（移植元と同じ SQL のまま）。テスト `test_schema_initializer_does_not_create_public_schema`・`test_schema_initializer_creates_configured_schema_before_table` を追加。

### 3. ホスト起動のエミュレーターとスキーマが分かれる（🟡 注意）→ 対応済み（手順に明記）

既定を `public`（移植元どおり）に保つ方針は変えない。waha-emulator の README のホスト起動の手順に、onprem の DB を使うときは `VECTOR_DB_SCHEMA=vector` を付けることを書いた。e2e-spec は専用の DB でテーブルを修飾なしで照会しているため、既定の `public` のままにしている。

### 4. 実 DB テストの public 固定（🔵 提案）→ 対応済み

`qualified_table_name(TABLE)` でテーブルを作り・入れるようにした。

### 5. 固定の container_name（🔵 提案）→ 対応しない

Issue の表で「オンプレの DB（サービス・コンテナ）を `secuaigent-onprem-db`」と指定されており、`docker exec secuaigent-onprem-db ...` のように名前で操作できることが目的のため。並行起動は今の運用にない。

### 6. 古い名前の残り（🔵 提案）→ 対応済み

`docs/local-dev.md` のコンテナ名を `secuaigent-postgres`、`secuaigent-infra/README.md` のパスを `onprem/secuaigent-onprem-db` にした（Terraform の名前は変えていない）。
