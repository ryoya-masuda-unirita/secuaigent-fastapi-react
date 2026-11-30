# code-review 結果

対象: PR #676（`origin/develop...feature/issue-665`。67 ファイル。うち 24 は項目書の移動（中身の変更なし）、28 は削除）。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔵 提案 | `docs/issue-665/03_詳細設計.md` | 対応表の「削除コミットの親」が曖昧で、消したファイルを取り出す手順が分からない | 対応済み |
| 2 | 🟡 注意 | `e2e-spec/src/env.ts` | E2E の通し実行（compose・ブラウザ）はしておらず、移したパスでテスト本体まで動くかは見ていない | 対応しない |
| 3 | 🔵 提案 | `docs/issue-40-NAW-833/00_チケット内容.md` ほか | リンクチェックで既存のリンク切れが 5 件見つかった | 対応しない |

## 詳細

### 1. 対応表の削除コミットが曖昧（🔵 提案）→ 対応済み

削除コミット `047a3e64` のハッシュと、`git show 047a3e64^:<パス>` での取り出し方を書いた。マージは merge commit のため、ハッシュは develop でも変わらない。

### 2. E2E の通し実行をしていない（🟡 注意）→ 対応しない

項目書のパスを使うのは `SPEC_BOOK_DIR` を読む `src/reporter/catalog.ts` だけで、テスト本体は項目書を読まない。`loadCatalog()` を既定の場所で呼んで 20 カテゴリ・627 項目を読めること、`playwright test --list` で 21 ファイルが列挙され、レポーターが項目書に沿った集計を出すことを確かめた。これで移したパスの読み込みは網羅している。`08_動作確認.md` の未確認事項に書いた。

### 3. 既存のリンク切れ（🔵 提案）→ 対応しない

skill の書き方の例 2 件と、過去の Issue の記録 3 件（`docs/issue-40-NAW-833`・`docs/issue-509`）で、今回の変更とは無関係。過去の記録は書き直さない方針（#509）のため、このままにする。

## そのほか確かめたこと

- `REPO_ROOT` は `environment.ts`・`waha-env.ts` が使うため残した（不要コードにならない）
- e2e-spec の Docker のビルドコンテキスト（`server`・`client`）、`tsconfig.json` の `include`、eslint の対象に `spec-book/`（Markdown）は入らない
- `docs/github-projects-setup.md` の列名 `Review` は、`project_status_sync.sh` と `.github/workflows/project-status-sync.yml` の値と一致する
- `AGENTS.md` の書き方は `CLAUDE.md` の移植対応表と同じにした
