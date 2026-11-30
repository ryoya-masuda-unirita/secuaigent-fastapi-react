# code-review 結果

`/code-review high`（差分が 2 万行を超え `gh pr diff` が使えないため、`origin/develop...HEAD` を対象にした）の結果と、自分で差分を読んで見つけたもの。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `waha-emulator/waha_emulator/studio/service.py` | servicerun の execute（イベントループ）が使う `resolve` が、DB の読み書きの間も持つロックを取るため、画面の保存で DB が遅いとチャットの呼び出しが止まる | 対応済み |
| 2 | 🟡 注意 | `waha-emulator/waha_emulator/studio/service.py`・`ui/src/editor/model.ts` | サービス ID が `["chat-*", "*"]` のワークフローは、画面が接尾辞の欄を出さず、サーバーは接尾辞を求めるため試し実行できない | 対応済み |
| 3 | 🟡 注意 | `waha-emulator/waha_emulator/studio/service.py` | `{name}` を使わない末尾 `*` のワークフローでも接尾辞を検証し、`assistant-gpt-4o` のようなハイフン入りが 400 になる | 対応済み |
| 4 | 🔵 提案 | `waha-emulator/waha_emulator/studio/service.py` | 試し実行のサービス ID（前の部分 ＋ 接尾辞）が、本番では前の部分がもっと長い別のワークフローに当たることがある | 対応しない |
| 5 | 🔵 提案 | `waha-emulator/examples/echo/echo-rag-search.json` | Echo の例の RAG が、同じ例の学習と別のホスト・テーブルを見ていて、学習した文書を検索できない | 対応済み |
| 6 | 🔵 提案 | `waha-emulator/scripts/import_workflow_config.py` | ディレクトリの中の版 3 でない JSON・エミュレーターにつながらないときに、スタックトレースで止まる | 対応済み |
| 7 | 🔵 提案 | `waha-emulator/waha_emulator/studio/service.py` | 起動時に読み飛ばしたワークフロー（不正な定義・環境変数がない）は一覧に出ないが、サービス ID は DB に残り、同じサービス ID で作ると 409 になる | 対応しない（既存） |
| 8 | 🔵 提案 | `waha-emulator/waha_emulator/studio/properties.py`・`flow.py` | 本番で使わない `ECHO_PROPERTIES`・`NODE_RETRIEVAL` が残っている | 対応済み |
| 9 | 🔵 提案 | `waha-emulator/README.md` | 最初の書き換えで「保存形式（版 3）」の節（ノードの表・例）が消え、埋め込みノード・`{name}`・試し実行の本文の説明が入っていなかった（自分で見つけた） | 対応済み |

## 詳細

### 1. execute がロックで止まる（🟡 注意）→ 対応済み

`StudioService` のロックを 2 つに分けた。作成・更新・削除・読み込みは `_lock` で直列にし（DB の読み書きの間も持つ）、メモリ上の対応表は `_maps_lock` で短い間だけ守る。`resolve`・`explain`・`service_id_entries`・`list_workflows`・`get`・試し実行の対応表の参照は `_maps_lock` だけを取る。対応表を変えるのは `_activate`・`_deactivate` だけで、そこも `_maps_lock` の中で入れ替える。

### 2. 受け皿も持つワークフローの試し実行（🟡 注意）→ 対応済み

`_run_target` で、接尾辞がなく受け皿（`*`）を持つワークフローは、受け皿として動かすようにした（画面の `needsSuffix` と同じ考え）。`test_run_uses_catch_all_without_suffix` を足した。

### 3. `{name}` を使わないときの接尾辞の検証（🟡 注意）→ 対応済み

接尾辞を検証するのは、`{name}` を使うワークフロー（接尾辞がテーブル名などに入る）だけにした（`resolve`・`explain`・試し実行）。README の説明も合わせた。`test_resolve_accepts_any_suffix_without_name` を足し、不正な接尾辞のテストは `{name}` を使う定義にした。

### 4. 試し実行と本番の当たり方の違い（🔵 提案）→ 対応しない

前の部分が重なる 2 つのワークフロー（`kb-*` と `kb-learn-*`）を作り、短いほうで長いほうに当たる接尾辞を入れたときだけ起きる。試し実行は「このワークフローを動かす」機能で、応答に `serviceId` を返しているため、利用者は呼んだことにしたサービス ID を確かめられる。どれが当たるかは「サービス ID を調べる」で確かめられる。

### 5. Echo の例の RAG（🔵 提案）→ 対応済み

`echo-rag-search` の `VDB_URL`・`VDB_TABLE_NAME` を、同じ例の学習と同じ `secuaigent-onprem-db:5432`・`docs` にした。

### 6. 取り込みのスクリプトの異常系（🔵 提案）→ 対応済み

ディレクトリの中の、`id`・`serviceIds` を持たない JSON は理由つきで飛ばす。エミュレーターにつながらないときは「につながりません」と出して終了コード 1 にする。テストを 2 件足した。

### 7. 読み飛ばしたワークフローが見えない（🔵 提案）→ 対応しない（既存）

#654 で入った挙動（読み込めなかった定義も `DELETE` で消せる。README に手順あり）で、この PR で変えていない。設定ファイルの代わりがなくなり、環境変数の不足で読み飛ばすことは増えうるため、ログ（`Workflow skipped`）に理由を出している。画面への表示は、必要になったら別 Issue にする。

### 8. 使わない定数（🔵 提案）→ 対応済み

`ECHO_PROPERTIES` はテストの `tests/studio_support.py` に移し、`flow.py` の `NODE_RETRIEVAL` を消した。

### 9. README の欠けた節（🔵 提案）→ 対応済み

develop の版から「保存形式（版 3）」の節を戻し、埋め込みノードの行・`{name}`・埋め込みのワークフローの形・試し実行の本文（学習・同期・削除・`suffix`・`serviceId`）を足した。develop との見出しの差が、意図した変更だけであることを確かめた。

## 確認

- `cd waha-emulator && uv run pytest -q` → 503 passed, 9 skipped。`ruff check`・`ruff format --check`・`mypy` が通った
- onprem の compose を作り直し、`onprem-chat`（受け皿）のチャットが答え、`kb-learn-HR` の解決が接尾辞の不正を返すことを確かめた
