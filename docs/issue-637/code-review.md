# code-review 結果

対象: PR #659（`feature/issue-637` → `develop`）。差分（`secuaigent-server-local/app/` の 3 ファイル・テスト・README・docs）を読んでセルフレビューした。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `secuaigent-server-local/app/services/message_content_service.py` | 同期 API で同時送信の競合が起きると、Waha! のジョブを実行したあとに 409 になる（生成した回答は保存されない） | 対応しない |
| 2 | 🔵 提案 | `secuaigent-server-local/app/services/message_content_service.py` | 409 の応答本文に理由（重複した messageId）が入らない | 対応しない |
| 3 | 🔵 提案 | `secuaigent-server-local/app/services/message_content_service.py` | 事前の確認をやめ、登録時の制約違反の捕捉だけにすれば処理を 1 つにできる | 対応しない |

🔴 致命的の指摘はない。

## 詳細

### 1. 同期 API の競合時に Waha! のジョブが無駄になる（🟡 注意）→ 対応しない

同期 API は、移植元どおり Waha! の回答を得てからレコードを登録する。事前の確認と登録の間に、同じ messageId の別リクエストが先に登録すると、ジョブを実行したあとに 409 になる。

- 起きるのは、同じ messageId のリクエストがほぼ同時に 2 つ届いたときだけ。通常の重複（既に登録済み）は事前の確認で止まり、Waha! を呼ばない
- 防ぐには、Waha! を待つ前に仮のレコードを登録する必要があり、移植元の処理の順序（ジョブのあとに保存）が変わる。同期 API は移植元でも非推奨のため、ここまではしない
- データの整合性は一意制約が守る（2 件目は登録されない）

### 2. 409 の本文に理由が入らない（🔵 提案）→ 対応しない

このサーバーの既存の 409（学習ファイルの二重操作）は、移植元の ResponseStatusException に合わせて Spring 既定の形（`timestamp`・`status`・`error`・`path`）で返している。これと揃えた。呼び出し側はステータス 409 で区別でき、理由はサーバーのログ（WARNING、messageId 付き）で分かる。

### 3. 事前の確認をやめて 1 つにまとめる（🔵 提案）→ 対応しない

制約違反の捕捉だけにすると、同期 API では重複していても毎回 Waha! のジョブが走る。結果を保存できないジョブを走らせないため、事前の確認は残す。制約違反の捕捉は、同時送信の競合のためだけに残している。
