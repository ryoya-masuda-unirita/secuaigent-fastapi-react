# waha-emulator

Waha!（ユニリタの ETL 製品）の `servicerun` API を真似る、Python（FastAPI）のサービス。Waha! 本体はこのリポジトリにも移植元にもないため、`secuaigent-server-local/` から SECURE アシスタントのチャットを通しで動かすときに、Waha! の代わりに置く。検証用の道具で、製品の一部ではない。

- 動かすと、server-local が呼ぶ API（セッション・アップロード・実行・結果・ダウンロード）に答える。中身は、ワークフローエディター（画面）でノードを線でつないで組んだワークフローで、移植した生成AIアダプタ・検索アダプタ・埋め込みアダプタを呼ぶ
- ワークフローは、オンプレの DB（`secuaigent-onprem-db` の `waha` スキーマ）だけに保存する（#652・#653）。チャット・RAG・学習・削除・同期のどれも、画面で組める
- 動作環境は Linux（Docker コンテナ）。ホストで直接動かしてもよい。セッションはメモリに持つ（再起動で消える）

読む人ごとの入り口:

| 読む人 | 読む場所 |
|---|---|
| 初めて動かす | 「まず動かす」→「やりたいこと別の手順」 |
| ワークフローを組む・設定を変える | 「リファレンス」 |
| 保守する・設計を知りたい | 「フォルダと画面・API の対応」「開発」と末尾の「設計メモ」 |

## まず動かす

ホストで単体起動し、`curl` で質問を 1 回通す。ワークフローは DB に置くため、先に onprem の DB を起動し、Echo（質問をそのまま返す。キー不要）の例を取り込む。

```bash
cd onprem && docker compose up -d secuaigent-onprem-db && cd ..   # ホストから 127.0.0.1:15432
cd waha-emulator
uv sync
WAHA_AUTHKEY=local-key WAHA_ADMIN_AUTH_KEY=local-admin-key-change-this-123456 \
WAHA_STUDIO_DATABASE_URL=postgresql://secuaigent_onprem:secuaigent_onprem_password@127.0.0.1:15432/secuaigent_onprem \
SECUAIGENT_ONPREM_DB_PASSWORD=secuaigent_onprem_password VECTOR_DB_SCHEMA=vector \
  uv run python -m uvicorn waha_emulator.main:app_factory --factory --port 8091 --no-access-log
```

別のターミナルで、例を取り込んでから質問を送る。

```bash
cd waha-emulator
uv run python scripts/import_legacy_workflows.py examples/echo --url http://127.0.0.1:8091   # 一度だけ

BASE=http://127.0.0.1:8091/WahaServer/servicerun/api
SID=$(curl -s "$BASE/startsession?authkey=local-key")        # セッション ID
echo 'こんにちは' > /tmp/question.txt
curl -s -F file=@/tmp/question.txt "$BASE/upload/question?sessionid=$SID"   # → OK
curl -s "$BASE/execute/any-service?sessionid=$SID"                          # → SUCCESS
curl -s "$BASE/download/outputfile?sessionid=$SID"                          # → {"answer":"こんにちは\n", ...}
curl -s "$BASE/endsession?sessionid=$SID"                                   # → OK
```

- `examples/echo/` は版 3 のワークフローの例（受け皿 `*` の Echo チャット・RAG・学習・同期・削除）。`any-service` は登録がないため、受け皿（サービス ID `*`）の Echo で動く
- 受け皿がなければ、登録のないサービス ID は `FAILURE: サービス ID「…」のワークフローが登録されていません` になる
- uvicorn のアクセスログは出さない（`startsession` のクエリの authkey がログに残るため）。止めるときは Ctrl+C
- `VECTOR_DB_SCHEMA=vector` は onprem の compose と同じ。付けないと移植元どおり `public` のテーブルを使い、compose のエミュレーターが学習した `vector` のテーブルが見えない

## やりたいこと別の手順

### Docker で server-local と通しで動かす

`onprem/` の compose で、server-local・エミュレーター・ベクトルDB をまとめて起動する。起動・停止、基本の質問の `curl`、認証キーの既定値は [onprem/README.md](../onprem/README.md) を参照。

- 接続先（`WAHA_URL`）・認証キー・ストリームファイルの共有（named volume `stream-output`）は設定済み
- 管理API専用の `WAHA_ADMIN_AUTH_KEY` は `onprem/.env` で必須。servicerun用の `WAHA_AUTHKEY` とは別の32文字以上の値にする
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
# エミュレーター（WAHA_STUDIO_DATABASE_URL は「まず動かす」と同じ）
mkdir -p secuaigent-server-local/data/stream-output
cd waha-emulator
uv sync
WAHA_AUTHKEY=local-key WAHA_ADMIN_AUTH_KEY=local-admin-key-change-this-123456 STREAM_ALLOWED_DIR=../secuaigent-server-local/data/stream-output \
WAHA_STUDIO_DATABASE_URL=postgresql://secuaigent_onprem:secuaigent_onprem_password@127.0.0.1:15432/secuaigent_onprem \
  uv run python -m uvicorn waha_emulator.main:app_factory --factory --port 8091 --no-access-log

# server-local（別のターミナル。secuaigent-server-local/.env で WAHA_URL=http://localhost:8091/、WAHA_AUTHKEY=local-key）
cd secuaigent-server-local
uv run alembic upgrade head   # 初回だけ。ホストで動かすときは SQLite のテーブルを先に作る
uv run python -m uvicorn app.main:app_factory --factory --port 8090
```

### 画面でワークフローを組む

ノードと線でワークフローを組む画面（`ui/`）を使う。`onprem/` の compose に入っているので、`docker compose up` だけで、エミュレーターと一緒に http://127.0.0.1:18092 に立ち上がる（手順は [onprem/README.md](../onprem/README.md)）。compose を使わずホストで動かすときは次のとおり。

```bash
# エミュレーター（「まず動かす」と同じ。WAHA_STUDIO_DATABASE_URL は必須）
cd waha-emulator
export WAHA_ADMIN_AUTH_KEY=local-admin-key-change-this-123456
WAHA_AUTHKEY=local-key WAHA_STUDIO_DATABASE_URL=postgresql://secuaigent_onprem:secuaigent_onprem_password@127.0.0.1:15432/secuaigent_onprem \
  uv run python -m uvicorn waha_emulator.main:app_factory --factory --port 8091

# 画面（別のターミナル）
cd waha-emulator/ui
npm install
WAHA_ADMIN_AUTH_KEY=local-admin-key-change-this-123456 npm run dev  # http://127.0.0.1:5174
```

使い方、API だけで保存する方法は、リファレンスの「ワークフローエディター（画面）」「ノードと線で組んだワークフロー（管理用 API）」を参照。

### 以前の設定ファイルの定義を DB に移す（一度きり）

以前の設定ファイル（サービス ID → アダプタの設定の JSON。`onprem/config/workflows.json` など）は読まなくなった（#653）。手元に残っていれば、版 3 のワークフローに変換して DB に入れる。エミュレーターを起動しておく。

```bash
cd waha-emulator
uv run python scripts/import_legacy_workflows.py ../onprem/config/workflows.json --dry-run   # 何が入るかを見る
WAHA_ADMIN_AUTH_KEY=... uv run python scripts/import_legacy_workflows.py ../onprem/config/workflows.json  # 保存する
```

| 設定ファイル | 版 3 のワークフロー |
|---|---|
| `default` | ID `default`・サービス ID `*`（受け皿） |
| `services` のチャット・RAG | 開始 →（検索 →）生成AI → 終了 |
| `services` の `adapter: embedding` | 開始 → 埋め込み → 終了 |
| キーが `*` で終わるひな形 | サービス ID も末尾 `*` のまま |

- 平文の `VDB_PASSWORD` は `${SECUAIGENT_ONPREM_DB_PASSWORD}` に置き換える。ほかの平文の秘密は `--secret-env NAME=環境変数名` で置き換え先を渡す（渡さなければ、その定義を飛ばす）
- 版 3 で表せない定義（`outputType: 2` の本文だけの出力・固定の `ragContextJson`）は、理由を出して飛ばす
- すでに同じ ID・サービス ID があるもの（409）は飛ばす。`--out DIR` で、保存せずに版 3 の JSON を書き出せる
- ディレクトリを渡すと、中の版 3 の JSON（`examples/echo/`・[onprem/workflows/bedrock/](../onprem/workflows/bedrock/)）をそのまま保存する

### 実際の LLM に切り替える

画面で、生成AI ノードの「接続先」の VENDOR を選ぶ（Azure OpenAI・OpenAI・Bedrock）。API キーは `${環境変数}` の参照で書き、値はエミュレーターの環境変数（onprem なら `onprem/.env`）に置く。Bedrock は、[onprem/README.md](../onprem/README.md) の「Bedrock で動かす」を参照。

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

### ワークフローの選び方（サービス ID の当て方）

`execute` のサービス ID を、DB のワークフローの `serviceIds` に次の順で当てる（#653）。

| 順 | 書き方 | 例 | 当たるサービス ID |
|---|---|---|---|
| 1 | 完全一致 | `kb-learn` | `kb-learn` だけ |
| 2 | 末尾 `*`（前の部分が長いもの優先） | `kb-learn-*` | `kb-learn-` で始まるもの。後ろ（接尾辞）が、ノードの接続の値の `{name}` に入る |
| 3 | `*` だけ（受け皿） | `*` | 1・2 に当たらないチャット。チャットのワークフローだけに書ける |
| - | どれにも当たらない | | 失敗（`FAILURE: サービス ID「…」のワークフローが登録されていません`） |

- 呼び出しの種類は、パラメータとスロットで見分ける: `start`・`end` があれば同期、`splitLength`・`filepath` があれば学習、`file` があって `question` がなければ削除、それ以外はチャット
- 当たったワークフローの種類（チャット・学習・同期・削除）と呼び出しの種類が違えば、失敗にする（例: 学習用のサービス ID をアシスタントに入れた）
- `{name}` を使うワークフローでは、接尾辞は英小文字・数字・`_` の 1〜40 文字。違うと 400（保存先のテーブル名になるため。`kb-learn-hr-dept` は 400 なので `kb-learn-hr_dept` にする）。`{name}` を使わないワークフローは、接尾辞を確かめない
- execute のたびに INFO で `Execute: …, kind=…, source=exact|prefix|catch-all|unregistered, pattern=…, workflowId=…` を出す。受け皿で動いたときは WARNING `Service ID not registered; running the catch-all workflow`、失敗するときは WARNING `Execute will fail` を出す
- どのサービス ID がどのワークフロー・モデルで動くかは、画面の「サービス ID を調べる」と、下の「サービス ID の解決（管理用 API）」で確かめられる。クラウド側との結びつきは [onprem/README.md](../onprem/README.md#サービス-id-とモデルの設定保存場所優先順位結びつき)

生成AI ノードは、本物の Waha! のジョブと同じ順序（`set_property` → `connect` → `set_column_information` → `set_view_name` → `before_execute` → `write`）で生成AIアダプタを 1 回動かす。アダプタが `OUTPUT_DIR/<ビュー名>` に書いた JSON（`{"answer": "...", "filepaths": [], "references": [], "imageExplanations": []}`）が答えになる。入力は次のようにアダプタへ渡す。

| 入力 | アダプタへの渡し方 |
|---|---|
| 送る文章（指示 ＋ 前のノードの出力） | 列 index 0（ユーザー・文字） |
| `attachmentfile` | 列 index 0（ユーザー・FILE）。「添付ファイルを渡す」で、資料がないときだけ |
| `history` | 列 index 4（会話履歴 Json・FILE）。「会話履歴を渡す」のときだけ |
| `textdata` | プロパティ 43（SecuAiGent textData JSON file path）。いつも渡す。`createLibrary`・`tools`・`accessToken` などはアダプタが解釈する |
| execute の `streamfilepath` | プロパティ 42（推論出力先ファイルパス） |
| 上流の検索ノードの資料 | 列 index 6（RAG Context JSON パス）。出力モード 1（RAG）で動かす |

アダプタは同期処理のため別スレッドで動かす。アダプタの失敗は `FAILURE: ノード「…」: 生成AIアダプタの実行に失敗しました: 理由` になる（理由はアダプタが秘密情報を伏せた文言）。

### サービス ID の解決（管理用 API）

サービス ID が呼ばれたら、どのワークフロー・どのモデルで動くかを返す（#635・#642・#653）。API キーなどの秘密は返さない（VENDOR と MODEL_NAME だけ）。

| API | 内容 |
|---|---|
| `GET /admin/service-ids/resolve?serviceId=…` | `source`（`exact`・`prefix`・`catch-all`・`unregistered`）、`pattern`（当たった登録。例 `kb-learn-*`）、`origin`（定義のある場所）、`workflowId`・`workflowName`・`kind`（`chat`・`learn`・`sync`・`delete`）、`models`（ノードごとの `node`・`role`・`vendor`・`model`）、`error`（接尾辞が不正・登録なしなど）、`notes`（受け皿で動く、登録なしで失敗する、などの注意）。受け皿はチャットとして当てる。空の serviceId は 400 |
| `GET /admin/service-ids` | 登録のあるサービス ID を書き方ごとに: `services`（完全一致）・`templates`（末尾 `*`）・`catchAll`（受け皿。0 か 1 件）。どれも上と同じ形 |
| `GET /admin/executions` | server-local から呼ばれた最近の実行（新しい順に 100 件まで。`at`・`serviceId`・`kind`（`chat`・`learn`・`sync`・`delete`）・`source`・`pattern`・`workflowId`・`workflowName`・`error`）。メモリに持つため、再起動で消える |

```bash
curl -s -H "X-Waha-Admin-Key: $WAHA_ADMIN_AUTH_KEY" \
  'http://127.0.0.1:18091/admin/service-ids/resolve?serviceId=my-chat'
```

### ノードと線で組んだワークフロー（管理用 API）

ノードと線で組んだワークフローを、管理用 API（`/admin/workflows`）で作成・更新・削除できる（Issue #520）。保存したワークフローは、再起動なしで、そのサービス ID の execute で動く。

- 保存先はオンプレの DB だけ（`WAHA_STUDIO_DATABASE_URL`・`WAHA_STUDIO_DB_SCHEMA` のスキーマ。既定 `waha`。#644・#652）。表（ワークフロー・サービス ID の一意制約・変更履歴）は起動時になければ作る。表の構成と DB クライアントでの確認は [onprem/README.md](../onprem/README.md#ワークフローの保存先db)
- 全エンドポイントで `X-Waha-Admin-Key` と `WAHA_ADMIN_AUTH_KEY` を照合する。UIはnginxまたはViteプロキシがヘッダーを付与する
- 秘密のプロパティ（名前が `API_KEY`・`PASSWORD`・`SECRET`・`TOKEN` で終わる）に平文を書くと 400。`${環境変数}` の参照だけを書く（`VENDOR` が `Echo` のノードの `API_KEY` はダミーのため平文でよい）
- サービス ID は、ワークフローどうしで重ねられない（409）

| API | 内容 |
|---|---|
| `GET /admin/workflows` | 一覧（`id`・`name`・`serviceIds`・`kind`） |
| `POST /admin/workflows` | 作成（201）。不正は 400、id・サービス ID の重複は 409 |
| `POST /admin/workflows/validate` | 保存せずに検証する |
| `POST /admin/workflows/migrate` | 保存先を変更せず版 3 を版 4 に変換する。`?target_version=5` 付きでは版 3・4 を版 5 に変換する |
| `GET /admin/workflows/{id}` | 取得（API キーなどは `********` に伏せる） |
| `PUT /admin/workflows/{id}` | 更新。`********` のままの値は、保存済みの値を引き継ぐ |
| `DELETE /admin/workflows/{id}` | 削除（204） |
| `POST /admin/workflows/{id}/run` | 試し実行（下の「保存形式」） |
| `GET /admin/property-catalog` | ノードに書けるプロパティ名の候補（生成AI・検索・埋め込み。秘密の名前に印）、VENDOR ごとの欄（`vendors`）、接続に使う環境変数の名前と値があるか（`envVars`。値は返さない）。画面の選択肢に使う |

#### 保存形式と旧版の移行

版 5 は実行順序の `control` 線だけを保存し、入力元を各ノードの `inputs` に保存する。たとえば `"inputs": {"text": {"nodeId": "start", "portId": "question"}}` は開始ノードの質問を文章として受け取る。版 3・4 は引き続き管理 API の入力として受け付ける。

保存済みの版 3・4 は、起動時に元の定義を検証して版 5 に変換する。保存時は元の定義と DB の現在値を比較し、一致する場合だけ行の更新と変更履歴の追記を同じトランザクションで行う。別の更新が先に行われたときは現在の定義を再取得し、最大 3 回まで再試行する。削除済み・競合が続く・不正な定義は上書きしない。既存の履歴とサービス ID はそのまま残る。複数ワークフローは個別に移行され、一括での全件ロールバックは行わない。

既存の定義に平文の秘密が含まれる場合、その値を新たな履歴へ複製しないため、DB は旧版のままにし、メモリ上だけ版 5 として扱う。この場合、一覧の該当項目に `migrationWarning` が付き、ログにも ID と移行未保存の警告を記録する。秘密値は警告に出さない。接続設定を環境変数参照に修正して保存すると版 5 が永続化される。

以下は互換性維持のための版 3 の説明。

旧定義は `version: 3` で書き、**線でつながった前のノードの出力が、そのまま次のノードに渡る**。利用者は `{{…}}` を書かない。

- 版 1 の鎖・版 2 の `{{ノードID.text}}` で値を渡す形式は #654 で読み込み・変換をやめた。保存先に残っていても起動は止めず、警告ログを出して読み飛ばす。削除後に新形式で作り直す。
- 学習・削除・同期は、埋め込みノード 1 つで組む（開始 → 埋め込み → 終了。#627）。下の「埋め込みのワークフロー」
- 失敗理由には、失敗したノードの名前が付く（例: `FAILURE: ノード「検索」: 検索アダプタの実行に失敗しました: …`）
- 試し実行（`POST /admin/workflows/{id}/run`。実行は 120 秒まで）の本文は、ワークフローの種類で変わる。server-local から呼ばれたときと同じスロット・パラメータに渡す
  - チャット: `question`（4000 文字まで）、`attachment`（`{"filename", "contentType", "data": base64}`。20 MB まで。`attachmentfile` になる）、`history`（`[{"role": "USER" か "ASSISTANT", "content": 文章}]`。50 件・1 件 4000 文字まで。`histories.json` になる。#640）
  - 学習: `file`（`attachment` と同じ形。`file` スロットになる）か `filepath`、`splitLength`
  - 同期: `start`・`end`
  - 削除: `partIds`（パート ID の配列。1 行に 1 つ書いた `file` スロットになる）
  - 完全一致・受け皿のサービス ID がなく、末尾 `*` だけなら `suffix`（接尾辞。必須）。最初のサービス ID の前の部分に付けたサービス ID として動く（受け皿も持つワークフローは、接尾辞がなければ受け皿として動く）
  - 応答は `{"output": …, "error": …, "steps": […], "serviceId": …}`。`steps` はノードごとの `inputs`（受け取ったもの）・`outputs`（渡したもの）。ノードが失敗しても 200 で、`error` と、失敗したノードまでの `steps` を返す

| ノード | `config` | 受け取るもの（入力） | 渡すもの（出力） |
|---|---|---|---|
| `start` | なし | server-local からの質問・添付ファイル・会話履歴・textData（学習・削除・同期では `file` スロットとパラメータ） | 質問（文章）。添付・会話履歴は生成AI のチェックで使う。textData は生成AI・検索にいつも渡る |
| `llm` | `instruction`（指示。空可）・`properties`（接続）・`includeQuestion`・`includeHistory`・`includeAttachment`（既定 false）・`source` | 文章（＋上流に検索があれば資料） | 答え（文章） |
| `retrieval` | `properties`（検索アダプターの接続。`VDB_*` など）・`source` | 文章（これで検索する） | 資料と、受け取った文章 |
| `branch` | `operator`（`contains`・`equals`・`empty`）・`value`（`empty` では書かない）・`source` | 文章 | 受け取った文章を、条件に合えば「はい」（`true`）、合わなければ「いいえ」（`false`）の線へ |
| `embedding` | `operation`（`learn`・`delete`・`sync`。必須）・`registerMode`（`new`・`add`。学習だけ。既定 `new`）・`defaultSplitLength`（学習だけ。既定 1000）・`properties`（埋め込みアダプタの接続） | server-local からの `file` スロット・パラメータ | 学習・同期は TSV、削除は空。終了がそのまま返す |
| `end` | `source` か `fixedText`（決まった文）のどちらか、または空（埋め込みのワークフローでは空だけ） | 文章 | 回答（server-local に返す JSON。埋め込みの結果はそのまま）。**複数置ける**（たどり着いた終了が回答になる） |

- **生成AI に送る文章**: `指示` と前から来た文章を空行でつなぐ（指示が空なら文章だけ）。`includeQuestion` が true のときは、`【元の質問】` と `【前のノードの出力】` の見出しで分けて送る（入力が開始ノードそのもののときは付けない）。`includeHistory`・`includeAttachment` が true のときだけ、会話履歴・添付ファイルも送る
- **添付ファイル**（#640）: 「添付ファイルを渡す」の生成AI に、server-local から来た添付（先頭 1 件）を渡す。扱いは移植元の生成AIアダプタと同じ
  - 画像は画像のまま LLM に送る（Bedrock・OpenAI・Azure OpenAI）。詳細設定の `IMAGE_EXPLANATION_MODE` を `1`（埋め込み画像）か `2`（ページ全体）にすると、画像を送らず、別の呼び出しで作った説明文を送り、回答の `imageExplanations` に説明が入る
  - 文書（PDF・Word・Excel・PowerPoint・テキストなど）は、文字を取り出して文章として送る（ファイルそのものは送らない）
  - 資料を使って答える生成AI（上流に検索がある）には渡さない。移植元のアダプタも、RAG Context JSON を使うときは添付を使わない
  - 検索・条件分岐・終了には渡らない（移植元の検索アダプタに、添付を受け取る列がない）
- **資料**: 線の上流に検索ノードがあれば、生成AI はその資料を引用資料にして RAG（出力モード 1）で答える。回答の `references` に引用元が入る。資料は線に沿って引き継がれる（根拠チェックの判定にも渡る）
- **`source`**: 線でつながった直前ではなく、それより前のノードの出力を入力にしたいときだけ書く。上流の `start`（質問）か `llm`（答え）の ID だけ書ける（後ろのノード・別の枝のノードは 400）
- **終了の回答**: 受け取った文章が生成AI の答えなら、その回答の JSON（引用元つき）をそのまま返す。それ以外（開始の質問、決まった文）は `{"answer": 文章, "filepaths": [], "references": [], "imageExplanations": []}` にする
- **`{name}`**: 生成AI・検索・埋め込みの接続の値に書くと、末尾 `*` のサービス ID で呼ばれたときの接尾辞に置き換わる（例: `VDB_TABLE_NAME` を `docs_{name}`）。`{name}` を使うワークフローは、サービス ID をすべて末尾 `*` にする（保存時は接尾辞 `x` で検証する）
- 生成AI は出力モード 0（回答の JSON）で動かし、答えの本文を取り出して次に渡す（`outputType` は書かない）
- 条件分岐の `value` は大文字小文字を区別せず、`contains`・`equals` は前後の空白を無視する
- 線は、条件分岐から出る 2 本に `sourceHandle`（`true`・`false`）を付ける。**合流（複数の線が入る）・並列・ループは作れない**。ノードは 50 個まで
- 埋め込みのあるワークフローは、開始・埋め込み・終了の 3 つだけ（ほかのノードと混ぜると 400）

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
- 作る: 「新しいワークフロー」（はじめの画面、または上部バーの「ワークフロー ▾」）で、ID・名前・サービス ID・ひな形（普通のチャット／下書き → 推敲／RAG チャット／根拠チェック付き RAG／学習／同期／削除）を選ぶ。サービス ID の欄の下に、SecuAiGent 側の入れ場所（チャットはアシスタントの「サービスID」、学習・同期・削除は学習先フォルダの「学習用・取得用・削除用サービスID」）と書き方（完全一致・末尾 `*`・受け皿 `*`）が出る
- はじめの手順: ワークフローを開くと、キャンバスの左上に「生成AI の接続先を選ぶ（Echo 以外）」「保存する」「試し実行で確かめる」「SecuAiGent から呼ぶ」を、済んだかどうか付きで出す。最後の項目は、保存後に最近の呼び出し（`/admin/executions`）を 5 秒ごとに見て、このワークフローが呼ばれたら済みにする。畳める・閉じられる（閉じたことはブラウザに覚える）
- サービス ID を調べる: 上部バーの「サービス ID を調べる」・サービス ID のチップ・はじめの画面から開く。サービス ID を入れると、当たり方（完全一致／末尾 */受け皿 */登録なし（失敗））・当たった登録・ワークフローと種類・ノードごとの VENDOR・MODEL_NAME と注意（受け皿で動く、登録なしで失敗する）を出す。登録済みのサービス ID の一覧（押すと調べる）、最近の呼び出し（失敗・受け皿で動いたものは警告の色）、SecuAiGent 側の入れ場所（画面・項目・DB の列）と当てる順も出す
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
  - 埋め込み: 何をするか（学習・同期・削除）、登録方法（新規登録・追加登録）と既定の分割文字数（学習だけ）、接続先（埋め込みの VENDOR と、ベクトル DB の VDB_VENDOR を別々に。Bedrock は Titan V1）
- 試し実行: 右上の「試し実行」で下からパネルが出る。学習・同期・削除のワークフローでは、学習するファイル・filepath・splitLength／start・end／削除するパート ID の欄を出し、結果の TSV を表で見せる（学習・削除は実際のベクトル DB を変えるため、送る前に確認を出す）。サービス ID が末尾 `*` なら接尾辞の欄も出る。チャットでは、質問に加えて、添付ファイル（1 件・20 MB まで）と会話履歴（ユーザー／アシスタントの発言）も入れられる。受け取る生成AI ノード（「添付ファイルを渡す」「会話履歴を渡す」）がなければ注意が出る。回答に画像説明があれば、回答の下に出る。質問を送ると、回答と、ノードごとの「受け取ったもの → 渡したもの」が動いた順に出る。記録のノード名を押すと、キャンバスでそのノードを選ぶ。未保存の変更があれば「保存して試し実行」になる。実行中・成功・失敗はノードの枠とバッジにも出る
- 通知は右下のトースト。エラーの理由に「ノード「…」」があれば、そのノードを赤く光らせ、「場所を表示」でそこへ移る
- 未保存の変更があると、移動・閉じる前に確認を出す
- 画面の検査コマンド: `npm run lint`・`npm run type-check`・`npm test`・`npm run build`

### 検索 → 生成AI（RAG チャット）

検索ノードは、受け取った文章を検索文字列として検索アダプタ（出力モード 1）を動かし、ノードの作業ディレクトリに RAG Context JSON を書かせる。後ろの生成AI ノードは、生成AIアダプタ（出力モード 1）の列 index 6 にそのパスを渡す。ログ（INFO）は次の順に並ぶ。

```
[…studio.nodes.retrieval] node retrieval: serviceId=…, vendor=…, model=…, columns=[(0, 'CHAR')], properties=[…]   ← 検索アダプタの入力（値は出さない）
[retrieval_adapter.controller] retrieval: queryChars=…, maxResult=…, outputFormat=RAG_CONTEXT_JSON_V1, vectorDb=…
[generative_ai_core.retrieval.runtime] core retrieval: provider=PostgreSQL, queryType=…, strategies=[…]       ← クエリの分類と検索戦略
[generative_ai_core.retrieval.postgresql_provider] postgresql retrieval: route=vector | hybrid
[generative_ai_core.retrieval.query_embedding] query embedding: provider=…, dimensions=…
[…runtime] core retrieval finished: ids=N, graphExpanded=…
[retrieval_adapter.controller] retrieval output written: format=RAG_CONTEXT_JSON_V1, ids=N, chars=…
[…studio.nodes.retrieval] node retrieval finished: contexts=N
[…studio.nodes.llm] node llm: serviceId=…, vendor=…, model=…, outputType=1, columns=[…]                       ← ここから生成AIアダプタ
```

### 埋め込みのワークフロー（学習・削除・同期）

埋め込みノード（`embedding`）は、埋め込みアダプタで server-local の学習・削除・同期を動かす（#300・#627）。`operation` でどれをするかを選び、**学習・削除・同期のワークフロー（サービス ID）を別々に作る**（server-local は、学習・削除・同期のサービス名をインデックスごとに別々に持つ）。本物の Waha! の定義はどちらのリポジトリにもないため、server-local が読む出力の形（`file_service.py`・`waha_client.py`）から決めた。

- `operation: learn`（学習）
  - server-local の呼び出し: `file` スロットに学習するファイル、`splitLength`、`filepath`（参照元）
  - アダプタの動き: `registerMode` が `new`（新規登録。出力モード 3。既定）か `add`（追加登録。出力モード 1）で、分割してベクトルDB に保存する
  - 結果: `"ファイル ID"<TAB>"パート ID"` をチャンクごとに 1 行（TSV。行は CRLF 区切り）
- `operation: delete`（削除）
  - server-local の呼び出し: `file` スロットにパート ID を 1 行ずつ書いたテキスト
  - アダプタの動き: 行 ID からファイル ID を引き、出力モード 2（削除）で消す
  - 結果: 空
- `operation: sync`（同期）
  - server-local の呼び出し: `start`・`end`
  - アダプタの動き: アダプタは使わず、ベクトルDB の行（`ORDER BY fileid, id OFFSET start LIMIT end-start`）を読む
  - 結果: `"パス"<TAB>"パート ID"<TAB>"ファイル ID"`（TSV。行は CRLF 区切り）

補足。

- **学習の入力**: `file` スロットのファイルを使う。スロットが空なら `filepath` のパスを読む（`SOURCE_ALLOWED_DIR` の中のファイルだけ。未設定なら失敗にする）。`splitLength` が空なら `defaultSplitLength`（既定 1000）。アップロードされたファイルは、ベクトルDB のパスを `<filepath>/<ファイル名>` に直す（同期で server-local がファイル名と参照元を取り出せるようにするため）
- **同期の取り込み元**: アダプタが保存した行に入っているパス（学習時にアップロードか `filepath` で渡されたもの）だけ。ファイルサーバーなどの外部は探索しない。server-local は 1 回で抜けるため `start=0, end=100` の 100 行まで
- **削除**: ベクトルDB の行は PostgreSQL（`VDB_VENDOR=PostgreSQL(PGVector)`）のときだけ。移植元の削除は GraphRAG のスキーマを参照するため、なければ作ってから消す。Graph 書き込みを有効にした場合の注意は [generative-ai-adapter/README.md](../generative-ai-adapter/README.md) の「移植元と挙動を変えた点」
- `properties` は埋め込みアダプタのプロパティ名: `URL`・`API_KEY`・`MODEL_NAME`・`VENDOR`（`Echo` はキー不要の確認用）・`TENANT_ID`・`VDB_VENDOR`・`VDB_URL`・`VDB_USER_NAME`・`VDB_PASSWORD`・`VDB_DATABASE_NAME`・`VDB_TABLE_NAME`・`GRAPH_WRITE_ENABLED` など。`OUTPUT_DIR` はジョブごとに決めるため書けない

例（学習。`examples/echo/kb-learn.json` と同じ）。同期・削除は `operation` だけ変え、`registerMode`・`defaultSplitLength` を書かない。

```json
{
  "version": 3, "id": "kb-learn", "name": "学習 kb-learn", "serviceIds": ["kb-learn"],
  "nodes": [
    {"id": "start", "type": "start", "position": {"x": 0, "y": 0}},
    {"id": "embed", "type": "embedding", "name": "埋め込み", "position": {"x": 300, "y": 0},
     "config": {"operation": "learn", "registerMode": "new", "defaultSplitLength": 1000,
       "properties": {"VENDOR": "Echo", "URL": "http://echo.invalid", "API_KEY": "echo", "MODEL_NAME": "echo",
         "TENANT_ID": "tenant-default", "VDB_VENDOR": "PostgreSQL(PGVector)", "VDB_URL": "secuaigent-onprem-db:5432",
         "VDB_USER_NAME": "secuaigent_onprem", "VDB_PASSWORD": "${SECUAIGENT_ONPREM_DB_PASSWORD}",
         "VDB_DATABASE_NAME": "secuaigent_onprem", "VDB_TABLE_NAME": "docs"}}},
    {"id": "end", "type": "end", "position": {"x": 600, "y": 0}}
  ],
  "edges": [{"source": "start", "target": "embed"}, {"source": "embed", "target": "end"}]
}
```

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

### 環境変数

Docker では、公開ポート・認証キー・ストリームファイルの共有などを `onprem/docker-compose.yml` と `onprem/.env`（[onprem/README.md](../onprem/README.md)）で決める。

| 環境変数 | 既定値 | 説明 |
|---|---|---|
| `WAHA_AUTHKEY` | なし（必須） | `startsession` の `authkey` と照合する。server-local の `WAHA_AUTHKEY` と同じ値にする |
| `WAHA_ADMIN_AUTH_KEY` | なし（必須、32文字以上） | `/admin` 専用の鍵。`WAHA_AUTHKEY` とは別のランダム値を設定し、UIのnginx/Viteと管理スクリプトに同じ値を渡す |
| `EXECUTE_WAIT_FOR_COMPLETION` | `true` | `true`: execute はジョブの完了まで応答しない。`false`: すぐ応答する。server-local の同期 API・学習は execute の後に「間隔 × 回数」（既定 2 秒 × 10 回）しか結果を待たないため、`false` で LLM が遅いと失敗する |
| `SOURCE_ALLOWED_DIR` | 未設定（`onprem/` の compose では、`/mnt/file-server`（サンプル文書）に設定済み） | 埋め込みの学習で `file` スロットが空のとき、`filepath` で渡されたパスを読んでよいディレクトリ。未設定だと `filepath` による学習は失敗にする（任意のファイルを読ませないため） |
| `STREAM_ALLOWED_DIR` | 未設定（Docker では `/app/data/stream-output`） | 設定すると `streamfilepath` をこのディレクトリの中だけに制限する。未設定だと、セッションを開ければ（authkey を知っていれば）任意の既存ファイルに追記できるため、ホストで動かすときも設定する |
| `SESSION_IDLE_TIMEOUT_SECONDS` | `3600` | この時間使われていないセッション（実行中のジョブがないもの）を周期的に破棄する。server-local は失敗時に `endsession` を呼ばない経路がある（学習データの同期など）ため |
| `UPLOAD_MAX_FILE_BYTES` | `52428800`（50 MiB） | servicerunで1ファイルに許可する最大byte数。超過時は413を返し、スロットを変更しない |
| `UPLOAD_MAX_SESSION_BYTES` | `104857600`（100 MiB） | 1セッションの全スロットに保持するアップロードの合計上限。超過時は413を返す |
| `WAHA_STUDIO_DATABASE_URL` | なし（必須。`onprem/` の compose では `secuaigent-onprem-db` の `secuaigent_onprem`） | ワークフローの保存先の DB（`postgresql://user:pass@host:port/db`）。未設定・空文字列なら起動を失敗させる。DB につながらなくても起動を失敗させる |
| `WAHA_STUDIO_DB_SCHEMA` | `waha` | DB 保存の表を置くスキーマ。英小文字・数字・`_` のみ |
| `WORKFLOW_DB_LOCK_TIMEOUT_MS` | `5000` | ワークフローDBのロック待ち上限（ミリ秒）。超過時は管理APIが503を返す |
| `WORKFLOW_DB_STATEMENT_TIMEOUT_MS` | `30000` | ワークフローDBのSQL実行上限（ミリ秒）。起動DDLを含む全操作に適用する |
| `SECUAIGENT_ONPREM_DB_PASSWORD`・`BEDROCK_API_KEY`・`AZURE_OPENAI_*` など | なし | ノードの接続に `${名前}` で書く値（DB には秘密を保存しない）。画面の「環境変数」の候補には、`_API_KEY`・`_PASSWORD`・`_ENDPOINT`・`_DEPLOYMENT` で終わる名前が出る |
| `VECTOR_DB_SCHEMA` | `public`（onprem の compose では `vector`） | アダプタがベクトルのテーブルを置くスキーマ |
| `TIKA_SERVER_JAR` | Docker では `/opt/tika-server.jar`。ホストでは未設定 | Apache Tika のサーバーの jar。設定があると、旧形式の Office（`.doc`・`.xls`・`.ppt`）・RTF・HTML・EPUB・HWP など（専用のプロセッサが読まない形式）の取り出しに、必要になったとき（遅延起動）に起動して使う。未設定ならテキスト系の形式だけを自前で読む。詳細は [generative-ai-adapter の README](../generative-ai-adapter/README.md#apache-tika-の呼び方移植元との違い) |
| `TIKA_URL` | 未設定 | 別に起動してある Tika のサーバーを使う（起動しない）。`TIKA_SERVER_JAR` より優先 |
| `TIKA_HEAP` / `TIKA_PORT` / `TIKA_JAVA_COMMAND` | `256m` / `9998` / `java` | 起動する Tika の子の JVM のヒープ上限・待ち受けポート（`127.0.0.1`）・JRE のコマンド |
| `TIKA_START_TIMEOUT_SECONDS` / `TIKA_REQUEST_TIMEOUT_SECONDS` | `60` / `120` | 起動を待つ時間・1 回の取り出しの時間 |
| `LOG_LEVEL` | `INFO` | ログレベル |

## フォルダと画面・API の対応

`waha_emulator/` の直下に、ワークフロー全体を扱う `workflows/` と各ノードを実装する `nodes/` を置く。HTTP の入り口は `admin/` と `servicerun/` に分ける。

| フォルダ・ファイル | 画面・API | 内容 |
|---|---|---|
| `servicerun/router.py` | Waha! の servicerun API（server-local が呼ぶ） | 窓口。サービス ID からワークフローを選び、ジョブを動かす |
| `servicerun/sessions.py`・`jobs.py`・`stream_file.py` | 同上 | セッション・スロット、ジョブ（別タスクで動かす）、ストリームファイル |
| `servicerun/executions.py` | `GET /admin/executions`（サービス ID を調べる → 最近の呼び出し） | 最近の呼び出しの記録 |
| `admin/router.py` | 管理用 API（`/admin/…`。画面 `ui/` が呼ぶ） | ワークフローの作成・取得・更新・削除・検証・試し実行、候補、サービス ID の解決 |
| `workflows/service.py` | ワークフロー（画面の上部バー・保存・試し実行） | 作成・更新・削除・試し実行と、サービス ID → ワークフロー |
| `workflows/service_ids.py` | サービス ID を調べる | サービス ID の当て方（完全一致・末尾 `*`・受け皿）と、呼び出しの種類 |
| `workflows/flow.py`・`validation.py` | ワークフローの保存形式（版 3〜5） | 定義の検証（項目・線のつなぎ方・サービス ID） |
| `workflows/engine.py` | ワークフローを動かす | 開始から線をたどり、ノードを順に動かす |
| `nodes/start.py` | ノード「開始」 | server-local から来たものを受け取る |
| `nodes/llm.py` | ノード「生成AI」 | 生成AIアダプタを動かす |
| `nodes/retrieval.py` | ノード「検索」 | 検索アダプタを動かす |
| `nodes/branch.py` | ノード「条件分岐」 | 「はい」「いいえ」の線に分ける |
| `nodes/embedding.py` | ノード「埋め込み」（学習・削除・同期） | 埋め込みアダプタを動かす |
| `nodes/end.py` | ノード「終了」 | server-local に返す回答を作る |
| `workflows/context.py` | - | ワークフローの入出力・ノードの間で渡すもの・試し実行の記録 |
| `workflows/properties.py` | サイドパネルの「接続先」「詳細設定」 | 接続のプロパティの検証（`${環境変数}`・`{name}`） |
| `workflows/catalog.py` | `GET /admin/property-catalog` | 接続先・詳細設定の候補 |
| `workflows/db_store.py` | - | DB（`waha` スキーマ）への保存 |
| `scripts/import_legacy_workflows.py` | - | 以前の設定ファイルの定義を、版 3 にして DB に入れる（一度きり） |
| `examples/echo/` | - | 版 3 のワークフローの例（Echo） |

## 開発

```bash
cd waha-emulator
uv sync
uv run pytest          # LLM は偽物か echo（HTTP はモック）。server-local との結合テストも含む
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

- テストは、DB の代わりにメモリ上の保存場所（`tests/fake_store.py` の `MemoryStore`）にワークフローを入れて動かす。`running_emulator(workflows=[…])`（`tests/conftest.py`）で、Echo の受け皿以外のワークフローを入れられる
- `tests/test_studio_db_store.py`（ワークフローの DB 保存の実 DB テスト）は、`WAHA_STUDIO_TEST_DATABASE_URL` を設定したときだけ動く（未設定なら skip）。テストごとに `waha_test_<hex>` のスキーマを作って最後に消す。onprem の DB なら `WAHA_STUDIO_TEST_DATABASE_URL=postgresql://secuaigent_onprem:secuaigent_onprem_password@127.0.0.1:15432/secuaigent_onprem uv run pytest tests/test_studio_db_store.py`
- `tests/test_server_local_roundtrip.py` は、リポジトリの `secuaigent-server-local/` を読み込み、server-local の `WahaClient` とアプリ（SSE・同期 API）から ASGI でエミュレーターを呼ぶ。server-local の Waha! の呼び方が変わったら、ここで食い違いが分かる
- チャット 1 回でどの部品がどの順に動いたかのログの読み方と、Docker での通しの確認手順は [generative-ai-adapter/README.md](../generative-ai-adapter/README.md)

## 設計メモ

- API は `secuaigent-server-local/app/clients/waha_client.py`（移植元 `ServiceRunService` の移植）が使うものだけを、同じパス・パラメータ・応答で作っている
- `server/`・`secuaigent-server-local/` とは独立したプロジェクトで、コードは共有しない（テストだけ `secuaigent-server-local/` を読み込む）。生成AIアダプタだけは `../generative-ai-adapter/generative-ai-adapter` をパス依存で使う（core も一緒に入る）
- 経緯: 土台は Issue #274、アダプタの差し込みは #298（生成AIアダプタ。通常チャットと RAG 回答）・#300（埋め込みアダプタ。ベクトルDB は PostgreSQL + pgvector）・#299（検索アダプタ。RAG の前段に差し込める）。ワークフローを「ノードを線でつないだもの」（DB 保存）だけにしたのは #653（#627・#652）。設計は [docs/issue-274](../docs/issue-274/)・[docs/issue-298](../docs/issue-298/)・[docs/issue-653](../docs/issue-653/)
- 管理用 API を作り変える前の状態には、タグ `waha-emulator-before-studio` で戻せる


### ノード仕様の変更・追加

`waha_emulator/nodes/` の各モジュールに、設定の検証・ポート・実行をまとめた `SPEC` がある。新しい種類はここで定義し、`nodes/__init__.py` の `NODES` に登録する。グラフの保存や実行順は共通側が担当する。

ポートを変更したら、このディレクトリで `uv run python -m scripts.generate_node_ports` を実行し、生成された JSON を含めてコミットする。オンプレの Compose では UI と API を同じソースからビルドするため、UI はこの生成物を使用する。CI は `--check` で差分を検出する。
