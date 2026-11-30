# SecuAiGent の FastAPI + React への移植

企業向け AI チャット管理 SaaS「SecuAiGent」（旧称 NAW）を、Spring Boot + Angular から **FastAPI（Python）+ React** へ移植するリポジトリ。移植元は GitLab のモノレポ `secuaigent`。

## まず動かす

```bash
docker compose up -d --build   # 初回は数分。DB・デモデータ・画面まで起動する
```

1. ブラウザで http://localhost:5173 を開く
2. テナント ID `test-tenant`、ユーザー ID `admin`、パスワード `admin@1234` でログインする
3. 止めるときは `docker compose down`（データも消すなら `down -v`）

見られる画面・困ったときは [docs/demo.md](./docs/demo.md)。

### ローカルの DB

| DB | コンテナ | ホストから | DB 名 | ユーザー / パスワード |
|---|---|---|---|---|
| メイン（backend） | `secuaigent-postgres` | `127.0.0.1:5433` | `postgres` | `root` / `root` |
| クラウドのベクトル（RAG） | `secuaigent-vector-db` | `127.0.0.1:5434` | `secuaigent_vector` | `secuaigent_vector` / `secuaigent_vector_password` |
| オンプレ（ベクトル・ワークフロー） | `secuaigent-onprem-db` | `127.0.0.1:15432` | `secuaigent_onprem` | `secuaigent_onprem` / `secuaigent_onprem_password` |

- オンプレの DB は `onprem/` の compose で起動する（[onprem/README.md](./onprem/README.md)）。ベクトルは `vector` スキーマ、ワークフローは `waha` スキーマに置く
- クラウドのベクトル DB は、backend（コンテナの中）からは `postgresql://secuaigent_vector@vector-db:5432/secuaigent_vector` でつなぐ

### 名前を変えた後の作り直し（#645）

#645 でコンテナ・DB・ボリュームの名前を `naw-fastapi-*` / `onprem_vector` から変えた。古い名前のボリュームのデータは引き継がない（ローカルの検証用データのみ）。古いコンテナを止めてから作り直す。

```bash
docker rm -f naw-fastapi-postgres naw-fastapi-vector-db naw-fastapi-redis naw-fastapi-localstack naw-fastapi-backend naw-fastapi-frontend
docker compose up -d --build                          # ルート。新しいボリュームで DB・seed から作り直す
(cd onprem && docker compose -p naw-onprem down -v --remove-orphans)   # 古いオンプレの compose（プロジェクト名 naw-onprem）を止める。vector-db はファイルから消えたので --remove-orphans が要る
(cd onprem && docker compose up -d --build)
docker exec -i secuaigent-postgres psql -U root -d postgres < onprem/cloud-seed.sql
```

古いボリューム（`docker volume ls | grep naw`。`naw-onprem_vector-db-data` はファイルから消えたため `down -v` では消えない）が要らなければ `docker volume rm` で消してよい。

## 詳しくはここ

| やりたいこと | 見る場所 |
|---|---|
| デモ環境の画面一覧・困ったとき | [docs/demo.md](./docs/demo.md) |
| 画面・backend をホストで直接動かして開発する（ホットリロード） | [docs/local-dev.md](./docs/local-dev.md) |
| アシスタントの通信経路（SECURE は社内に直接送る）と、部品の担当 | [docs/architecture-routes.md](./docs/architecture-routes.md) |
| SECURE アシスタントを通しで動かす（社内側をまとめて起動） | [onprem/README.md](./onprem/README.md) |
| 移植元の結合テスト項目書どおりに動くか確かめる | [e2e-spec/README.md](./e2e-spec/README.md) |
| 画面を自動で巡回してバグの疑いを探す | [e2e-explorer/README.md](./e2e-explorer/README.md) |
| AWS のインフラ（Terraform）・デプロイ | [secuaigent-infra/README.md](./secuaigent-infra/README.md) |
| Issue・GitHub Projects（ボード）の運用を用意する | [docs/github-projects-setup.md](./docs/github-projects-setup.md) |

コードの置き場所:

| ディレクトリ | 内容 |
|---|---|
| `server/` | FastAPI（クラウドの backend） |
| `client/` | React（Vite + React Router） |
| `secuaigent-server-local/` | 顧客の社内のサーバー（FastAPI + SQLite）。[README](./secuaigent-server-local/README.md) |
| `generative-ai-adapter/` | Waha! 向けの生成AI・埋め込み・検索アダプター。[README](./generative-ai-adapter/README.md) |
| `waha-emulator/` | Waha! の代わりのエミュレーター。[README](./waha-emulator/README.md) |
| `onprem/` | 社内側をまとめて起動する compose |

## Codex 運用

`Codex` 用のプロジェクト運用ルールはルートの [AGENTS.md](./AGENTS.md) を参照してください。
