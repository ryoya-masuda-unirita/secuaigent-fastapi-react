# code-review 結果

PR #596 の差分を自己レビューした結果。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `server/app/repositories/file_repository.py` | 一覧のたびにテナントの有効な学習ファイル全件にウィンドウ関数をかける | 対応しない |
| 2 | 🟡 注意 | `server/app/repositories/message_feedback_repository.py` | 学習ファイルを持たず `message_feedbacks.index_id` だけを持つ古いデータは学習先なしになる | 対応しない |
| 3 | 🔵 提案 | `server/tests/integration/test_enum_sort_cast.py` | 件数取得の文にも `ORDER BY`（ウィンドウ関数）が入り、文の取り出し方が前提とずれた | 対応済み |
| 4 | 🔵 提案 | `server/app/repositories/file_repository.py` | PostgreSQL の実 DB では動かしていない | 対応しない（未確認事項として記録） |

🔴 致命的の指摘はない。

## 詳細

### 1. 学習ファイル全件へのウィンドウ関数（🟡 注意）→ 対応しない

移植元も `DISTINCT ON` でテナントの有効な学習ファイル全件から最新を選んでおり、同じ計算量。学習ファイルはフィードバック・ルームの件数程度で、`files` には `tenant_id` を含む索引もある。行ごとのクエリは発行しない（一覧 1 回につき副問い合わせ 1 つ）。

### 2. 古いデータの学習先（🟡 注意）→ 対応しない

移植元 NAW-1416 も `deriveIndexId`（フィードバック自身の値を優先する処理）を削除し、学習ファイルだけで判定するよう変えている。移植元と同じ挙動。

### 3. `test_enum_sort_cast.py` の前提（🔵 提案）→ 対応済み

件数取得の文（`SELECT count(`）を除外し、一覧本体の最後の `ORDER BY` 以降を取るようにした。並べ替え句に文字列キャストが入ることの検証内容は変えていない。

### 4. PostgreSQL での実行（🔵 提案）→ 対応しない

`row_number() OVER (PARTITION BY ... ORDER BY ...)` は標準 SQL で PostgreSQL でも使える。テスト DB は SQLite のため、`08_動作確認.md` の未確認事項に記録した。
