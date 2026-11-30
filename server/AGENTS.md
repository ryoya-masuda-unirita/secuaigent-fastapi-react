# server — Codex 運用ガイド

このディレクトリ配下では、ルート `AGENTS.md` の指示に加えて以下に従うこと。

## 最初に読むもの

`server/` の作業を始める前に、必ず **`server/.claude/CLAUDE.md` を全文読む**こと。`server/` の規約（移植の方針・レイヤー責務・テナント分離・ページング・エラー応答・開発コマンド・テスト・docstring）は、そのファイルを正とする。

- このファイルには、Codex 固有の差分と、読み落とすと実害が大きいルールの要約だけを書く。規約を直すときは `server/.claude/CLAUDE.md` を直し、ここに同じ内容を写さない（#671 で重複をなくした）
- `server/.claude/CLAUDE.md` の Claude Code 固有の記述は、下の「Codex 固有の差分」で読み替える。食い違う場合はこのファイルを優先する
- `client/` は、今も `client/AGENTS.md` に `client/.claude/CLAUDE.md` の全文を写す方式のまま（server だけ参照方式にした）

## 最重要ルール（要約。詳細と正は `server/.claude/CLAUDE.md`）

- レイヤー責務: `routers/`（HTTP）→ `services/`（ロジック）→ `repositories/`（DB アクセス）。`router` と `service` は 1 対 1。`service` から別の `service` を呼ばない（共通の処理は `core/` に置く）
- テナント分離は RLS ではなくアプリ側で行う。ルーターは `Depends(get_verified_tenant_id)` でテナント ID を受け取り、repository のクエリに必ずテナント ID の条件を入れる
- N+1 を作らない（`IN` 句・`JOIN` でまとめて取る）。複数行の UPDATE・DELETE をループで 1 件ずつ発行しない
- 型ヒントを全関数・全メソッドに付ける。`Optional` ではなく `X | None`
- docstring は日本語の **NumPy 形式**（`Parameters`・`Returns`・`Raises`）。Google 形式（`Args:`）は使わない
- コマンドは `server/` で `uv run ...`（`uv run pytest`・`uv run mypy app tests`・`uv run ruff check .`・`uv run ruff format --check .`）

## Codex 固有の差分

- 移植元の調査: `server/.claude/CLAUDE.md` にある `naw-explore` サブエージェントへの委譲は Codex にはない。移植元（`~/Documents/unirita-develop-pj/secuaigent-ref/server`）の `git log` や対象の Controller・Service・Request・Response は、Codex が必要な範囲を直接読んで実装方針に反映する。対象が広すぎて判断が分かれる場合だけ、作業前に確認する
- skill: `.claude/skills/...` と書かれているものは `.codex/skills/...` を使う（例: Issue 対応は `.codex/skills/naw-issue-workflow/SKILL.md`、PR は `.codex/skills/naw-pr-workflow/SKILL.md`）。Issue 管理のスクリプト（`scripts/issue/`）とドキュメントのテンプレート（`scripts/issue/doc-templates.md`）は共通
- 新規 Issue の開始は、ルート `AGENTS.md` と `.codex/skills/naw-issue-workflow/SKILL.md` に従う
- HITL モードでは、実装やテストを 1 まとまり終えるごとに `docs/issue-*/06_タスクリスト.md` を即時更新する。検証結果は `08_動作確認.md` に事実だけを書く
