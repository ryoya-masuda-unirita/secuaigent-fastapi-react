# code-review 結果

## 承認後の許可設定整理（PR #696）

`origin/develop` を基点に設定と文書の差分を確認。承認された許可設定と旧ディレクトリのみが削除され、他の許可と個人用設定は維持されている。JSON の構文と残存許可の比較を確認し、修正が必要な指摘はなかった。

独立レビューでも承認案との一致を確認した。`Bash(rtk git *)` は承認案どおり維持するため、`git reset *` の直接許可の削除だけで reset 系の実行が全面的に禁止されるとは判断できない。

対象: PR #680（`feature/issue-666`）の `origin/develop` との差分。`bash scripts/issue/prepare_code_review.sh issue-666` でレビュー対象を確かめ、`git diff origin/develop -M` を読んだ。PR の CI は全ジョブ成功（「Reviewへ移動」は `bash scripts/issue/project_status_sync.sh` で動き、`Refs #666` のため `No issue references found for status sync.` で正常終了）。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `scripts/issue/prepare_code_review.sh` | ローカルに `develop` があると、`origin/develop` より古くてもそちらで merge-base を取る。今回も `MERGE_BASE` がローカルの古い `develop`（`85405117`）になり、差分に他の PR の変更が混ざりうる | 対応しない（別 Issue を推奨） |
| 2 | 🟡 注意 | （運用） | この PR より前に切った未マージのブランチでは、`develop` を取り込むまで手順書が旧パスを指し、旧パスのスクリプトはもうない | 対応しない（PR 本文に注意として書いた） |
| 3 | 🔵 提案 | `client/.claude/CLAUDE.md`・`client/AGENTS.md` | 「ルート・ガード・サイドバーの前提」の「サイドバーから開くダイアログは仮ファイルになっている」も今と合わない可能性がある | 対応しない（指示された節の外。#662 が同じファイルを触る） |
| 4 | 🔵 提案 | `scripts/issue/README.md` | fine-grained PAT（Account permissions の Projects）でユーザー所有の Projects v2 を操作できるかは、secret を変えないため実際には試していない | 対応済み（代替としてスコープを絞った classic PAT の手順を書いた。08 の未確認事項に記載） |
| 5 | 🔵 提案 | `client/AGENTS.md` | `client/.claude/CLAUDE.md` から作ったコピーなので、また古くなりうる | 対応済み（冒頭に「片方を直したら、もう片方も同じように直す」と書いた） |

## 詳細

### 1. `prepare_code_review.sh` がローカルの古い `develop` を使う（🟡 注意）→ 対応しない

`git rev-parse --verify "$base_branch"` が通るとローカルのブランチを使い、`origin/<base>` を見ない。worktree や長く使っている作業ツリーではローカルの `develop` が古いことが多い。移動前から同じ挙動で、今回はスクリプトの挙動を変えない方針（01 の非機能要件）のため直していない。直すなら、`origin/<base>` があればそちらを優先する（`git fetch origin <base>` してから merge-base を取る）のがよい。別 Issue での対応を推奨する。

```bash
# 修正案（別 Issue）
if git rev-parse --verify "origin/$base_branch" >/dev/null 2>&1; then
  base_ref="origin/$base_branch"
elif git rev-parse --verify "$base_branch" >/dev/null 2>&1; then
  base_ref="$base_branch"
else
  echo "error: base branch not found locally or on origin: ${base_branch}" >&2
  exit 1
fi
```

### 2. 移動前に切ったブランチ（🟡 注意）→ 対応しない

CI は PR のマージコミットで動くため、`develop` と衝突しない PR は新しいパスで動く。手順書（SKILL.md）は各ブランチのファイルが読まれるので、古いブランチでは旧パスが書かれたままになる。`develop` を取り込めば直る。互換のための symlink や転送用のスクリプトを旧パスに残すと二重管理に戻るため置かない。

### 3. サイドバーのダイアログの記述（🔵 提案）→ 対応しない

`client/.claude/CLAUDE.md` の「ルート・ガード・サイドバーの前提」には、「サイドバーから開くダイアログは仮ファイルになっている」という #277 当時の記述が残っている。今回直すよう指示された「仮ファイルを置き換える」手順の節の外で、#662 が同じファイルを触っているため変えていない。`client/AGENTS.md` も CLAUDE.md に揃えたので同じ記述になっている。

### 4. fine-grained PAT の手順（🔵 提案）→ 対応済み

secret の登録・変更は行わない指示のため、推奨手順は実際には試していない。うまくいかない場合の代替（`project` と `repo` だけ・有効期限付きの classic PAT）を README に書き、`gh auth token` を使わないことを明記した。README に書いた gh トークンのスコープ（`repo`・`workflow`・`read:org`・`gist`）は、`gh auth status` の表示と一致することを確かめた。

### 5. `client/AGENTS.md` の同期（🔵 提案）→ 対応済み

内容は `client/.claude/CLAUDE.md` と同じで、違いは見出し・Codex 向けの前書き・i18n を CLAUDE.md 参照にした 3 か所・末尾の Codex 向けの補足だけ（`diff` で確認）。冒頭に、片方を直したらもう片方も直すことを書いた。
