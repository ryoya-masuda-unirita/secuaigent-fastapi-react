# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | まとめて 1 コミット（ドキュメント・コメント・名前・依存・alembic・Docker は互いに独立だが、どれも小さいため） | `server/.claude/CLAUDE.md`・`server/AGENTS.md`・`AGENTS.md`・`server/app/...`・`server/alembic/env.py`・`server/pyproject.toml`・`server/uv.lock`・`server/.dockerignore`・`server/Dockerfile`・`server/Dockerfile.dev`・`server/docker/install-tika.sh`・`secuaigent-server-local/...`・`docs/issue-671/` |

## 各コミットメッセージ案

```
#671 issue-671 server の CLAUDE.md・AGENTS.md・古いコメント・旧名・依存の置き場所を実装に合わせる
    - server/.claude/CLAUDE.md を実装どおりに直す（RLS ではなくアプリ側のテナント分離、一覧ごとのページ応答、ディレクトリ構成、SQLite のテスト、uv run のコマンド、pre-commit の対象）
    - server/AGENTS.md は CLAUDE.md を読む指示と最重要ルール・Codex 固有の差分だけにし、ルート AGENTS.md に例外を足す
    - vector_store・file_repository・message・file_storage の古いコメントを直す
    - pyproject の名前、server-local の compose・FastAPI の title を secuaigent-* にし、uv.lock を作り直す
    - httpx と bcrypt<5 の固定を本体の依存へ移す
    - alembic/env.py で全モデルを読み込み、マイグレーションにありモデルにない索引 7 件をモデルに書く（alembic check で差分なし）
    - server-local の .env.example の書き漏れ、server/.dockerignore の .env を足し、Tika の手順を docker/install-tika.sh にまとめる
    - docs/issue-671 を作成
```
