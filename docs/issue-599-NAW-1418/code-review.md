# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `server/app/repositories/feedback_learning_operation_guard_repository.py` | 行ロックを PostgreSQL のときだけ付けるため、結合テスト（SQLite）では `FOR UPDATE` の SQL を実行していない | 対応しない（08 の未確認事項に記録） |
| 2 | 🟡 注意 | `server/app/services/index_service.py` | 失敗時の `rollback` で ORM のオブジェクトが期限切れになり、非同期では遅延読み込みできない | 対応済み |
| 3 | 🔵 提案 | `server/app/services/index_service.py` | 操作 ID 付きの経路では、学習先が無い・クレジット超過も 422（再試行できる）になり、従来経路の 404・429 と違う | 対応しない |
| 4 | 🔵 提案 | `server/app/routers/indexes.py` | 従来 API の `operationId` を、移植元と違ってガード付きの処理に流している | 対応しない（意図的な差分） |

## 詳細

### 1. 行ロックの SQL を結合テストで実行していない（🟡 注意）→ 対応しない

結合テストの DB が SQLite のため、`FOR UPDATE` を付けない分岐を通っている。SQLite は書き込みを DB 全体で直列にするため、テストの結果は変わらない。PostgreSQL でのマイグレーション適用と実行は 08 の未確認事項に残した。

### 2. rollback 後の ORM オブジェクトの期限切れ（🟡 注意）→ 対応済み

再試行の中で後片付けや失敗の記録のために `rollback` すると、`current_user` やフィードバックのオブジェクトが期限切れになる。実行に使うユーザー ID・フィードバック ID は実行前に値で取り出し、フィードバックの学習先は UPDATE 文で更新するようにした。後片付けの後に同じリクエストの中で再実行するテスト（503 の後の再試行・422 の後の再試行）が通ることで確かめた。

### 3. 操作 ID 付きの経路の応答コード（🔵 提案）→ 対応しない

移植元も、書き込み前の失敗は `AdditionalLearningOperationFailure(cleanupSafe=true)` に包んで 422 にしている。移植元に合わせる。

### 4. 従来 API の operationId（🔵 提案）→ 対応しない

移植元は操作ガードを作らずに `FileService.additionalLearning(operationId)` を呼ぶ。補償情報の保存で対象の行が無いため、完了できない。画面は操作 ID 付きの API だけを使う。こちらは同じガード付きの処理に流し、02_基本設計に意図的な差分として書いた。
