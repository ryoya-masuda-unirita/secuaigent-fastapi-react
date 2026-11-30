---
name: feedback-project-pat
description: project-status-sync.yml が失敗したら scripts/issue/README.md の PROJECT_PAT の手順で確認する（gh auth token は登録しない）
metadata: 
  node_type: memory
  type: feedback
  originSessionId: e40fff25-043f-432d-bdb7-debdff006578
---

PR作成後に `project-status-sync.yml` ワークフローが失敗した場合は、`scripts/issue/README.md` の「PROJECT_PAT」の節の手順で原因を確認する。手順の正本はそこだけに置く（#666）。

**Why:** 以前は `gh secret set PROJECT_PAT --body "$(gh auth token)"` を登録していたが、gh のトークンは権限が広く有効期限もないため、漏れたときの被害が大きい。権限を絞った fine-grained PAT を使う手順に変えた。

**How to apply:** PROJECT_PAT が未登録・期限切れ・権限不足なら、README の推奨手順（fine-grained PAT の作成と登録）をユーザーに依頼する。secret の登録・変更は AI が行わない。
