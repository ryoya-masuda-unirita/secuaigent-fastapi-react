# onprem

顧客の社内（オンプレ）側の環境を、Docker でまとめて立ち上げるローカル検証用の compose（Issue #301）。
server-local・Waha! の代わり（waha-emulator）・オンプレの DB（secuaigent-onprem-db）が一度に起動する。compose のプロジェクト名は `secuaigent-onprem`。

- 管理API専用鍵は共通の既定値を持たない。初回に `.env` を作る
- ルートの compose（クラウド側）とつなぐと、SECURE アシスタントの経路（backend → server-local → Waha!）を通しで確かめられる

## まず動かす

```bash
cd onprem
printf 'WAHA_ADMIN_AUTH_KEY=%s\n' "$(openssl rand -hex 32)" > .env  # 初回だけ
docker compose up -d --build   # 初回はオンプレの DB のビルド（Apache AGE のコンパイル）に数分かかる
docker compose ps              # すべて healthy になれば起動完了
docker compose down            # 停止（データも消すなら down -v）
```

ワークフローはオンプレの DB にだけ置く（#653）。DB が空なら、例を取り込む（一度だけ。どちらか 1 組）。

```bash
cd ../waha-emulator
set -a; . ../onprem/.env; set +a
uv run python scripts/import_legacy_workflows.py examples/echo              # Echo（キー不要。質問をそのまま返す）
uv run python scripts/import_legacy_workflows.py ../onprem/workflows/bedrock  # Bedrock（「Bedrock で動かす」）
```

- どちらも、登録のないチャット（`onprem-chat` など）を受ける受け皿（サービス ID `*`）と、学習・同期・削除（`kb-learn`・`kb-sync`・`kb-delete`）が入る。サービス ID が重なるため、2 組は一緒に入れられない（後から入れたほうは 409 で飛ばす）
- 画面（http://127.0.0.1:18092）で組んでもよい（下の「画面で組んだワークフローを、server-local から呼ぶ」）
- 既存の `.env` がある場合は上書きせず、`WAHA_ADMIN_AUTH_KEY=` の値を32文字以上のランダム値に追加・変更する。変更後は `docker compose up -d --force-recreate waha-emulator waha-emulator-ui` で両方に反映する

質問を送って確かめる。

```bash
curl -N -H "X-SERVER-AUTH-KEY: onprem-local-key" \
  -F 'textData={"assistantId":"onprem-chat","messageId":"m-1","userInput":"こんにちは"};type=application/json' \
  http://localhost:18090/api/messages/content
```

エミュレーターのログは `docker compose logs waha-emulator` で見られる。

### 立ち上がるもの

| サービス | ホストのポート | 内容 |
|---|---|---|
| server-local | 18090 | 社内の SECURE の窓口（`secuaigent-server-local/`）。認証キーは `onprem-local-key` |
| waha-emulator | 18091 | Waha!（とアダプタ）の代わり（`waha-emulator/`）。ワークフローはオンプレの DB の `waha` スキーマ |
| waha-emulator-ui | 18092 | ワークフローエディターの画面（`waha-emulator/ui/`） |
| secuaigent-onprem-db | 15432 | オンプレの DB（pgvector + PGroonga + Apache AGE）。コンテナ名も `secuaigent-onprem-db` |

- secuaigent-onprem-db の DB・ユーザーは `secuaigent_onprem`、パスワードは `secuaigent_onprem_password`。compose の中からは `secuaigent-onprem-db:5432`
- アダプタのベクトルのテーブルは `vector` スキーマに置く（waha-emulator の環境変数 `VECTOR_DB_SCHEMA=vector`。既定は移植元どおり `public`）。`waha` スキーマはワークフローの保存（#644）用
- 古い名前（プロジェクト `naw-onprem`、DB `onprem_vector`）から作り直す手順は [ルートの README](../README.md#名前を変えた後の作り直し645)
- `file-server/` は、顧客のファイルサーバーの代わりのサンプル文書（コンテナではない）。ベクトルDB とともに、アダプタの取り込み後に使う
- server-local とエミュレーターの接続、ストリームファイルの共有は設定済み

### 一部だけ起動する

- サービス名を指定する。例: `docker compose up -d --build waha-emulator`（エミュレーターと、`depends_on` でオンプレの DB。server-local は起動しない）
- `docker compose up -d --build server-local` は、`depends_on` でエミュレーターも起動する
- 画面だけなら `docker compose up -d --build waha-emulator-ui`（`depends_on` でエミュレーターも起動する）
- エミュレーター単体用の compose はない（#483 で廃止した）

### エミュレーターから見えるもの

- `file-server/` が `/mnt/file-server`（読み取り専用）に見える。`SOURCE_ALLOWED_DIR` に設定してあり、`filepath` で渡されたパスの学習を、この中だけ許す

## 画面で組んだワークフローを、server-local から呼ぶ

1. http://127.0.0.1:18092 を開く。ノードと線でワークフローを組む画面
2. 「新しいワークフロー」で ID・名前・サービス ID（例: `my-chat`）・ひな形（普通のチャット・下書き → 推敲・RAG チャット・根拠チェック付き RAG・学習・同期・削除）を選んで作成する。キャンバスの左上の「はじめの手順」が、次にやること（接続先・保存・試し実行・SecuAiGent から呼ぶ）を済んだかどうか付きで出す。生成AI ノードを選び、右のパネルの「接続先」で VENDOR を `AWS Bedrock（Claude）` にする（URL・モデル名・API キーの `${BEDROCK_API_KEY}` が入る）。指示を書いて `保存` する。線を引けば前のノードの出力が次に渡る（`{{…}}` は書かない）。右上の「試し実行」で、ノードごとの入力・出力を見られる
3. server-local の `assistantId` に、そのサービス ID を指定して呼ぶ（クラウドの画面からは、アシスタントの「サービスID」に入れる）。保存したワークフローは、再起動なしで、そのサービス ID で動く。どの定義で動いたかは、画面の「サービス ID を調べる」の最近の呼び出しで分かる

```bash
curl -N -H "X-SERVER-AUTH-KEY: onprem-local-key" \
  -F 'textData={"assistantId":"my-chat","messageId":"m-2","userInput":"こんにちは"};type=application/json' \
  http://localhost:18090/api/messages/content
```

- 保存したワークフローは、オンプレの DB（`secuaigent-onprem-db` の `waha` スキーマ）に入る（#644）。エミュレーターを作り直しても残る。`docker compose down -v` は DB の volume も消すので消える。下の「ワークフローの保存先（DB）」
- 学習・同期・削除は、ひな形「学習」「同期」「削除」（開始 → 埋め込み → 終了）で組み、埋め込みノードの接続先（埋め込みの VENDOR・ベクトル DB）を選ぶ。サービス ID は、クラウドの学習先フォルダの「学習用・取得用・削除用サービスID」に入れる
- サービス ID の当て方（完全一致・末尾 `*`・受け皿 `*`）とクラウド側との結びつきは、下の「[サービス ID とモデルの設定](#サービス-id-とモデルの設定保存場所優先順位結びつき)」
- エミュレーターを作り直しても（`docker compose up -d --build waha-emulator` など）、画面の再起動は要らない
- 版 3 以外の形式（版 1 の鎖・版 2 の `{{…}}` で値を渡す形式）は読み込まれない（#654）。`waha.workflows` に残っていると、警告ログを出して読み飛ばす（一覧に出ない）。`curl -X DELETE http://127.0.0.1:18092/admin/workflows/<id>` で消してから、版 3 で作り直す（残したままだと、同じ ID・サービス ID で作れない）。古い版の定義は、履歴として `waha.workflow_history` に残る（実行には使われない）

### ワークフローの保存先（DB）

画面・管理用 API で保存したワークフローは、オンプレの DB の `waha` スキーマの表に入る（compose でエミュレーターに `WAHA_STUDIO_DATABASE_URL` を設定済み）。表は、エミュレーターの起動時になければ作る。

| 表 | 中身 |
|---|---|
| `waha.workflows` | ワークフロー 1 つに 1 行。`id`・`name`・`revision`（更新ごとに 1 増える版）・`definition`（定義の jsonb。ノードの `VENDOR`・`URL`・`MODEL_NAME`・`API_KEY` なども中に入る）・`created_at`・`updated_at` |
| `waha.workflow_service_ids` | サービス ID 1 つに 1 行（`service_id` が主キー）。別のワークフローと同じサービス ID は DB が弾く（管理用 API は 409） |
| `waha.workflow_history` | 作成・更新・削除（`action` が `create`・`update`・`delete`。#652 より前の JSON の取り込みは `import`）のたびに、その時点の `revision`・`definition`・`changed_at` を 1 行足す。ワークフローを消しても残る。「誰が」は記録しない（管理用 API に認証がない） |

DB のクライアントで見る（ホストの DBeaver などからは `127.0.0.1:15432`、DB・ユーザー `secuaigent_onprem`、パスワード `secuaigent_onprem_password`）。

```bash
docker exec secuaigent-onprem-db psql -U secuaigent_onprem -d secuaigent_onprem \
  -c 'SELECT id, name, revision, updated_at FROM waha.workflows ORDER BY id' \
  -c 'SELECT * FROM waha.workflow_service_ids ORDER BY service_id' \
  -c 'SELECT history_id, workflow_id, revision, action, changed_at FROM waha.workflow_history ORDER BY history_id'
# 定義の中身（ノードのプロパティ）
docker exec secuaigent-onprem-db psql -U secuaigent_onprem -d secuaigent_onprem \
  -c "SELECT jsonb_pretty(definition) FROM waha.workflows WHERE id = 'my-flow'"
```

- **API キーなどの秘密は、DB に平文で入れない**。名前が `API_KEY`・`PASSWORD`・`SECRET`・`TOKEN` で終わるプロパティは `${BEDROCK_API_KEY}` のような環境変数の参照だけを書く。平文だと保存・検証が 400 になる。値はエミュレーターの環境変数（`.env`）に置く。`VENDOR` が `Echo` のノードの `API_KEY`（画面の既定値 `echo`）はダミーのため平文でよい
- 検索ノード（オンプレの DB を検索する）の `VDB_PASSWORD` は `${SECUAIGENT_ONPREM_DB_PASSWORD}` と書く（compose でエミュレーターに `secuaigent_onprem_password` を渡してある）。画面の新規ノードはこの環境変数を既定値にする。直接入力した平文は保存できない

注意: 画面と管理用 API（`/admin`）には、認証がない。

- ホストの `127.0.0.1` だけに公開している。画面は管理用 API だけを、エミュレーターへ中継する
- 別のサイトのページからの書き込み（`Origin` が画面と違うリクエスト）は、画面のサーバー（nginx）が 403 にする
- `curl` など `Origin` を付けないものは通る

## サービス ID とモデルの設定（保存場所・優先順位・結びつき）

SECURE のアシスタント・学習先フォルダがどのワークフロー・どのモデル（VENDOR・MODEL_NAME）で動くかは、**サービス ID** だけで結びつく（#635・#642）。呼ぶ側（クラウド）と呼ばれる側（エミュレーター）に別々に保存され、どちらの画面からも相手は見えない。**一致しないとエラーにならず、既定のワークフローで動く**。

### 呼ぶ側: クラウド（SecuAiGent）に入れる場所

| 用途 | 画面・項目 | クラウドの DB（`secuaigent-postgres`） |
|---|---|---|
| チャット | ワークスペース管理 → アシスタント で、接続サーバー「セキュア」を選ぶと出る「サービスID」 | `assistants_endpoints.model` |
| 学習 | ワークスペース管理 → 学習データ → 学習先フォルダの「学習データ学習用サービスID」 | `indexes.add` |
| 同期 | 同「学習データ取得用サービスID」 | `indexes.get` |
| 削除 | 同「学習データ削除用サービスID」 | `indexes.delete` |

- server-local は、受け取ったサービス ID をそのまま Waha!（エミュレーター）の execute に渡す。server-local の DB（SQLite `/app/data/nawdb.sqlite3`）にはモデルの情報はない
- クラウドの DB にもモデルの情報はなく、サービス ID しかない

```bash
docker exec secuaigent-postgres psql -U root -d postgres \
  -c 'SELECT assistant_id, model FROM assistants_endpoints' \
  -c 'SELECT id, name, add, get, delete FROM indexes'
```

### 呼ばれる側: エミュレーターがワークフローを選ぶ順（上ほど優先）

ワークフローは、オンプレの DB `secuaigent-onprem-db` の `waha.workflow_service_ids`（サービス ID）・`waha.workflows.definition`（定義）にだけある。モデルは、生成AI・検索・埋め込みノードの `VENDOR`・`MODEL_NAME`。

| 順 | サービス ID の書き方 | 例 | 当たるもの |
|---|---|---|---|
| 1 | 完全一致 | `kb-learn` | そのサービス ID だけ |
| 2 | 末尾 `*`（前の部分が長いもの優先） | `kb-learn-*` | `kb-learn-` で始まるもの。末尾（接尾辞）がノードの接続の `{name}` に入る |
| 3 | `*` だけ（受け皿） | `*` | 1・2 に当たらないチャット（チャットのワークフローだけに書ける） |
| - | どれにも当たらない | | 失敗（`FAILURE: サービス ID「…」のワークフローが登録されていません`） |

- 呼び出しの種類（チャット・学習・同期・削除）とワークフローの種類が違えば、失敗にする（学習用のサービス ID をアシスタントに入れた、など）
- 受け皿があると、サービス ID の打ち間違いでもエラーにならず受け皿で動く（WARNING が出る）。打ち間違いに気づきたいときは、受け皿を置かず、`onprem-chat` などを完全一致で登録する
- 画面で保存・削除すると、再起動なしで効く

### どれが使われるかを確かめる

- **画面**: http://127.0.0.1:18092 の右上「サービス ID を調べる」（はじめの画面・上部バーのサービス ID のチップからも開く）。サービス ID を入れると、当たり方（完全一致／末尾 */受け皿 */登録なし）・当たった登録・ワークフローと種類・ノードごとの VENDOR・MODEL_NAME が出る。登録済みのサービス ID の一覧と、server-local からの最近の呼び出し（失敗・受け皿で動いたものは警告の色）も見られる
- **管理用 API**: `curl -s 'http://127.0.0.1:18091/admin/service-ids/resolve?serviceId=onprem-chat'`（一覧は `/admin/service-ids`、最近の呼び出しは `/admin/executions`）。API キーなどの秘密は返さない
- **ログ**: 呼ばれるたびに `Execute: …, serviceId=…, kind=…, source=exact|prefix|catch-all|unregistered, pattern=…, workflowId=…`。受け皿で動くと WARNING `Service ID not registered; running the catch-all workflow`、登録なし・種類違いで失敗するときは WARNING `Execute will fail` が出る

```bash
docker compose logs waha-emulator | grep 'not registered\|will fail'
# … WARNING - Service ID not registered; running the catch-all workflow: serviceId=typo, workflowId=default
```

## クラウド側とつなぐ

1. ルートの compose（backend は 8001）を起動し、SECURE アシスタントの seed を流す。マイグレーションと `server/seed.sql`・デモデータは、compose が自動で流す

   ```bash
   docker compose up -d --build              # リポジトリのルートで
   docker exec -i secuaigent-postgres psql -U root -d postgres < onprem/cloud-seed.sql
   ```

2. `cloud-seed.sql` が、`test-tenant` に次を登録する
   - SECURE アシスタント「社内アシスタント（オンプレ）」
   - LOCAL_SERVER エンドポイント（URL `http://localhost:18090/`、API キー `onprem-local-key`）
   - ブラウザは、この URL の server-local に直接質問を送る。`.env` で認証キーを変えたら、`cloud-seed.sql` の `api_key` も同じ値にする
3. server-local は、ライブラリのスタブ作成で `http://host.docker.internal:8001`（ルートの compose の backend）を呼ぶ。backend を別のポートで動かすときは、`.env` の `NAW_BASE_URL` を変える

## Bedrock で動かす（Azure OpenAI の代わり）

waha-emulator の LLM を、AWS Bedrock（Claude）にする。社内側（waha-emulator のアダプタ）から Bedrock を直接呼ぶので、質問はクラウドの server を通らない。

1. Bedrock の API key（Bearer 方式）を用意する。Claude のモデルアクセスが有効なリージョンのもの
2. `.env` に次を書く（`cp .env.example .env` してコメントを外す）

   ```
   BEDROCK_API_KEY=<Bedrock API key>
   ```

3. 起動し直して、Bedrock のワークフローの例（`workflows/bedrock/`）を取り込む。画面で組むなら、生成AI ノードの接続先で `AWS Bedrock（Claude）`、埋め込みの VENDOR で `AWS Bedrock（Titan）` を選ぶ

   ```bash
   docker compose up -d --build
   cd ../waha-emulator && uv run python scripts/import_legacy_workflows.py ../onprem/workflows/bedrock
   ```

4. 上の curl で質問する

以前の設定ファイル（`config/workflows.json`）が手元にあれば、`uv run python scripts/import_legacy_workflows.py ../onprem/config/workflows.json` で同じように取り込める（[waha-emulator/README.md](../waha-emulator/README.md) の「以前の設定ファイルの定義を DB に移す」）。

### Bedrock の設定の注意

- 例の `default`（受け皿 `*`）は、ほかに登録のないチャット（`onprem-chat` を含む）に使われる（上の「サービス ID とモデルの設定」）。キーは `${BEDROCK_API_KEY}` で環境変数から渡す（DB には平文を入れない）
- モデル名は、Bedrock で使えるモデル ID（例: `anthropic.claude-haiku-4-5`）。違うと HTTP 400 の失敗になる
- 回答の生成と埋め込みで、`URL` の**ホストが違う**。API キーは同じものを使える
  - 回答の生成: Bedrock Mantle（`https://bedrock-mantle.<リージョン>.api.aws/anthropic`）
  - 埋め込み: Bedrock Runtime（`https://bedrock-runtime.<リージョン>.amazonaws.com`）
- 例（`workflows/bedrock/`。版 3 のワークフロー）には、次が入っている
  - 回答の生成（`default`。受け皿 `*`）
  - RAG（`bedrock-rag`。検索 → 回答）
  - 学習・同期・削除（`kb-learn`・`kb-sync`・`kb-delete`）
- 埋め込みのモデルは `amazon.titan-embed-text-v1`（1536 次元）。**Titan V2 は次元数が合わず使えない**。Titan G1 は英語向けで、日本語の検索の質は低い可能性がある
- 埋め込みは、チャンクごとに 1 回ずつ呼ぶ。Bedrock は 1 分あたりの回数で制限するため、大きな文書の学習で 429 が出ることがある。自動のリトライはしないので、時間をおいて学習し直す
- IAM に `bedrock:InvokeModel` が要る。Bedrock のコンソールで、モデル（Titan）の利用も有効にしておく
- Bedrock API キーで呼ぶ場合は、`bedrock:CallWithBearerToken` も要る（後者は AWS の第三者の案内で、公式での確認は未了）
- **この例は、本物の Bedrock では、まだ確認していない。** 確認の手順は `docs/issue-439/08_動作確認.md`。実機での確認結果は `docs/issue-436/08_動作確認.md` に記録する
- Bedrock の部品は Python 版だけの独自の拡張で、後から消せる。手順は [generative-ai-adapter/README.md](../generative-ai-adapter/README.md) の「移植元にない拡張」

### 学習先フォルダごとに検索の対象を分ける

例（`workflows/bedrock/`）には、サービス ID の末尾の名前で保存先を分けるワークフロー（サービス ID が `kb-learn-*`・`kb-sync-*`・`kb-delete-*`・`bedrock-rag-*`。ワークフローの ID は `…-template`）が入っている。フォルダごとにワークフローを足したり、再起動したりしなくてよい。

- 画面で組むときは、サービス ID を末尾 `*`（例: `kb-learn-*`）にし、埋め込み・検索ノードの `VDB_TABLE_NAME` を `docs_{name}` にする。`{name}` に、呼ばれたサービス ID の末尾が入る
- `{name}` を使うワークフローは、サービス ID をすべて末尾 `*` にする（`kb-learn` のような完全一致と一緒には書けない）
- 試し実行では、接尾辞（例: `hr`）を入れて動かす

フォルダ「hr」の場合は、**4 つの名前の末尾を同じ名前（`hr`）にそろえる**。保存先は `docs_hr` になり、最初の学習で自動で作られる。

| 入れる場所（画面） | サービス ID |
|---|---|
| 学習先フォルダの「学習用サービスID」 | `kb-learn-hr` |
| 学習先フォルダの「取得用サービスID」 | `kb-sync-hr` |
| 学習先フォルダの「削除用サービスID」 | `kb-delete-hr` |
| アシスタント（接続サーバー: セキュア）の「サービスID」 | `bedrock-rag-hr` |

- 別のフォルダ（例: `expense`）は、末尾を `expense` にする。保存先が分かれ、検索も混ざらない
- 画面では、フォルダとアシスタントの結びつきは見えない（移植元も同じ）。**末尾の名前のそろえ間違いは検知できない**（アシスタントが空の保存先を探して「分かりません」と答える）
- 名前は、英小文字・数字・`_` の 1〜40 文字。違うと HTTP 400 になる。**ハイフン `-`・大文字・ドットは使えない**（保存先のテーブル名になるため。例: `hr-dept` でなく `hr_dept`）
- 末尾を付けない `kb-learn` などは、従来どおり 1 つの保存先（`docs`）を使う
