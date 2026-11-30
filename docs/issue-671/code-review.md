# code-review 結果

`/code-review`（medium、`origin/develop...HEAD`）の結果。マージ前に直すべきバグ（🔴）はなかった。

確かめられた点:

- モデルに足した索引 7 件の名前・列・条件が、マイグレーション（012・018・020・021・issue595）と一致する
- `alembic/env.py` が読み込む `app/models` の外に表の定義はない。pgvector の `docs_*` の表は別のコンテナにあり、drop の対象にならない
- `uv lock --check` は server・secuaigent-server-local とも通る
- `naw-server-local`・`naw-server-fastapi` を参照している箇所はない
- `--build-arg TIKA_*` を渡している箇所はない
- CLAUDE.md に書いたファイル・関数・コマンドはすべて実在し、内容も実装と合っている

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意（既存） | `server/app/core/file_storage.py` | 学習データ・インデックスのファイルは `LocalFileStorage` に保存されるが、ECS には永続ボリュームも `FILE_STORAGE_ROOT` もないため、タスクを入れ替えると消える | docstring に事実を書き足した。挙動は直さない |
| 2 | 🟡 注意（既存） | `server/app/models/message.py` | `message_feedbacks.index_id` に、移植元にある `indexes.id` への外部キー（ON DELETE SET NULL）がない | 対応しない（コメントで差分として明記した） |
| 3 | 🔵 提案（既存） | `server/app/models/message.py` | `message_contents_created_at_idx`（`id`・`created_at`）は、主キーの `id` が先頭のため役に立たない | 対応しない |
| 4 | 🔵 提案 | `secuaigent-server-local/.env.example` | 既定値の節の見出しが「stream.* と同じ既定値」のままで、足した DATABASE_URL・WAHA_RESULT_* に合わない | 対応済み |

## 詳細

### 1. ローカル保存のファイルが ECS で永続しない（🟡 注意・既存）→ docstring に追記

`get_file_storage` は常に `LocalFileStorage(FILE_STORAGE_ROOT)` を返し、既定値は `./data/files`。`secuaigent-infra` を grep しても EFS・`FILE_STORAGE_ROOT` は見つからなかった。今回のコメントの修正で「S3 の実装はあるがユーザーインポートだけが使う」と書いたので、あわせて「ECS では永続ボリュームがなく、タスクを入れ替えると消える」と書き足した。保存先を S3 に替える、または永続ボリュームを付けるのは infra と実装の変更になり、#671（ドキュメント・コメントを実装に合わせる）の範囲を超える。別の Issue で扱うことを勧める。

### 2. `message_feedbacks.index_id` の外部キー（🟡 注意・既存）→ 対応しない

外部キーを付けるには、既存の孤立した値を消してから制約を足すマイグレーションが要り、スキーマを変えないという今回の方針から外れる。コメントには、移植元にある外部キーをこちらでは付けていないことを書いた。付けるなら別の Issue にする。

### 3. 役に立たない索引（🔵 提案・既存）→ 対応しない

マイグレーション 012 で作られ、DB に実在する。今回は、autogenerate で削除の差分が出ないよう、モデルを DB に合わせただけ。索引を消すならマイグレーションが要るため、ここでは扱わない。

### 4. `.env.example` の見出し（🔵 提案）→ 対応済み

見出しを「app/core/config.py の既定値。STREAM_* は移植元 application.yml の stream.* と同じ。WAHA_RESULT_* は移植元では定数」に直した（README の「`WAHA_RESULT_*` は移植元では定数」と同じ書き方）。
