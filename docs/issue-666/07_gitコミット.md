# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | ドキュメント | `docs/issue-666/00`〜`07` |
| 2 | スクリプトとテンプレートの集約・参照の修正 | `scripts/issue/*`・`.claude/skills/*`・`.codex/skills/*`・`AGENTS.md`・`CLAUDE.md`・`.github/workflows/project-status-sync.yml` |
| 3 | PR 手順と PROJECT_PAT の手順の統一 | `.claude/skills/naw-pr-workflow/SKILL.md`・`.codex/skills/naw-pr-workflow/SKILL.md`・`scripts/issue/README.md`・`.claude/memory/*`・`secuaigent-infra/README.md` |
| 4 | client の手順書 | `client/AGENTS.md`・`client/.claude/CLAUDE.md` |
| 5 | 動作確認・レビュー | `docs/issue-666/06`・`08_動作確認.md`・`code-review.md` |

## 各コミットメッセージ案

```text
#666 issue-666 Issue 管理スクリプトをルートの scripts/issue/ に集める
    - .claude と .codex に二重にあったスクリプト 6 本と doc-templates.md を scripts/issue/ に移す
    - スキル・手順書・CI から scripts/issue/ を明示パスで呼ぶように直す
```
