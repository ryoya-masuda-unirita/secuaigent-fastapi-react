# code-review 結果

PR #598 の差分（`git diff develop`）を移植元 `42bb5ec57` 時点の `FeedbackLearningFileController` / `Service` / `Repository` / Liquibase と突き合わせて自己レビューした。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `server/app/services/feedback_learning_file_service.py` | 移植元の `ON CONFLICT` を「読んでから書く」に置き換えたため、同じ参照の記録が同時に届くと主キー重複になりうる | 対応済み |
| 2 | 🟡 注意 | `server/app/services/feedback_learning_file_service.py` | 一覧でフォルダごとに可視性を確かめるため、フォルダの数だけ問い合わせが走る | 対応しない |
| 3 | 🔵 提案 | `server/alembic/versions/issue595_add_local_feedback_learning_files.py` | 移植元の RLS ポリシーを入れていない | 対応しない |
| 4 | 🔵 提案 | `server/app/routers/indexes.py` | `includeFile` の 200 応答を `JSONResponse` で返しているため、応答モデルの検証を通らない | 対応しない |

🔴 致命的な指摘はなかった。

## 詳細

### 1. 同時に届いた記録の主キー重複（🟡 注意）→ 対応済み

`record_local_file`・`mark_local_file_deleted` で `IntegrityError` が出たらロールバックし、読み直して同じ判定をやり直すようにした。2 回目は既存の行がある前提の判定になるため、移植元の upsert と同じ結果になる。

### 2. フォルダごとの可視性の確認（🟡 注意）→ 対応しない

1 つの対象に紐づく学習先フォルダは、学習先の変更をした回数ぶん程度で、多くても数件。移植元も同じくフォルダごとに `getIndexById` を呼んでいる。一覧の行ごとの N+1 ではないため、このままにする。

### 3. RLS ポリシー（🔵 提案）→ 対応しない

このリポジトリは、どのテーブルにも RLS ポリシーを作っておらず、テナントの絞り込みはアプリ側で行っている。新しいテーブルだけに入れると、接続時に `app.tenant_id` を設定していないため読み書きできなくなる。全テナントの絞り込みは問い合わせ側で行い、他テナントへ及ばないことは結合テストで確かめた。

### 4. `includeFile` の応答（🔵 提案）→ 対応しない

既定の 204 と、指定したときの 200 を 1 つのエンドポイントで出し分けるため、`JSONResponse` で返している。中身は `FeedbackLearningFileResponse` から作っており、OpenAPI にも `responses` で 200 の型を載せた。
