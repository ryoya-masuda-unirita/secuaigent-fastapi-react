# Issue 管理スクリプト

Issue 対応・PR 作成の補助スクリプトと、`docs/issue-*` のテンプレートを置く場所。Claude Code（`.claude/skills/`）・Codex（`.codex/skills/`）・GitHub Actions（`.github/workflows/project-status-sync.yml`）は、どれもここにあるものを呼ぶ（#666 で `.claude` と `.codex` の二重管理をやめた）。

- 呼び出しはリポジトリのルートから `bash scripts/issue/<名前>.sh` と書く（実行ビットに頼らない。symlink も使わない）
- スクリプトを直すときは、このディレクトリのファイルだけを直せばよい。スキルの手順書（SKILL.md）に使い方を書き足すときは、`.claude` と `.codex` の両方に書く

| ファイル | 使う場面 | 主な呼び出し元 |
|---|---|---|
| `start_issue.sh` | Issue 着手（`develop` 最新化・ブランチ作成・linked branch・`In Progress` へ移動） | `naw-issue-workflow`・`naw-frontend-issue-workflow`・各 loop |
| `project_status_sync.sh` | GitHub Projects（番号 3）のステータス変更。`--issue` か `--pr`（本文の `Closes #XX` から Issue を探す） | `start_issue.sh`・CI |
| `scaffold_issue_docs.sh` | `docs/<issue-name>/` に `00`〜`08` の雛形を作る | `naw-issue-workflow`・`naw-frontend-issue-workflow` |
| `next_todo_issue.sh` | ボードの Todo のうち番号が最小の Issue（`frontend-port` ラベルを除く）を返す | `naw-issue-loop` |
| `next_todo_frontend_issue.sh` | Todo かつ `frontend-port` ラベルの Issue のうち番号が最小のものを返す | `naw-frontend-issue-loop` |
| `prepare_code_review.sh` | PR 作成後のレビューの対象（`code-review.md` の場所・merge-base）を出す | `naw-pr-workflow` |
| `doc-templates.md` | `docs/issue-*` の `00`〜`08` のテンプレートと記載ルール | 各 workflow・mentor の SKILL.md |

```bash
bash scripts/issue/start_issue.sh issue-12            # NAW なし
bash scripts/issue/start_issue.sh issue-12-NAW-1234   # NAW あり
bash scripts/issue/project_status_sync.sh --issue 12 --status "In Progress"
bash scripts/issue/scaffold_issue_docs.sh issue-12
bash scripts/issue/next_todo_issue.sh
bash scripts/issue/next_todo_frontend_issue.sh
bash scripts/issue/prepare_code_review.sh issue-12 [base-branch]
```

## PROJECT_PAT（CI のステータス同期用の secret）

`.github/workflows/project-status-sync.yml` は、PR を作ると対応 Issue を `Review` へ、マージすると `Done` へ移す。ボード（Projects v2）はユーザー所有のため、Actions の `github.token` では操作できず、secret `PROJECT_PAT` のトークンを使う。PROJECT_PAT の手順はこの節だけに書く（他の手順書・memory はここを参照する）。

### 必要な権限

CI のスクリプト（`project_status_sync.sh --pr`）が行うのは次だけ。

- PR 本文の読み取り（`gh pr view`）
- ユーザー `ryoya-masuda-unirita` の Project 3 の項目の一覧・追加・ステータス変更（`gh project view` / `field-list` / `item-list` / `item-add` / `item-edit`）

### 推奨: 権限を絞った fine-grained PAT

1. GitHub の Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token
2. 次のとおりに設定する
   - Resource owner: `ryoya-masuda-unirita`
   - Expiration: 期限を付ける（例: 90 日。期限が近づいたら作り直して登録し直す）
   - Repository access: Only select repositories → `secuaigent-fastapi-react` だけ
   - Repository permissions: Metadata: Read-only（必須）、Pull requests: Read-only、Issues: Read-only
   - Account permissions: Projects: Read and write
3. 登録する（値は標準入力から渡し、シェルの履歴やコマンドラインに残さない）

   ```bash
   gh secret set PROJECT_PAT --repo ryoya-masuda-unirita/secuaigent-fastapi-react
   # プロンプトにトークンを貼り付ける
   ```

4. 失敗していた run を再実行して、`Review` / `Done` に移ることを確かめる

fine-grained PAT でユーザー所有の Project が操作できない（`gh project` が権限エラーになる）場合の代替は、classic PAT を **`project` と `repo` のスコープだけ**・**有効期限付き**で作って登録すること。どちらの場合も、下の `gh auth token` は使わない。

### 非推奨: 個人の gh トークン（`gh auth token`）を登録する

以前の手順は `gh secret set PROJECT_PAT --body "$(gh auth token)"` だった。次のリスクがあるため、使わない。

- gh のログインで発行されるトークンは、`repo`・`workflow`・`read:org`・`gist` など広い権限を持ち、有効期限がない。漏れると、アカウントの全リポジトリへの書き込みと、workflow の書き換えができてしまう
- secret は workflow の実行中に読める。workflow やスクリプトに手を入れられる人・依存するアクションに問題があったとき、権限の広いトークンほど被害が大きい
- `--body "$(...)"` はトークンをコマンドラインに展開する
- `gh auth login` をやり直すとトークンが変わり、CI が気づかないまま失敗する

すでにこの方法で登録している場合は、上の推奨手順でトークンを作って登録し直す（同じ名前で上書きされる）。

### CI が失敗したとき

```bash
gh run list --repo ryoya-masuda-unirita/secuaigent-fastapi-react --workflow project-status-sync.yml --limit 5
gh run view <run-id> --repo ryoya-masuda-unirita/secuaigent-fastapi-react --log-failed
```

- `PROJECT_PAT` が未登録・期限切れ・権限不足のときは、上の推奨手順で作り直して登録し、`gh run rerun <run-id> --repo ryoya-masuda-unirita/secuaigent-fastapi-react` で再実行する
- secret の登録・変更はリポジトリの管理者（ユーザー）が行う。AI は手順を案内するだけにする
- PR 本文が `Closes #XX` ではなく `Refs #XX` だけのときは、移す Issue がないので何もせず成功する（`No issue references found`）
