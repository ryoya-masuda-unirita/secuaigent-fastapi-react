# code-review 結果

PR #679 の差分（`origin/develop...feature/issue-664`）をセルフレビューした。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔴 致命的 | `e2e-explorer/src/shared-registry.ts` | ロックを外すとき、ロックの名前のまま `rm` すると、空になった瞬間に別の取り手が付け替えでロックを取れる。`ENOTEMPTY` で落ち、タイミングによっては排他が崩れる。CI に足すテストが不安定になる | 対応済み |
| 2 | 🟡 注意 | `e2e-explorer/tests/shared-registry.test.ts` | 「持ち主が外す」を `rm` で模しており、1 と同じ競合をテスト自身が起こす | 対応済み |
| 3 | 🟡 注意 | `e2e-explorer/src/config.ts` | `placeholderMarkers` を消すと、古い設定ファイルが読めなくなるか | 対応不要 |
| 4 | 🟡 注意 | 両モジュールの compose | 改名後、旧名の環境（`naw-e2e-*`）は新しい名前の `env:down` では消えない | README に記載 |
| 5 | 🔵 提案 | `e2e-explorer/docker/compose.yml`・`e2e-spec/docker/compose.yml`・`e2e-spec/src/environment.ts` | コメントの「開発環境（`secuaigent-*`）」が、改名後の e2e 自身（`secuaigent-e2e-*`）も含んで読める | 対応済み |
| 6 | 🔵 提案 | ルートの `CLAUDE.md` | `naw-e2e-explorer` の記述が 1 か所残る | 対応しない（人が直す） |

## 詳細

### 1. ロックの外し方の競合（🔴 致命的）→ 対応済み

POSIX の `rename` は、付け替え先が空のディレクトリなら成功する。`rm(lockDir, { recursive: true })` は中の `owner` を消してからディレクトリを消すため、その間ロックは空になり、待っている取り手の `rename(candidate, lockDir)` が成功する。元の持ち主の `rmdir` は `ENOTEMPTY` で落ち、タイミングによっては後から取った人の `owner` を消してしまう。`--repeat-each 30` で 30 回中 5 回落ちた。

`unlock` で、まず `<lock>.release-<token>` に付け替え（アトミック。付け替えの後はロックの名前が空いている）、それから消すようにした。付け替えが `ENOENT` なら、古いとみなされて壊されたので何もしない。修正後、1000 回繰り返して全件通った（`08_動作確認.md`）。

### 2. テストの「持ち主が外す」の模倣（🟡 注意）→ 対応済み

`waits for a fresh lock instead of breaking it` は、持ち主が外す操作を `rm(lockDir)` で模していたため、1 を直した後も 1000 回中 6 回、同じ `ENOTEMPTY` で落ちた。`unlock` と同じく、付け替えてから消す形にした。

### 3. 古い設定ファイルの互換（🟡 注意）→ 対応不要

`loadConfig` は `JSON.parse` した値をそのまま使い、未知のキーを検証しない。`placeholderMarkers` が残った設定ファイルも読め、値は使われないだけ。古いレポートの `shard-report.json` に `placeholderStates` が残っていても、まとめ直しは読まないだけで壊れない。

### 4. 旧名の環境の片付け（🟡 注意）→ README に記載

データは使い捨て（tmpfs・`down -v`）で、失うものはない。両方の README に `docker compose -p naw-e2e-* down -v --remove-orphans` と旧イメージの `docker image rm` を書いた。他のエージェントが `E2E_SPEC_PROJECT` で付けた別名の環境は、名前を呼び出し側が渡すため既定の変更で壊れず、片付けのコマンドも巻き込まない。`secuaigent-` の接頭辞でコンテナを絞り込むスクリプトがないことも検索で確かめた。

### 5. コメントの紛らわしさ（🔵 提案）→ 対応済み

「ルートの docker-compose.yml の `secuaigent-postgres` など」と具体名にした。

### 6. ルートの `CLAUDE.md`（🔵 提案）→ 対応しない

Claude 向けの設定ファイルで、エージェントからの依頼では変えない決まりのため、このエージェントでは変えていない。136 行目の `naw-e2e-explorer` を `secuaigent-e2e-explorer` に直すよう、PR と報告に書いた。
