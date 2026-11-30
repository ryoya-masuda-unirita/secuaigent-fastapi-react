# code-review 結果

`/code-review medium`（`origin/develop...feature/issue-656`）の結果。消したもの（`request_embedding_api`・埋め込みの旧サービス 2 クラス・`RequestSchema.clear_*`・`from_vector_db`・`delete_file_unique_id`・`ingestion_tables`・`runtime_indexes`・`OUT_MODE_LEGACY_TSV`・schema.py の `_suffixed_name` と定数）は、waha-emulator・secuaigent-server-local を含めて参照がなく、import の取り残しもないことをレビューでも確認した。docstring を変えた 9 件のテストに assert がないことも確認した。今回の変更が入れた不具合の指摘はなかった。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `generative-ai-core/src/generative_ai_core/vector/target.py` | 長いテーブル名の先頭が同じだと、切り詰め後の索引名が重なり、2 つ目のテーブルの `CREATE INDEX IF NOT EXISTS` が何もしない（変更前からある挙動） | 対応しない |
| 2 | 🔵 提案 | `retrieval-adapter/src/retrieval_adapter/constants.py` | `OUT_MODE_LEGACY_TSV` を消すと、`from_out_mode` の `0` が名前のない数値になる。定数を残して `from_out_mode` で使うべき | 対応しない |
| 3 | 🔵 提案 | `generative-ai-core/src/generative_ai_core/vector/target.py` | `suffixed_identifier` が接尾辞の長さ（63 文字未満）を検査しない | 対応しない |
| 4 | 🔵 提案 | `generative-ai-core/tests/test_vector_pgvector.py` | PGroonga の索引名のテストが長さと接尾辞しか見ず、削る位置を確かめていない | 対応済み |

## 詳細

### 1. 切り詰め後の索引名の重なり（🟡 注意）→ 対応しない

変更前からある挙動で、移植元（`PgVectorPgroongaReadinessResources.contentIndexName`・`PgVectorSchemaInitializer`）も同じく先頭を残して切り詰める。索引名を変えると、既存の DB の索引名や readiness の確認（索引名で存在を確かめる）とずれるため、整理の Issue では変えない。必要なら移植元の対応と合わせて別 Issue で扱う。

### 2. 出力モード 0 の定数（🔵 提案）→ 対応しない

Issue の方針（「低」のうち、こちらで独自に足したものは消す）に従った。移植元の `RetrievalOutputFormat.fromOutMode` も `case 0`・`case 1` の数値で対応を書いており、`from_out_mode` は出力モードと形式の対応を定義する唯一の場所で、docstring に `0=LEGACY_TSV、1=RAG_CONTEXT_JSON_V1` と書いてある。

### 3. 接尾辞の長さの検査（🔵 提案）→ 対応しない

呼び出し元は 2 か所で、接尾辞はどちらもモジュールの定数（`_hnsw_idx`・`_pgroonga_content_idx`）。外から任意の接尾辞が入る経路はないため、検査は足さない。

### 4. PGroonga の索引名のテスト（🔵 提案）→ 対応済み

`test_pgroonga_index_name_is_truncated_to_identifier_limit` で、切り詰め後の名前が `テーブル名[:42] + "_pgroonga_content_idx"`（63 文字ちょうど）と一致することを確かめるようにした。HNSW の新しいテストと同じ確かめ方になる。`generative-ai-core` は 822 passed, 3 skipped のまま。
