# waha-emulator

Waha!（ユニリタの ETL 製品）の `servicerun` API を真似る、Python（FastAPI）のサービス。Waha! 本体はこのリポジトリにも移植元にもないため、`secuaigent-server-local/` から SECURE アシスタントのチャットを通しで動かすときに、Waha! の代わりに置く。検証用の道具で、製品の一部ではない。

- 動かすと、server-local が呼ぶ API（セッション・アップロード・実行・結果・ダウンロード）に答える。中身のワークフローは、移植した生成AIアダプタ・検索アダプタ・埋め込みアダプタを呼ぶ
- LLM は、既定では `echo`（質問をそのまま返す。キー不要）。実際の LLM には接続しない
- 動作環境は Linux（Docker コンテナ）。ホストで直接動かしてもよい。セッションはメモリに持つ（再起動で消える）

読む人ごとの入り口:

| 読む人 | 読む場所 |
|---|---|
| 初めて動かす | 「まず動かす」→「やりたいこと別の手順」 |
| 設定を変える・ワークフローを組む | 「リファレンス」 |
| 保守する・設計を知りたい | 「開発」と末尾の「設計メモ」 |

## まず動かす

ホストで単体起動し、`curl` で質問を 1 回通す（`echo` なので、質問がそのまま返る）。

```bash
cd waha-emulator
uv sync
WAHA_AUTHKEY=local-key uv run python -m uvicorn waha_emulator.main:app_factory --factory --port 8091 --no-access-log
```

別のターミナルで次を実行する。

```bash
BASE=http://127.0.0.1:8091/WahaServer/servicerun/api
SID=$(curl -s "$BASE/startsession?authkey=local-key")        # セッション ID
echo 'こんにちは' > /tmp/question.txt
curl -s -F file=@/tmp/question.txt "$BASE/upload/question?sessionid=$SID"   # → OK
curl -s "$BASE/execute/any-service?sessionid=$SID"                          # → SUCCESS
curl -s "$BASE/download/outputfile?sessionid=$SID"                          # → {"answer":"こんにちは\n", ...}
curl -s "$BASE/endsession?sessionid=$SID"                                   # → OK
```

- `execute` のサービス ID（`any-service`）は、ワークフローに登録がなければ既定のワークフロー（`echo`）で動く
- uvicorn のアクセスログは出さない（`startsession` のクエリの authkey がログに残るため）。止めるときは Ctrl+C
- onprem の DB（`secuaigent-onprem-db`、ホストから `127.0.0.1:15432`）に学習・検索するときは、onprem の compose と同じく `VECTOR_DB_SCHEMA=vector` を付けて起動する。付けないと移植元どおり `public` のテーブルを使い、compose のエミュレーターが学習した `vector` のテーブルが見えない

## やりたいこと別の手順

### Docker で server-local と通しで動かす

`onprem/` の compose で、server-local・エミュレーター・ベクトルDB をまとめて起動する。起動・停止、基本の質問の `curl`、認証キーの既定値は [onprem/README.md](../onprem/README.md) を参照。

- 接続先（`WAHA_URL`）・認証キー・ストリームファイルの共有（named volume `stream-output`）は設定済み
- 認証キーを変えるときは、`onprem/.env` の `SERVER_LOCAL_AUTH_KEY`・`WAHA_AUTHKEY` を変える
- エミュレーターだけを起動するなら、次のようにする。単体用の compose はない（#483 で廃止）

  ```bash
  cd onprem
  docker compose up -d --build waha-emulator
  curl "http://localhost:18091/WahaServer/servicerun/api/startsession?authkey=onprem-waha-key"   # → セッション ID
  ```

- 既定値は `onprem/docker-compose.yml` にある。変えるときは `onprem/.env.example` を `onprem/.env` にコピーして書き換える
- ストリームファイルは named volume に置かれ、server-local と共有する。ログは `docker compose logs waha-emulator`、停止・削除は `docker compose down`
- ビルドのコンテキストはリポジトリのルート（生成AIアダプタをイメージに含めるため）
- 「server-local をホストで、エミュレーターだけ Docker で」という構成は、ストリームファイルを共有できないため使えない

### ホストで server-local と通しで動かす

server-local の `WAHA_URL` をエミュレーターに向け、`WAHA_AUTHKEY` を同じ値にする。ストリームファイルは server-local が作ってパスを渡し、エミュレーターが追記する。そのため、**同じディレクトリが両方から同じパスで見える**必要がある（ホストなら同じファイルシステムなので、そのまま使える）。`STREAM_ALLOWED_DIR` は server-local のストリームファイルの出力先（既定 `secuaigent-server-local/data/stream-output`）にする。

```bash
# エミュレーター
mkdir -p secuaigent-server-local/data/stream-output
cd waha-emulator
uv sync
WAHA_AUTHKEY=local-key STREAM_ALLOWED_DIR=../secuaigent-server-local/data/stream-output \
  uv run python -m uvicorn waha_emulator.main:app_factory --factory --port 8091 --no-access-log

# server-local（別のターミナル。secuaigent-server-local/.env で WAHA_URL=http://localhost:8091/、WAHA_AUTHKEY=local-key）
cd secuaigent-server-local
uv run alembic upgrade head   # 初回だけ。ホストで動かすときは SQLite のテーブルを先に作る
uv run python -m uvicorn app.main:app_factory --factory --port 8090
```

### 画面でワークフローを組む

ノードと線でワークフローを組む画面（`ui/`）を使う。`onprem/` の compose に入っているので、`docker compose up` だけで、エミュレーターと一緒に http://127.0.0.1:18092 に立ち上がる（手順は [onprem/README.md](../onprem/README.md)）。compose を使わずホストで動かすときは次のとおり。

```bash
# エミュレーター（WAHA_STUDIO_DIR を設定すると管理用 API が有効になる）
cd waha-emulator
WAHA_AUTHKEY=local-key WAHA_STUDIO_DIR=./data/workflows uv run python -m uvicorn waha_emulator.main:app_factory --factory --port 8091

# 画面（別のターミナル）
cd waha-emulator/ui
npm install
npm run dev        # http://127.0.0.1:5174
```

使い方、API だけで保存する方法は、リファレンスの「ワークフローエディター（画面）」「ノードと線で組んだワークフロー（管理用 API）」を参照。

### サービス ID ごとにアダプタの設定を変える

RAG・回答本文だけの出力・Azure OpenAI などを使い分けるときは、JSON ファイルを作り、環境変数 `WAHA_WORKFLOWS_FILE` にそのパスを指す。書き方はリファレンスの「ワークフローの設定」、例は [config/workflows.example.json](./config/workflows.example.json)。

### 実際の LLM に切り替える

設定ファイルがないときは、`LLM_PROVIDER=azure_openai` と `AZURE_OPENAI_ENDPOINT`・`AZURE_OPENAI_API_KEY`・`AZURE_OPENAI_DEPLOYMENT` で切り替える。詳細は「LLM の接続先」。Bedrock は、[onprem/README.md](../onprem/README.md) の「Bedrock で動かす」を参照。

## リファレンス

### API

ベースパスは `WahaServer/servicerun/api`。応答はすべてテキスト。存在しないセッションは 404。

| API | パラメータ | 応答 |
|---|---|---|
| `GET /startsession` | `authkey` | セッション ID。authkey が違えば 401 |
| `GET /endsession` | `sessionid` | `OK`。スロットのファイルを破棄し、実行中のジョブを止める |
| `POST /upload/{slot}` | `sessionid`、multipart の `file` | `OK`。入力スロット（`file`・`question`・`attachmentfile`・`history`・`textdata`）だけ受け付ける |
| `GET /execute/{serviceId}` | `sessionid`、ほかはワークフローに渡す | 既定はジョブの完了まで待って `/result` と同じ文字列。`EXECUTE_WAIT_FOR_COMPLETION=false` ならすぐ `OK` |
| `GET /result` | `sessionid` | `RUNNING` / `SUCCESS` / `FAILURE: 理由`。execute の前は `RUNNING` |
| `GET /download/{slot}` | `sessionid` | スロットの中身（出力は `outputfile`） |

- サービス ID が空の `/execute/` も使える
- execute に渡せるパラメータは `streamfilepath`・`splitLength`・`filepath`・`start`・`end`

### ワークフローの選び方

`execute` のサービス ID とパラメータで、次の順に選ぶ。

1. サービス ID に登録されたワークフロー（`WAHA_WORKFLOWS_FILE` の `services`）
2. `splitLength`・`filepath` 付き → 学習（サービス ID の登録がなければ未対応の失敗）
3. `start`・`end` 付き → 学習データの同期（同上）
4. それ以外 → 既定のワークフロー（`WAHA_WORKFLOWS_FILE` の `default`。ファイルがなければ `LLM_PROVIDER` から作る）

画面・管理用 API で保存したワークフローは、1 より前に選ぶ。execute のたびに INFO で `Execute: …, source=editor|config|config-template|default|unsupported` を出し、既定で動いたときは WARNING `Service ID not registered; running the default workflow: serviceId=…` を出す（#642）。どのサービス ID がどの定義・モデルで動くかは、下の「サービス ID の解決（管理用 API）」で確かめられる。クラウド側との結びつきのまとめは [onprem/README.md](../onprem/README.md#サービス-id-とモデルの設定保存場所優先順位結びつき)。

ワークフローは**生成AIアダプタを 1 回動かす**。本物の Waha! のジョブと同じ順序（`set_property` → `connect` → `set_column_information` → `set_view_name` → `before_execute` → `write`）で呼ぶ。アダプタが `OUTPUT_DIR/<ビュー名>` に書いた JSON（`{"answer": "...", "filepaths": [], "references": [], "imageExplanations": []}`）が `outputfile` になる。入力スロットは、次のようにアダプタへ渡す。

| 入力 | アダプタへの渡し方 |
|---|---|
| `question` | 列 index 0（ユーザー・文字）。必須（ない呼び出し、学習データの削除など、は未対応の失敗） |
| `attachmentfile` | 列 index 0（ユーザー・FILE）。通常チャット（出力モード 0・2）だけ |
| `history` | 列 index 4（会話履歴 Json・FILE） |
| `textdata` | プロパティ 43（SecuAiGent textData JSON file path）。`createLibrary`・`tools`・`accessToken` などはアダプタが解釈する |
| execute の `streamfilepath` | プロパティ 42（推論出力先ファイルパス） |
| 定義の `ragContextJson` | 列 index 6（RAG Context JSON パス）。RAG（出力モード 1）だけ |

アダプタは同期処理のため別スレッドで動かす。アダプタの失敗（プロパティ不正・プロバイダの失敗など）は `FAILURE: 生成AIアダプタの実行に失敗しました: 理由` になる（理由はアダプタが秘密情報を伏せた文言）。

### ワークフローの設定（サービス ID → アダプタの設定）

本物の Waha! の「どのサービス ID でどのアダプタをどの設定で動かすか」の定義は、どちらのリポジトリにもない。エミュレーターでは JSON ファイル（`WAHA_WORKFLOWS_FILE`）で持つ。

- `services` に書いたサービス ID（server-local が渡すアシスタント ID）は、その定義で動く
- 書いていないサービス ID は、`default` の定義で動く
- ファイルがなければ、`LLM_PROVIDER`（`echo` / `azure_openai`）から作った出力モード 0 の定義だけで動く

```json
{
  "default": {
    "outputType": 0,
    "properties": {"VENDOR": "Echo", "URL": "http://echo.invalid", "API_KEY": "echo", "MODEL_NAME": "echo"}
  },
  "services": {
    "azure-chat": {
      "outputType": 0,
      "properties": {
        "VENDOR": "AzureOpenAI",
        "URL": "${AZURE_OPENAI_ENDPOINT}",
        "API_KEY": "${AZURE_OPENAI_API_KEY}",
        "MODEL_NAME": "${AZURE_OPENAI_DEPLOYMENT}"
      }
    },
    "echo-rag": {
      "outputType": 1,
      "ragContextJson": "rag-context.example.json",
      "properties": {"VENDOR": "Echo", "URL": "http://echo.invalid", "API_KEY": "echo", "MODEL_NAME": "echo", "RAG_CONTEXT_JSON_ALLOW_ROOT": "/app/config"}
    }
  }
}
```

- `outputType`: アダプタの出力モード。省略は `0`
  - `0`: チャット用_回答（`RetrievalAnswer` の JSON）
  - `1`: チャット用_コンテクスト（RAG 回答。JSON）。`question` に加えて、`ragContextJson` の RAG Context JSON を引用資料にして回答する
  - `2`: 回答（本文だけ）
- `ragContextJson`: 検索アダプタを使わず、固定の入力で確かめるとき用。`RAG_CONTEXT_JSON_ALLOW_ROOT` の下のファイルを書く（契約は移植元の `docs/rag-context-json-contract.md`）。`retrieval` を書くと、その前に検索アダプタが動く（下記）
- `properties`: 移植元の `PropertyIds` の名前（`URL`・`API_KEY`・`MODEL_NAME`・`VENDOR`・`TENANT_ID`・`TEMPERATURE`・`TIMEOUT_SECONDS`・`REASONING_EFFORT` など）→ 値
  - `VENDOR` は `AzureOpenAI` のような名前でも `1` のような ID でもよい
  - 値は `${環境変数}` で参照できる（API キーをファイルに書かないため。未設定の環境変数は起動時のエラー）
- `retrieval`（出力モード 1 のときだけ）: RAG の前に検索アダプタを動かす。`ragContextJson`・`RAG_CONTEXT_JSON_ALLOW_ROOT` とは同時に書けない
  - `properties` は検索アダプタの `RetrievalPropertyIds` の名前
  - クエリの埋め込み: `VENDOR`・`URL`・`API_KEY`・`MODEL_NAME`
  - ベクトルDB: `VDB_VENDOR`・`VDB_URL`・`VDB_USER_NAME`・`VDB_PASSWORD`・`VDB_DATABASE_NAME`・`VDB_TABLE_NAME`
  - そのほか: `SEARCH_COUNT`、`GRAPH_RAG_ENABLED`、`AGE_GRAPH_NAME`、`HYBRID_RETRIEVAL_ENABLED`、`PROVIDER_LLM_RERANK_*` など
  - `VENDOR`（`Echo`・`OpenAI`・`AzureOpenAI`・`SecuAiGent` または ID）と `VDB_VENDOR`（`PostgreSQL(PGVector)`・`Azure AI Search` または ID）は名前でも書ける
- 書けないプロパティ: `OUTPUT_DIR`・`REASONING_OUTPUT_PATH`・`TEXT_DATA_JSON_FILE_PATH` は、エミュレーターがジョブごとに決める。`retrieval.properties` では `OUTPUT_DIR`・`TEXT_DATA_JSON_FILE_PATH` が書けない（textData は生成AIアダプタと同じファイルを検索アダプタにも渡す）
- 不正な設定（未知の名前・不正な値・未知のベンダー）は、起動時にエラーにする（アダプタの保存時チェック `validate_property` を通す）
- **ひな形（フォルダごとに保存先を分ける。Python 版だけ）**: `services` のキーの末尾を `*` にすると、その前の部分（`kb-learn-` など）で始まるサービス ID が呼ばれたとき、後ろの部分（接尾辞）を値の `{name}` に入れた定義で動く
  - `VDB_TABLE_NAME` を `docs_{name}` にすると、サービス ID の末尾ごとに保存先が分かれる（テーブルは最初の学習で自動で作られる）
  - `{name}` がないひな形は、読み込みで失敗する。個別に書いたサービス ID は、ひな形より優先する
  - 接尾辞は英小文字・数字・`_` の 1〜40 文字。違うと 400（ハイフン `-`・大文字・ドットは使えない。保存先のテーブル名になるため。例: `kb-learn-hr-dept` は 400 になるので `kb-learn-hr_dept` にする）
  - 手順は [onprem/README.md](../onprem/README.md) の「学習先フォルダごとに検索の対象を分ける」
- `VENDOR` に `Bedrock`（Python 版だけ。AWS Bedrock の Claude）も書ける。例は [onprem/config/workflows.bedrock.example.json](../onprem/config/workflows.bedrock.example.json)、手順は [onprem/README.md](../onprem/README.md) の「Bedrock で動かす」（`bedrock-ext`）
- 例は [config/workflows.example.json](./config/workflows.example.json)（`onprem/` の compose では `config/` が `/app/config` に読み取り専用でマウントされる）

### サービス ID の解決（管理用 API）

サービス ID がチャットで呼ばれたら、どの定義・どのモデルで動くかを返す（#635・#642）。読むだけの API のため、保存先（`WAHA_STUDIO_DIR`・`WAHA_STUDIO_DATABASE_URL`）がなくても載る。API キーなどの秘密は返さない（VENDOR と MODEL_NAME だけ）。

| API | 内容 |
|---|---|
| `GET /admin/service-ids/resolve?serviceId=…` | `source`（`editor`・`config`・`config-template`・`default`）、`origin`（定義のある場所）、`workflowId`・`workflowName`、`models`（ノードごとの `node`・`role`・`vendor`・`model`）、`templatePrefix`、`shadowsConfig`（エディターが設定ファイルを隠しているか）、`error`（ひな形の接尾辞が不正など）、`notes`（既定で動く、などの注意）。空の serviceId は 400 |
| `GET /admin/service-ids` | 登録のあるサービス ID（エディター・設定ファイル）の解決結果、ひな形（`prefix`・`origin`・`models`）、既定の解決結果 |
| `GET /admin/executions` | server-local から呼ばれた最近の実行（新しい順に 100 件まで。`at`・`serviceId`・`kind`（`chat`・`learning`・`sync`）・`source`・`workflowId`・`workflowName`・`origin`）。メモリに持つため、再起動で消える |

```bash
curl -s 'http://127.0.0.1:18091/admin/service-ids/resolve?serviceId=my-chat'
```

### ノードと線で組んだワークフロー（管理用 API）

`WAHA_STUDIO_DIR` を設定すると、ノードと線で組んだワークフローを、管理用 API（`/admin/workflows`）で作成・更新・削除できる（Issue #520）。保存したワークフローは、再起動なしで、そのサービス ID の execute で動く。

- サービス ID が設定ファイル（`WAHA_WORKFLOWS_FILE`）の定義と同じなら、**保存したワークフローが優先**される。削除すると、設定ファイルの定義に戻る
- `WAHA_STUDIO_DIR` が未設定なら管理用 API は載らず、設定ファイルだけで動く
- 認証はない（検証用の道具）。保存先は 1 ワークフロー = 1 つの JSON ファイル（`<id>.json`）
- `WAHA_STUDIO_DATABASE_URL` を設定すると、保存先が PostgreSQL（`WAHA_STUDIO_DB_SCHEMA` のスキーマ。既定 `waha`）になる（#644）。表（ワークフロー・サービス ID の一意制約・変更履歴）は起動時になければ作る。`WAHA_STUDIO_DIR` も設定すると、起動時にそこの JSON のうち DB にない id を取り込む。表の構成と DB クライアントでの確認は [onprem/README.md](../onprem/README.md#ワークフローの保存先db)
- DB 保存では、秘密のプロパティ（名前が `API_KEY`・`PASSWORD`・`SECRET`・`TOKEN` で終わる）に平文を書くと 400。`${環境変数}` の参照だけを書く（`VENDOR` が `Echo` のノードの `API_KEY` はダミーのため平文でよい）。ファイル保存は従来どおり平文も保存できる

| API | 内容 |
|---|---|
| `GET /admin/workflows` | 一覧（`id`・`name`・`serviceIds`） |
| `POST /admin/workflows` | 作成（201）。不正は 400、id・サービス ID の重複は 409 |
| `POST /admin/workflows/validate` | 保存せずに検証する |
| `GET /admin/workflows/{id}` | 取得（API キーなどは `********` に伏せる） |
| `PUT /admin/workflows/{id}` | 更新。`********` のままの値は、保存済みの値を引き継ぐ |
| `DELETE /admin/workflows/{id}` | 削除（204） |
| `GET /admin/property-catalog` | ノードに書けるプロパティ名の候補（生成AI・検索。秘密の名前に印）、VENDOR ごとの欄（`vendors`）、接続に使う環境変数の名前と値があるか（`envVars`。値は返さない）。画面の選択肢に使う |

版 1（`version: 1`）の例。

```json
{
  "version": 1,
  "id": "assistant-1",
  "name": "社内QA",
  "serviceIds": ["assistant-1"],
  "nodes": [
    {"id": "start", "type": "start", "position": {"x": 0, "y": 0}},
    {"id": "gen", "type": "generative-ai", "name": "生成AI", "position": {"x": 300, "y": 0},
     "properties": {"VENDOR": "Echo", "URL": "http://echo.invalid", "API_KEY": "echo", "MODEL_NAME": "echo"}},
    {"id": "end", "type": "end", "position": {"x": 600, "y": 0}}
  ],
  "edges": [{"source": "start", "target": "gen"}, {"source": "gen", "target": "end"}]
}
```

- ノードの種類: `start`・`retrieval`（検索アダプタ）・`generative-ai`（生成AIアダプタ）・`end`。`properties` の書き方は、設定ファイルの `properties`・`retrieval.properties` と同じ（`${環境変数}` も使える）
- つなぎ方は、`start →（retrieval →）generative-ai → end` の 1 本の鎖だけ。検索ノードがあると RAG（出力モード 1）、なければ通常チャット（0。生成AI ノードの `outputType` に 2 を書くと、回答の本文だけ）
- 学習・削除・同期は、まだ設定ファイルの定義で動く
- 失敗理由には、失敗したノードの名前が付く（例: `FAILURE: ノード「検索」: 検索アダプタの実行に失敗しました: …`）

#### 版 3（線を引けば値が流れる。Issue #629）

`version` を `3` にすると、ノードを自由につなぎ、**線でつながった前のノードの出力が、そのまま次のノードに渡る**ワークフローを組める。利用者は `{{…}}` を書かない。画面（`ui/`）が保存するのはこの形式。

- 版 1 は、これまでどおり動く（同じ保存先に共存する）。画面で開くと版 3 に変換して開き、保存すると版 3 になる
- **版 2（`{{ノードID.text}}` で値を渡す形式。#530）は #629 で読み込みをやめた**。保存先に残っていても起動は止めず、警告ログを出して読み飛ばし、一覧（`GET /admin/workflows`）に `unsupported`（理由）付きで出す。開けない（404）が、削除（`DELETE`）はできる。画面で版 3 として作り直す
- 試し実行（`POST /admin/workflows/{id}/run`、本文 `{"question": "..."}`。質問は 4000 文字・実行は 120 秒まで）は、本文に `attachment`（`{"filename", "contentType", "data": base64}`。20 MB まで）と `history`（`[{"role": "USER" か "ASSISTANT", "content": 文章}]`。50 件・1 件 4000 文字まで）も足せる（#640）。server-local から呼ばれたときと同じく、添付は `attachmentfile`、会話履歴は `histories.json` として渡る。試し実行は `{"output": …, "error": …, "steps": […]}` を返す。`steps` はノードごとの `inputs`（受け取ったもの）・`outputs`（渡したもの）。ノードが失敗しても 200 で、`error` と、失敗したノードまでの `steps` を返す（版 1 は `steps` が空）

| ノード | `config` | 受け取るもの（入力） | 渡すもの（出力） |
|---|---|---|---|
| `start` | なし | server-local からの質問・添付ファイル・会話履歴・textData | 質問（文章）。添付・会話履歴は生成AI のチェックで使う。textData は生成AI・検索にいつも渡る |
| `llm` | `instruction`（指示。空可）・`properties`（接続）・`includeQuestion`・`includeHistory`・`includeAttachment`（既定 false）・`source` | 文章（＋上流に検索があれば資料） | 答え（文章） |
| `retrieval` | `properties`（検索アダプターの接続。`VDB_*` など）・`source` | 文章（これで検索する） | 資料と、受け取った文章 |
| `branch` | `operator`（`contains`・`equals`・`empty`）・`value`（`empty` では書かない）・`source` | 文章 | 受け取った文章を、条件に合えば「はい」（`true`）、合わなければ「いいえ」（`false`）の線へ |
| `end` | `source` か `fixedText`（決まった文）のどちらか、または空 | 文章 | 回答（server-local に返す JSON）。**複数置ける**（たどり着いた終了が回答になる） |

- **生成AI に送る文章**: `指示` と前から来た文章を空行でつなぐ（指示が空なら文章だけ）。`includeQuestion` が true のときは、`【元の質問】` と `【前のノードの出力】` の見出しで分けて送る（入力が開始ノードそのもののときは付けない）。`includeHistory`・`includeAttachment` が true のときだけ、会話履歴・添付ファイルも送る
- **添付ファイル**（#640）: 「添付ファイルを渡す」の生成AI に、server-local から来た添付（先頭 1 件）を渡す。扱いは移植元の生成AIアダプタと同じ
  - 画像は画像のまま LLM に送る（Bedrock・OpenAI・Azure OpenAI）。詳細設定の `IMAGE_EXPLANATION_MODE` を `1`（埋め込み画像）か `2`（ページ全体）にすると、画像を送らず、別の呼び出しで作った説明文を送り、回答の `imageExplanations` に説明が入る
  - 文書（PDF・Word・Excel・PowerPoint・テキストなど）は、文字を取り出して文章として送る（ファイルそのものは送らない）
  - 資料を使って答える生成AI（上流に検索がある）には渡さない。移植元のアダプタも、RAG Context JSON を使うときは添付を使わない
  - 検索・条件分岐・終了には渡らない（移植元の検索アダプタに、添付を受け取る列がない）
- **資料**: 線の上流に検索ノードがあれば、生成AI はその資料を引用資料にして RAG（出力モード 1）で答える。回答の `references` に引用元が入る。資料は線に沿って引き継がれる（根拠チェックの判定にも渡る）
- **`source`**: 線でつながった直前ではなく、それより前のノードの出力を入力にしたいときだけ書く。上流の `start`（質問）か `llm`（答え）の ID だけ書ける（後ろのノード・別の枝のノードは 400）
- **終了の回答**: 受け取った文章が生成AI の答えなら、その回答の JSON（引用元つき）をそのまま返す。それ以外（開始の質問、決まった文）は `{"answer": 文章, "filepaths": [], "references": [], "imageExplanations": []}` にする。server-local に返る形は版 1 と同じ
- 生成AI は出力モード 0（回答の JSON）で動かし、答えの本文を取り出して次に渡す（版 2 の `outputType` はない）
- 条件分岐の `value` は大文字小文字を区別せず、`contains`・`equals` は前後の空白を無視する
- 線は、条件分岐から出る 2 本に `sourceHandle`（`true`・`false`）を付ける。**合流（複数の線が入る）・並列・ループは作れない**。ノードは 50 個まで

例（下書き → 推敲）。1 つ目の答えが、線で 2 つ目に渡る。

```json
{
  "version": 3, "id": "polish", "name": "推敲", "serviceIds": ["polish"],
  "nodes": [
    {"id": "start", "type": "start", "position": {"x": 0, "y": 0}},
    {"id": "draft", "type": "llm", "name": "下書き", "position": {"x": 280, "y": 0},
     "config": {"instruction": "次の質問に回答してください", "includeHistory": true,
                "properties": {"VENDOR": "Echo", "URL": "http://echo.invalid", "API_KEY": "echo", "MODEL_NAME": "echo"}}},
    {"id": "polish", "type": "llm", "name": "推敲", "position": {"x": 560, "y": 0},
     "config": {"instruction": "次の下書きの誤りを直してください", "includeQuestion": true,
                "properties": {"VENDOR": "Echo", "URL": "http://echo.invalid", "API_KEY": "echo", "MODEL_NAME": "echo"}}},
    {"id": "end", "type": "end", "position": {"x": 840, "y": 0}}
  ],
  "edges": [{"source": "start", "target": "draft"}, {"source": "draft", "target": "polish"}, {"source": "polish", "target": "end"}]
}
```

保存して、サービス ID `polish` で呼ぶ。

```bash
curl -X POST http://127.0.0.1:8091/admin/workflows -H 'content-type: application/json' --data @polish.json
```

**根拠チェック付きの RAG**（検索 → 回答 → 判定 → 条件分岐）は、次のように組む（画面のひな形「根拠チェック付き RAG」と同じ。定義の全体は `tests/studio_support.py` の `rag_check_flow_data`）。

- `start → ret`（検索）`→ answer`（生成AI。資料を引用して答える）`→ judge`（生成AI。指示「前のノードの回答が、資料に書いてあれば OK、なければ NG とだけ答えてください」）`→ check`（条件分岐。OK を含むか）
- はい: `end-ok`（`source: answer`。回答の JSON を引用元つきで返す）／いいえ: `end-ng`（`fixedText` に固定の文）

### ワークフローエディター（画面）

`ui/`（React + React Flow）は、管理用 API を使って、ノードと線でワークフローを組む画面（Issue #522・#629・#643）。上部バー・左のパレット・中央のキャンバス・右のサイドパネル・下の試し実行パネルで構成する。ライト／ダークを切り替えられる（右上の月・太陽。最初は OS の設定に合わせ、選んだものを覚える）。フォントは client と同じ（Noto Sans JP・Roboto）。起動手順は「やりたいこと別の手順」の「画面でワークフローを組む」。

- `/admin` は、開発サーバー（または nginx）がエミュレーターへ中継する。エミュレーターに CORS の設定は要らない
- 作る: 「新しいワークフロー」（はじめの画面、または上部バーの「ワークフロー ▾」）で、ID・名前・サービス ID（SecuAiGent の「ワークスペース管理 → アシスタント」で接続サーバー「セキュア」を選ぶと出る「サービスID」に同じ値を入れると、このワークフローが呼ばれる。欄の下に書いてある）・ひな形（普通のチャット／下書き → 推敲／RAG チャット／根拠チェック付き RAG）を選ぶ
- はじめの手順: ワークフローを開くと、キャンバスの左上に「生成AI の接続先を選ぶ（Echo 以外）」「保存する」「試し実行で確かめる」「SecuAiGent から呼ぶ」を、済んだかどうか付きで出す。最後の項目は、保存後に最近の呼び出し（`/admin/executions`）を 5 秒ごとに見て、このワークフローが呼ばれたら済みにする。畳める・閉じられる（閉じたことはブラウザに覚える）
- サービス ID を調べる: 上部バーの「サービス ID を調べる」・サービス ID のチップ・はじめの画面から開く。サービス ID を入れると、使われる定義（エディター／設定ファイル／設定ファイルのひな形／既定）・定義のある場所・ワークフロー・ノードごとの VENDOR・MODEL_NAME と注意（既定で動く、設定ファイルより優先）を出す。登録済みのサービス ID の一覧（押すと調べる）、最近の呼び出し（既定で動いたものは警告の色）、SecuAiGent 側の入れ場所（画面・項目・DB の列）と定義を選ぶ順も出す
- 上部バー: ワークフローの切り替え、名前（その場で編集）、保存状態（保存済み／未保存の変更あり／未保存（新規））、サービス ID、検証・試し実行・保存（Ctrl/Cmd + S）
- ノードを足す: 左のパレット（検索でしぼれる）からドラッグする（クリックでも足せる）。線のない出口の「＋」、線のホバーの「＋」（線の途中に差し込む）、出口から線を引いて何もない所で離す、キャンバスの右クリック、からも足せる
- 線を引く: ノードの右の点（出口）から、次のノードの左の点（入口）へ引く。線には何が流れるか（「質問」「答え」「はい: 文章」など）と、流れる向き（矢印・動く点線）が出る
  - すでに線がある出口（または入口）から引き直すと、古い線を新しい線に置き換え、右下に知らせる（1 つの出口・入口に線は 1 本まで）
  - 引けない線（自分自身・輪になる・終了から出す・開始へ入れる）は、離した場所の近くに理由が出る
- 消す: 線・ノードにカーソルを置くと × が出る。右クリックのメニューでも消せる（Delete / Backspace も使える）。ノードを消すと、つながっていた線も消える。開始ノードは消せない（鍵の印と、右クリックで理由が出る）
- サイドパネル: ノードを選ぶと右に出る。「入力」「出力」「接続先」「詳細設定」の順に並ぶ
  - 生成AI の入力: 入力にする文章（既定は線でつながった前のノード）、指示、送る内容のプレビュー、「元の質問も渡す」「会話履歴を渡す」「添付ファイルを渡す」
  - 接続先: VENDOR をプルダウンで選ぶ（候補は `GET /admin/property-catalog` の `vendors`。生成AI は、アダプターが実行できる OpenAI・Azure OpenAI・Bedrock・Echo。検索は埋め込みとベクトル DB を別々に。`97` のような ID で書いた VENDOR も同じ候補として出る。候補にない VENDOR（VertexAI など）は、詳細設定で URL などを直す）。選んだ VENDOR に要る欄（URL・API キー・モデル名など）だけが既定値付きで出る。Echo は欄を出さず、ダミーの値を入れる
  - API キー・パスワード: 「環境変数」（既定）か「直接入力」を選ぶ。環境変数は、エミュレーターに設定された名前（`_API_KEY`・`_PASSWORD`・`_ENDPOINT`・`_DEPLOYMENT` で終わるもの。値は画面に来ない）から選べ、値が空の名前には注意が出る。一覧にない名前も打てる。保存済みで伏せた値（`********`）は「設定済み」と出し、「変更」で入れ直せる
  - 詳細設定: 接続先の欄以外のプロパティ（TEMPERATURE など）を、候補から足して書く
  - 終了の入力: 回答にするもの（前のノードの出力／上流の開始・生成AI／決まった文）
- 試し実行: 右上の「試し実行」で下からパネルが出る。質問に加えて、添付ファイル（1 件・20 MB まで）と会話履歴（ユーザー／アシスタントの発言）も入れられる。受け取る生成AI ノード（「添付ファイルを渡す」「会話履歴を渡す」）がなければ注意が出る。回答に画像説明があれば、回答の下に出る。質問を送ると、回答と、ノードごとの「受け取ったもの → 渡したもの」が動いた順に出る。記録のノード名を押すと、キャンバスでそのノードを選ぶ。未保存の変更があれば「保存して試し実行」になる。実行中・成功・失敗はノードの枠とバッジにも出る
- 通知は右下のトースト。エラーの理由に「ノード「…」」があれば、そのノードを赤く光らせ、「場所を表示」でそこへ移る
- 版 2 のワークフローは一覧に「開けません」と理由付きで出る（削除だけできる）
- 未保存の変更があると、移動・閉じる前に確認を出す
- 画面の検査コマンド: `npm run lint`・`npm run type-check`・`npm test`・`npm run build`
- 学習・削除・同期のノードは、まだない

### 検索 → 生成AI（RAG チャット）

`retrieval` があるサービスでは、質問を検索文字列として検索アダプタ（出力モード 1）を動かし、ジョブのディレクトリに RAG Context JSON を書かせる。そのあと、生成AIアダプタ（出力モード 1）の列 index 6 にそのパスを渡す。ログ（INFO）は次の順に並ぶ。

```
[…workflows.generative_ai] workflow step 1/2 retrieval: serviceId=…, columns=[(0, 'CHAR')], properties=[…]   ← 検索アダプタの入力（値は出さない）
[retrieval_adapter.controller] retrieval: queryChars=…, maxResult=…, outputFormat=RAG_CONTEXT_JSON_V1, vectorDb=…
[generative_ai_core.retrieval.runtime] core retrieval: provider=PostgreSQL, queryType=…, strategies=[…]       ← クエリの分類と検索戦略
[generative_ai_core.retrieval.postgresql_provider] postgresql retrieval: route=vector | hybrid
[generative_ai_core.retrieval.query_embedding] query embedding: provider=…, dimensions=…
[…runtime] core retrieval finished: ids=N, graphExpanded=…
[retrieval_adapter.controller] retrieval output written: format=RAG_CONTEXT_JSON_V1, ids=N, chars=…
[…workflows.generative_ai] workflow step 2/2 generative-ai: serviceId=…                                       ← ここから生成AIアダプタ
```

### 埋め込みアダプタのワークフロー（学習・削除・同期）

`adapter` を `embedding` にした定義は、埋め込みアダプタで server-local の学習・削除・同期を動かす。`operation` でどれをするかを選び、**学習・削除・同期のサービス ID を別々に登録する**（server-local は、学習・削除・同期のサービス名をインデックスごとに別々に持つ）。本物の Waha! の定義はどちらのリポジトリにもないため、server-local が読む出力の形（`file_service.py`・`waha_client.py`）から決めた。

- `operation: learn`（学習）
  - server-local の呼び出し: `file` スロットに学習するファイル、`splitLength`、`filepath`（参照元）
  - アダプタの動き: 出力モード 3（新規登録。既定）または 1（追加登録）で、分割してベクトルDB に保存する
  - outputfile: `"ファイル ID"<TAB>"パート ID"` をチャンクごとに 1 行（TSV。行は CRLF 区切り）
- `operation: delete`（削除）
  - server-local の呼び出し: `file` スロットにパート ID を 1 行ずつ書いたテキスト
  - アダプタの動き: 行 ID からファイル ID を引き、出力モード 2（削除）で消す
  - outputfile: 空
- `operation: sync`（同期）
  - server-local の呼び出し: `start`・`end`
  - アダプタの動き: アダプタは使わず、ベクトルDB の行（`ORDER BY fileid, id OFFSET start LIMIT end-start`）を読む
  - outputfile: `"パス"<TAB>"パート ID"<TAB>"ファイル ID"`（TSV。行は CRLF 区切り）

補足。

- **学習の入力**: `file` スロットのファイルを使う。スロットが空なら `filepath` のパスを読む（`SOURCE_ALLOWED_DIR` の中のファイルだけ。未設定なら失敗にする）。`splitLength` が空なら定義の `defaultSplitLength`（既定 1000）。アップロードされたファイルは、ベクトルDB のパスを `<filepath>/<ファイル名>` に直す（同期で server-local がファイル名と参照元を取り出せるようにするため）
- **同期の取り込み元**: アダプタが保存した行に入っているパス（学習時にアップロードか `filepath` で渡されたもの）だけ。ファイルサーバーなどの外部は探索しない。server-local は 1 回で抜けるため `start=0, end=100` の 100 行まで
- **削除**: ベクトルDB の行は PostgreSQL（`VDB_VENDOR=PostgreSQL(PGVector)`）のときだけ。移植元の削除は GraphRAG のスキーマを参照するため、なければ作ってから消す。Graph 書き込みを有効にした場合の注意は [generative-ai-adapter/README.md](../generative-ai-adapter/README.md) の「移植元と挙動を変えた点」
- `properties` は埋め込みアダプタのプロパティ名: `URL`・`API_KEY`・`MODEL_NAME`・`VENDOR`（`Echo` はキー不要の確認用）・`TENANT_ID`・`VDB_VENDOR`・`VDB_URL`・`VDB_USER_NAME`・`VDB_PASSWORD`・`VDB_DATABASE_NAME`・`VDB_TABLE_NAME`・`GRAPH_WRITE_ENABLED` など。`OUTPUT_DIR` はジョブごとに決めるため書けない

```json
{
  "services": {
    "learn-svc": {
      "adapter": "embedding", "operation": "learn", "defaultSplitLength": 1000,
      "properties": {"VENDOR": "Echo", "URL": "http://echo.invalid", "API_KEY": "echo", "MODEL_NAME": "echo",
        "TENANT_ID": "tenant-a", "VDB_VENDOR": "PostgreSQL(PGVector)", "VDB_URL": "secuaigent-onprem-db:5432",
        "VDB_USER_NAME": "secuaigent_onprem", "VDB_PASSWORD": "secuaigent_onprem_password", "VDB_DATABASE_NAME": "secuaigent_onprem",
        "VDB_TABLE_NAME": "docs"}
    }
  }
}
```

`sync-svc`・`delete-svc` は `operation` だけ変えて同じ `properties` にする。完全な例は [config/workflows.example.json](./config/workflows.example.json)。

### ストリームファイル（途中経過）

`execute` に `streamfilepath` があれば、その値をアダプタのプロパティ 42 に渡す。アダプタ（`ReasoningOutputSink`、移植元と同じ）が、推論の差分・ライブラリ生成の差分を届いた順に次の 1 行ずつ追記する。ジョブが終わったらエミュレーターが `completed`（失敗なら `error`）を書く。

```
data:{"type":"reasoning_delta","text":"差分"}
data:{"type":"library_title_delta","text":"差分"}
data:{"type":"completed"}
```

- ファイルは server-local が execute の前に作る。こちらは作らず、なければジョブを失敗にする（移植元アダプタと同じ）
- `STREAM_ALLOWED_DIR` があれば、execute の `streamfilepath` と、SecuAiGent の textData の `streamfilepath`（プロパティ 42 より優先される）の両方を、そのディレクトリの中に制限する
- **回答本文（`text_delta`）はストリームファイルに書かない**。移植元アダプタは本文を書かず（回答は出力ファイルだけ）、server-local も NAW 互換 SSE では本文を `outputfile` から確定時にまとめて送る
- `reasoning_delta` は、server-local の SSE（NAW 互換・旧形式）でそのまま届く。echo は動作確認用に、回答を 8 文字ずつ `reasoning_delta` として流す
- OpenAI・Azure は非ストリーミングで呼ぶため（移植元と同じ）、途中経過は出ない
- SecuAiGent では、推論・ライブラリ生成の差分がクラウドから届く（`createLibrary` を true にした textData を渡すと `library_title_delta`・`library_content_delta` も書かれる）

### LLM の接続先

`WAHA_WORKFLOWS_FILE` がないとき、`LLM_PROVIDER` で既定のワークフロー（出力モード 0）のアダプタ設定を作る。ファイルがあるときは、この値は使わない（ファイルの定義が優先）。

| `LLM_PROVIDER` | 動作 |
|---|---|
| `echo`（既定） | キー不要。アダプタの `Echo` プロバイダ。質問をそのまま回答として返す |
| `azure_openai` | アダプタの AzureOpenAI プロバイダ（chat completions を非ストリーミングで呼ぶ）。`AZURE_OPENAI_ENDPOINT`・`AZURE_OPENAI_API_KEY`・`AZURE_OPENAI_DEPLOYMENT` が必須（足りなければ起動時にエラー）。API バージョンは移植元の SDK の最新（`2025-01-01-preview`）で固定 |

### 環境変数

Docker では、公開ポート・認証キー・ストリームファイルの共有などを `onprem/docker-compose.yml` と `onprem/.env`（[onprem/README.md](../onprem/README.md)）で決める。

| 環境変数 | 既定値 | 説明 |
|---|---|---|
| `WAHA_AUTHKEY` | なし（必須） | `startsession` の `authkey` と照合する。server-local の `WAHA_AUTHKEY` と同じ値にする |
| `EXECUTE_WAIT_FOR_COMPLETION` | `true` | `true`: execute はジョブの完了まで応答しない。`false`: すぐ応答する。server-local の同期 API・学習は execute の後に「間隔 × 回数」（既定 2 秒 × 10 回）しか結果を待たないため、`false` で LLM が遅いと失敗する |
| `SOURCE_ALLOWED_DIR` | 未設定（`onprem/` の compose では、`/mnt/file-server`（サンプル文書）に設定済み） | 埋め込みの学習で `file` スロットが空のとき、`filepath` で渡されたパスを読んでよいディレクトリ。未設定だと `filepath` による学習は失敗にする（任意のファイルを読ませないため） |
| `STREAM_ALLOWED_DIR` | 未設定（Docker では `/app/data/stream-output`） | 設定すると `streamfilepath` をこのディレクトリの中だけに制限する。未設定だと、セッションを開ければ（authkey を知っていれば）任意の既存ファイルに追記できるため、ホストで動かすときも設定する |
| `SESSION_IDLE_TIMEOUT_SECONDS` | `3600` | この時間使われていないセッション（実行中のジョブがないもの）を、次の `startsession` で破棄する。server-local は失敗時に `endsession` を呼ばない経路がある（学習データの同期など）ため |
| `WAHA_WORKFLOWS_FILE` | 未設定 | サービス ID → ワークフローの JSON（上の「ワークフローの設定」）。空文字列は未設定。Docker では `/app/config/workflows.example.json` など |
| `WAHA_STUDIO_DIR` | 未設定 | ノードと線で組んだワークフローの保存先。設定すると管理用 API（`/admin/workflows`）が有効になる。空文字列は未設定。`WAHA_STUDIO_DATABASE_URL` と一緒に設定すると、DB への取り込み元になる |
| `WAHA_STUDIO_DATABASE_URL` | 未設定（`onprem/` の compose では `secuaigent-onprem-db` の `secuaigent_onprem`） | 設定すると、ワークフローの保存先を DB にし、管理用 API を有効にする（`postgresql://user:pass@host:port/db`）。空文字列は未設定。DB につながらなければ起動を失敗させる |
| `WAHA_STUDIO_DB_SCHEMA` | `waha` | DB 保存の表を置くスキーマ。英小文字・数字・`_` のみ |
| `LLM_PROVIDER` | `echo` | `WAHA_WORKFLOWS_FILE` がないときの既定。`echo` / `azure_openai` |
| `AZURE_OPENAI_ENDPOINT` / `AZURE_OPENAI_API_KEY` / `AZURE_OPENAI_DEPLOYMENT` | 空 | `azure_openai` のとき必須。デプロイ名は chat completions の URL のモデル名になる |
| `TIKA_SERVER_JAR` | Docker では `/opt/tika-server.jar`。ホストでは未設定 | Apache Tika のサーバーの jar。設定があると、旧形式の Office（`.doc`・`.xls`・`.ppt`）・RTF・HTML・EPUB・HWP など（専用のプロセッサが読まない形式）の取り出しに、必要になったとき（遅延起動）に起動して使う。未設定ならテキスト系の形式だけを自前で読む。詳細は [generative-ai-adapter の README](../generative-ai-adapter/README.md#apache-tika-の呼び方移植元との違い) |
| `TIKA_URL` | 未設定 | 別に起動してある Tika のサーバーを使う（起動しない）。`TIKA_SERVER_JAR` より優先 |
| `TIKA_HEAP` / `TIKA_PORT` / `TIKA_JAVA_COMMAND` | `256m` / `9998` / `java` | 起動する Tika の子の JVM のヒープ上限・待ち受けポート（`127.0.0.1`）・JRE のコマンド |
| `TIKA_START_TIMEOUT_SECONDS` / `TIKA_REQUEST_TIMEOUT_SECONDS` | `60` / `120` | 起動を待つ時間・1 回の取り出しの時間 |
| `LOG_LEVEL` | `INFO` | ログレベル |

## 開発

```bash
cd waha-emulator
uv sync
uv run pytest          # LLM は偽物か echo（HTTP はモック）。server-local との結合テストも含む
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

- `tests/test_studio_db_store.py`（ワークフローの DB 保存の実 DB テスト）は、`WAHA_STUDIO_TEST_DATABASE_URL` を設定したときだけ動く（未設定なら skip）。テストごとに `waha_test_<hex>` のスキーマを作って最後に消す。onprem の DB なら `WAHA_STUDIO_TEST_DATABASE_URL=postgresql://secuaigent_onprem:secuaigent_onprem_password@127.0.0.1:15432/secuaigent_onprem uv run pytest tests/test_studio_db_store.py`
- `tests/test_server_local_roundtrip.py` は、リポジトリの `secuaigent-server-local/` を読み込み、server-local の `WahaClient` とアプリ（SSE・同期 API）から ASGI でエミュレーターを呼ぶ。server-local の Waha! の呼び方が変わったら、ここで食い違いが分かる
- チャット 1 回でどの部品がどの順に動いたかのログの読み方と、Docker での通しの確認手順は [generative-ai-adapter/README.md](../generative-ai-adapter/README.md)

## 設計メモ

- API は `secuaigent-server-local/app/clients/waha_client.py`（移植元 `ServiceRunService` の移植）が使うものだけを、同じパス・パラメータ・応答で作っている
- `server/`・`secuaigent-server-local/` とは独立したプロジェクトで、コードは共有しない（テストだけ `secuaigent-server-local/` を読み込む）。生成AIアダプタだけは `../generative-ai-adapter/generative-ai-adapter` をパス依存で使う（core も一緒に入る）
- 経緯: 土台は Issue #274、アダプタの差し込みは #298（生成AIアダプタ。通常チャットと RAG 回答）・#300（埋め込みアダプタ。ベクトルDB は PostgreSQL + pgvector）・#299（検索アダプタ。RAG の前段に差し込める）。設計は [docs/issue-274](../docs/issue-274/)・[docs/issue-298](../docs/issue-298/)
- 管理用 API を作り変える前の状態には、タグ `waha-emulator-before-studio` で戻せる
