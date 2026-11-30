# generative-ai-adapter

Waha!（ユニリタの ETL 製品）に組み込む、生成AI・検索・埋め込みのアダプタの Python 移植（Issue #298・#299・#300）。
アダプタは**サーバーではなくライブラリ**。`waha-emulator/`（Waha! の代わりのサービス）のワークフローから import して、Waha! の呼び方（`set_property` → `connect` → `before_execute` → `write`）のまま呼ぶ。

- 移植元は `secuaigent/generative-ai-adapter/`（Java。`generative-ai-core`・`generative-ai-adapter`・`embedding-adapter`・`retrieval-adapter` の 4 プロジェクト）。移植元の構造・判断の根拠は [docs/issue-298](../docs/issue-298/)
- 実際の LLM には接続しない自動テストが付いている（HTTP はモック）

読み手別の入口:

- 初めて動かす: 「開発」→「Docker で server-local → エミュレーター → アダプタを通して確かめる」
- 動きを追う・保守する: 「チャット 1 回でどの部品がどの順に動いたかを見る」「実 DB での確認」
- 設計を知る: 「構成」以降（プロバイダ・埋め込み・検索・Tika・Bedrock の拡張・移植元との違い）

## 開発

uv のワークスペース（このディレクトリがルート）。

```bash
cd generative-ai-adapter
uv sync
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
uv run mypy generative-ai-core && uv run mypy generative-ai-adapter && uv run mypy retrieval-adapter && uv run mypy embedding-adapter   # tests に同名の conftest.py があるため別々に実行する
```

- docstring は NumPy 形式（日本語。`Parameters`・`Returns`・`Raises`）。ruff の D ルール（numpy）を `pyproject.toml` で有効にしている
- テストは、移植元の Java のテスト（`src/test`）のうち今回の範囲に当たるものを移したもの。各テストファイルの先頭に、どの Java のテストを移したかを書いている
- 実際の LLM には接続しない。OpenAI・Azure・SecuAiGent の HTTP は `respx` でモックする

## Docker で server-local → エミュレーター → アダプタを通して確かめる

起動・停止と認証の詳細は [onprem/README.md](../onprem/README.md) を参照する。以下はリポジトリのルートから始める例。オンプレの PostgreSQL はワークフローの保存にも使い、エミュレーターには compose の `WAHA_STUDIO_DATABASE_URL` と `WAHA_STUDIO_DB_SCHEMA` が設定されている。

```bash
cd onprem
docker compose up -d --build
docker compose ps             # 全サービスが healthy になるまで待つ
```

エミュレーターのワークフローは DB に保存される。**初回はワークフローを登録する必要がある。** 確認用の Echo チャットを追加するには、http://127.0.0.1:18092 を開き「新しいワークフロー」から「普通のチャット」を選ぶ。ID とサービス ID をともに `adapter-echo` とし、生成AI ノードの接続先を `Echo` にして保存する（既存 ID と重なる場合は別の名前を使う）。開始から生成AI と終了まで実行線をつなぎ、質問・会話履歴・付加情報と回答はそれぞれ対応する入口・出口をデータ線でつなぐ。線のない入力はアダプタに渡らない。ひな形の配線は保存前に確認でき、画面の「試し実行」では各ノードの入出力を見られる。

空の DB にサンプル一式を登録する方法は [onprem/README.md の「まず動かす」](../onprem/README.md#まず動かす) を参照。例には、登録のないチャットを受けるサービス ID `*` と学習・検索の定義が含まれる。既存のサービス ID と競合した項目は取り込まれないため、既存 DB では結果を確認する。版 3 の定義はエミュレーター再起動時に版 4 へ移行される（平文の秘密がある場合の扱いは [waha-emulator/README.md](../waha-emulator/README.md) を参照）。

次は、画面で `adapter-echo` を登録し、既定のポートと認証キーを使う例。メッセージ ID は再利用すると 409 になるため、送信のたびに新しくする。

```bash
# onprem/ で実行。既定以外の認証キーを設定した場合は変更する
message_id="$(uuidgen | tr '[:upper:]' '[:lower:]')"
curl -N -H "X-SERVER-AUTH-KEY: onprem-local-key" \
  -F "textData={\"assistantId\":\"adapter-echo\",\"messageId\":\"${message_id}\",\"userInput\":\"こんにちは\",\"historyMessages\":[{\"type\":\"USER\",\"content\":\"前の質問\"},{\"type\":\"ASSISTANT\",\"content\":\"前の回答\"}]};type=application/json" \
  http://localhost:18090/api/messages/content

# ログと、server-local と共有する途中経過ファイルを見る
docker compose logs waha-emulator
docker compose exec waha-emulator ls /app/data/stream-output
```

Echo は質問を回答にする。SSE の `message_content` に結果が入り、途中経過は環境や接続先により異なる。ストリームファイルの名前は応答のメッセージ内容 ID に対応し、リクエストの `messageId` とは別。ファイルは Docker の共有 volume にある。

RAG は「RAG チャット」のひな形で検索 → 生成AI を組み、検索ノードのベクトル DB 接続と学習済みデータを用意する。固定の RAG Context JSON や回答本文だけの出力は、この画面のワークフローでは設定できない。詳細は [waha-emulator/README.md](../waha-emulator/README.md) の「検索 → 生成AI（RAG チャット）」を参照。

Azure OpenAI や Bedrock を使う場合は、生成AI ノードの「接続先」で VENDOR・URL・モデル・API キーを設定する。秘密は DB に平文で保存せず、`onprem/.env` の値を `${AZURE_OPENAI_API_KEY}` や `${BEDROCK_API_KEY}` のように参照する。Azure の URL とデプロイ名も環境変数参照を使える。`onprem/.env` の値を変更したら `onprem/` で `docker compose up -d waha-emulator` を実行してコンテナへ反映し、ワークフローを保存する。具体的な設定例は [onprem/README.md](../onprem/README.md) と [onprem/.env.example](../onprem/.env.example) にある。

## チャット 1 回でどの部品がどの順に動いたかを見る

`LOG_LEVEL=INFO`（既定）で `docker compose logs waha-emulator` を見る。次はログの**形式を示す例**（`…` は省略箇所）で、セッション ID や列・件数は実行ごとに変わる。

```text
[waha_emulator.servicerun.router] Session started: sessionId=…
[waha_emulator.servicerun.router] File uploaded: sessionId=…, slot=question, …
[waha_emulator.servicerun.router] Execute: sessionId=…, serviceId=adapter-echo, kind=chat, source=exact, pattern=adapter-echo, workflowId=adapter-echo, params=…
[waha_emulator.studio.nodes.llm] node llm: serviceId=adapter-echo, vendor=Echo, model=echo, outputType=0, columns=…, properties=…
[generative_ai_adapter.app] beforeExecute: vendor=Echo, …
[generative_ai_adapter.controller] controller ready: provider=Echo, model=echo, outputType=0, …
[generative_ai_adapter.app] write: route=chat, outputType=0
[generative_ai_adapter.controller] executeLLM: messages=…
[generative_ai_core.chat.runtime] core chat: provider=Echo, messages=…, tools=…, outputMode=…
[generative_ai_adapter.controller] output written: chars=…
[waha_emulator.servicerun.jobs] Job succeeded: sessionId=…, serviceId=adapter-echo
[waha_emulator.servicerun.router] Session ended: sessionId=…
```

`node llm` は、接続された入力をアダプタの列とプロパティに割り当てた結果を記録する。RAG の場合は、その前に `waha_emulator.studio.nodes.retrieval` の `node retrieval` が出て、生成AI の `outputType=1`・`write: route=rag`・`executeLLMWithContext` が続く。入力不足では `RAG input deficiency` が出る。途中経過の `reasoning_delta` や完了イベントは SSE／共有 volume のファイルでも確認できる。

## 実 DB での確認

自動テストは DB に接続しない（偽の接続）。実 DB で確かめるには、`onprem/secuaigent-onprem-db` のイメージ（pgvector + PGroonga + Apache AGE）を使う。

```bash
docker build -t secuaigent-onprem-db onprem/secuaigent-onprem-db
docker run -d --name secuaigent-onprem-db-test -e POSTGRES_DB=secuaigent_onprem -e POSTGRES_USER=secuaigent_onprem \
  -e POSTGRES_PASSWORD=secuaigent_onprem_password -p 127.0.0.1:35432:5432 \
  -v "$PWD/onprem/secuaigent-onprem-db/init:/docker-entrypoint-initdb.d:ro" secuaigent-onprem-db
```

接続先（環境変数）:

- `VDB_URL=127.0.0.1:35432`
- `VDB_USER_NAME=secuaigent_onprem`
- `VDB_PASSWORD=secuaigent_onprem_password`
- `VDB_DATABASE_NAME=secuaigent_onprem`
- `VDB_TABLE_NAME=<テーブル名>`
- `VDB_VENDOR=PostgreSQL(PGVector)`

ベクトルのテーブルを置くスキーマは環境変数 `VECTOR_DB_SCHEMA`（既定は移植元どおり `public`。onprem の compose は `vector`）。拡張（`vector` 型・PGroonga）は `public` に作るので、`search_path` は変えない。

検索の実 DB 確認用テストは「検索アダプタ」の節を参照。

## 構成

uv のワークスペース。移植元と同じ 4 つの分け方で、4 つとも移植済み。

| ディレクトリ | パッケージ | 役割 |
|---|---|---|
| `generative-ai-core/` | `generative_ai_core` | Waha! に依存しない共通 runtime |
| `generative-ai-adapter/` | `generative_ai_adapter` | 生成AIアダプタ本体 |
| `embedding-adapter/` | `embedding_adapter` | 埋め込みアダプタ本体 |
| `retrieval-adapter/` | `retrieval_adapter` | 検索アダプタ本体 |

- `generative-ai-core/`
  - 含むもの: chat・RAG・画像説明、プロバイダ（OpenAI・Azure OpenAI・SecuAiGent など）、ネットワーク（プロキシ・SSL・タイムアウト）、ファイル前処理（テキスト・画像・PDF・Word・Excel・PowerPoint）、埋め込み（embedding）、ベクトルDB（vector）、Graph Candidate の取り込み（graphrag の ingestion・bootstrap）
  - 移植範囲: chat・provider・network・media・embedding・vector・graphrag（ingestion・bootstrap）。検索側（retrieval・検索で使う graphrag）は #299
- `generative-ai-adapter/`: Waha! の生成AIアダプタ本体。通常チャット（出力モード 0・2）と RAG 回答（その他）を core に任せ、`RetrievalAnswer` の JSON を書く。移植したが、ログ出力先・HTTP クライアントの互換部分・Office/PDF の薄い層は除く
- `embedding-adapter/`: Waha! の埋め込みアダプタ本体（#300）。入力ファイルを core の前処理でテキストにして分割し、ベクトルDB（PostgreSQL + pgvector / Azure AI Search）に保存・削除する。Graph 書き込みが有効なら、Graph Candidate（LLM で候補を抽出して AGE グラフに書く）も行う。詳細は「埋め込みアダプタ」
- `retrieval-adapter/`: Waha! の検索アダプタ本体（#299）。質問からベクトル・ハイブリッド（PGroonga）・Graph RAG（AGE）で検索し、`LEGACY_TSV`（出力モード 0）か `RAG_CONTEXT_JSON_V1`（出力モード 1）で書く。core の `retrieval` に任せる。Docs は docs/issue-299

**ワークスペースにした理由**: core と adapter を別パッケージ（移植元の Maven プロジェクトと同じ依存の向き: adapter → core）にしたまま、`uv run pytest` で複数のパッケージのテストを一度に動かせる。

- エミュレーターは adapter・retrieval・embedding の 3 つをパス依存（`../generative-ai-adapter/<各ディレクトリ>`）で入れる。core はそれらの依存として一緒に入る
- Docker ビルドは、ルートをビルドコンテキストにして各パッケージをイメージへコピーする（`waha-emulator/Dockerfile`）

### Waha! 固有の部分の置き換え

| 移植元（Waha!） | Python 版 |
|---|---|
| 番号付きプロパティ（`PropertyIds`） | 同じ番号の `PropertyIds` と文字列の値で `App.set_property(id, value)` へ渡す |
| `ColumnData[]`・`ColumnInformation[]` | `generative_ai_adapter.waha` の `ColumnData`・`ColumnInformation`（ロールは index。下記） |
| 出力ファイル（`OUTPUT_DIR/<ビュー名>`） | 同じ。エミュレーターがジョブごとの一時ディレクトリに作り、読んで `outputfile` にする |
| 推論の途中経過ファイル（プロパティ 42） | 同じ。`ReasoningOutputSink` が `data:{"type":"reasoning_delta","text":"…"}` を追記する |
| `LoggerConfig`（`WAHA_GENERATIVE_AI_LOG_*` のファイル出力） | 標準の `logging`（INFO）。出力先はエミュレーターが決める |
| Apache Tika・Spring AI | 簡易な MIME 判定とテキスト読み込み、`httpx` による chat completions の直接呼び出し（詳細は docs/issue-298/03） |

列の index の意味は移植元と同じ: 0 ユーザー、1 システム、2 アシスタント、3 ファイルパス、4 会話履歴 Json、5 コンテクスト、6 RAG Context JSON パス。

## プロバイダ

`VENDOR`（プロパティ 30）ごとの動作。

- `0` OpenAI: `{URL}/v1/chat/completions` を非ストリーミングで呼ぶ（`Authorization: Bearer`）。推論の途中経過は出ない
- `1` AzureOpenAI: `{URL}/openai/deployments/{モデル名}/chat/completions?api-version=2025-01-01-preview`（`api-key`）
- `5` SecuAiGent: クラウドの `POST {URL}/api/llm/chat`（multipart + SSE）
  - `API_KEY` は loginKey（`/auth/login-key` で JWT を取る）、`Tenant ID` は `X-Tenant-ID`
  - 推論・ライブラリ生成の途中経過を受け取る。tools・textData に対応
- `2` Anthropic・`3` VertexAI・`4` GoogleAIStudio: 移植元と同じく「未対応」の理由付き失敗（`UNSUPPORTED_PROVIDER_CAPABILITY`）
- `97` Bedrock（Python 版だけ）: Bedrock Mantle の Anthropic 形式の入口 `{URL}/v1/messages` を非ストリーミングで呼ぶ。**移植元にない拡張**（「移植元にない拡張」の節）<!-- bedrock-ext -->
  - 認証は `Authorization: Bearer` と `anthropic-version`。`x-api-key` は付けない（Mantle が両方あると拒否するため）
  - `URL` は `https://bedrock-mantle.<リージョン>.api.aws/anthropic`、`API_KEY` は Bedrock API key、`MODEL_NAME` は `anthropic.claude-haiku-4-5` など
  - RAG の回答・検証の返答は、コードフェンスや前後の説明文があっても、中の JSON を取り出して読む（Claude は JSON をフェンスで包んで返すため）
- `99` Echo（Python 版だけ）: キーなし。質問をそのまま回答にし、8 文字ずつ `reasoning_delta` も流す。確認用

## 埋め込みアダプタ（`embedding-adapter/`、#300）

移植元の `embedding-adapter`（Waha! の「生成AI学習」アダプタ）の Python 移植。生成AIアダプタと同じく**ライブラリ**で、エミュレーターのワークフローから Waha! の呼び方のまま使う。

```text
set_property → connect(出力モード) → set_column_information → set_view_name → before_execute → write(レコード) → after_execute
```

出力モード（`connect`）:

- `0` テキスト出力: 分割した本文を TSV（`OUTPUT_DIR/<ビュー名>`）に書くだけ。ベクトルDB には書かない
- `1` VDB追加登録: 分割したチャンクごとに埋め込みを作り、ベクトルDB に追加。テーブルは作らない
- `3` VDB新規登録: 1 と同じ。テーブルがなければ作る（あれば消さずに追記する）
- `2` VDB削除: ID 列のファイル ID に紐づく行を、ベクトルDB から削除する

- 列は ID（文字）・入力ファイル（FILE）・分割文字数（DECIMAL_NUMBER）の 3 つ。分割は「行を足していき、分割文字数を超えたら区切る」移植元どおり
- TSV の 1 行は `"入力ファイルのパス"<TAB>"本文"<TAB>"ベクトルDB の行 ID（パート ID）"<TAB>"ファイル ID"`。ファイル ID は、ファイルごとにアダプタが採番する UUID
- 入力ファイルの前処理は core の media（テキスト・画像・PDF・Word・Excel・PowerPoint）。画像説明（プロパティ 32）は core の chat で行う
- プロパティ番号・名前は `embedding_adapter.constants.PropertyIds`（移植元の `properties.xml` と `App#setProperty` の case と同じ番号）
- Python 版だけの追加は、`VENDOR=97`（Bedrock）と `VENDOR=99`（Echo。キーなしで動く確認用の埋め込みで、文字列から決まる 1536 次元の単位ベクトルを返す）

### 移植元と挙動を変えた点

- **削除のテナント ID**: 移植元は、Graph candidate 用の接続設定からだけテナント ID を受け取る。そのため Graph 書き込みが無効だと、削除（テナント必須）が必ず失敗する。Python 版は、埋め込みの接続設定（プロパティ 3）で補う（`CoreDelegatingVectorStoreService.use_tenant_id_if_unset`）
- **Graph の取り込みテナント**: 移植元は、取り込みのテナントを `tenant-default` に固定している（`IngestionCoreMapper`）。削除はプロパティ 3 のテナントで GraphRAG 側を消すため、Graph 書き込みを有効にするときはプロパティ 3 を `tenant-default` にしないと、GraphRAG 側の行が残る（移植元どおり）
- **削除に必要な GraphRAG のスキーマ**: 移植元は削除のたびに GraphRAG のスキーマ（`graphrag_s02`）を参照するが、スキーマを作るのは Graph 書き込みが有効な取り込みだけ。エミュレーターの削除ワークフローが事前に作る（アダプタ自体は移植元どおり）
- **JDBC**: psycopg 3 で接続する（自動コミット）。移植元の Spring・Azure SDK・Tika・POI・PDFBox は、Python の標準的な手段に置き換えた（差は docs/issue-300/03）
- **PowerPoint の画像説明（ページ全体）**: Python に描画の手段がなく `RENDERING_FAILURE` にする（埋め込み画像の説明は動く）

## 検索アダプタ（retrieval-adapter, #299）

RAG チャットは「検索 → 生成AI」の順に 2 つのアダプタを動かす（本物の Waha! のジョブで 2 つを並べるのと同じ）。エミュレーターは、定義に `retrieval` があるサービスで、次のように動かす。

1. 検索アダプタを出力モード 1 で動かし、RAG Context JSON をジョブのディレクトリに書かせる
2. そのパスを、生成AIアダプタの列 index 6 に渡す（`RAG_CONTEXT_JSON_ALLOW_ROOT` もジョブのディレクトリ）

検索の種類:

- **ベクトル**（既定）: PostgreSQL（pgvector）。`public.<テーブル>` を `embedding <=> クエリ` の近い順に読む
- **ハイブリッド**（プロパティ 47 = `1`。PostgreSQL のみ）
  - ベクトル検索に PGroonga の全文検索を RRF（順位の統合）でまとめ、プロバイダ LLM でリランクする。プロパティ 53 = `0` でリランクは無効
  - PGroonga の拡張・インデックス・実行計画が揃わなければ失敗する（ベクトルだけの成功にしない）
- **Graph RAG**（プロパティ 45 = `1`。PostgreSQL のみ）: `graphrag_s01`・`graphrag_s02` と AGE の graph が揃っているか読み取りで確かめ、AGE で前後のチャンク・業務上の関係を広げる
- **Azure AI Search**（VDB プロバイダ 0）: 移植元のマッパーの都合で、プロパティ 31 = `0`（Azure AI Search）は検索プロバイダが未対応になる。移植元と同じ。core の Azure AI Search 検索は、`AzureOpenAI` を渡すテストで確認している

その他:

- クエリの埋め込みは、プロパティ 30（OpenAI・AzureOpenAI・SecuAiGent）の埋め込み API。**Python 版だけ** `99`（Echo）は、HTTP なしの擬似ベクトル（文字 2-gram のハッシュ。同じ文章は同じベクトル）で、キーなしで動かせる
- 動かして理解する手順（Docker の `onprem/secuaigent-onprem-db` を使う）と、チャット 1 回のログの読み方は [docs/issue-299/08_動作確認.md](../docs/issue-299/08_動作確認.md) と [waha-emulator/README.md](../waha-emulator/README.md)
- 実 DB の確認用テスト（通常は skip。`onprem/secuaigent-onprem-db` と同じ構成の DB が必要）: `SECUAIGENT_RETRIEVAL_REAL_DB=127.0.0.1:15432 uv run pytest generative-ai-core/tests/test_retrieval_real_postgres.py`
- 旧設定の `NAW_RETRIEVAL_REAL_DB` も使用できる。両方が設定されている場合は `SECUAIGENT_RETRIEVAL_REAL_DB` を使う。

## Apache Tika の呼び方（移植元との違い）

入力ファイルのテキスト抽出で、移植元は Apache Tika を使う。Python からは Java のライブラリを直接呼べないため、呼び方が変わる（#482）。

- **Tika の入れ方**
  - 移植元（Java）: 依存ライブラリ（jar）としてアダプタに組み込む（`generative-ai-core/pom.xml` の `spring-ai-tika-document-reader`）
  - Python 版: Tika のサーバー（3.1.0 の jar）と JRE を、`waha-emulator` の Docker イメージに入れる。jar はビルドのときに取得し、固定した SHA-512 で検証する（実行時のダウンロードはしない）
- **動く場所**
  - 移植元: アダプタと同じプロセスの中（Waha! のプロセス）
  - Python 版: 同じコンテナの中の子プロセス。コンテナ（デプロイの単位）は増やさない
- **呼び方**
  - 移植元: Java のメソッド呼び出し（`AutoDetectParser#parse`）
  - Python 版: HTTP。`PUT http://127.0.0.1:9998/tika`（`Accept: text/plain`、`Content-Type` に判定済みの MIME、`Content-Disposition` にファイル名）
- **起動**
  - 移植元: アダプタの起動と一緒
  - Python 版: 初めて必要になったときに起動する（遅延起動）。すでに応答する Tika があれば、起動せずにそれを使う。子プロセスが落ちたら、次の呼び出しで起動し直す。エミュレーターの終了時に止める
- **設定**
  - 移植元: `TextCoreMediaProcessor#parseContext`（OCR なし・埋め込み画像は読み飛ばす）
  - Python 版: 環境変数 `TIKA_SERVER_JAR`（jar を起動）・`TIKA_URL`（既存のサーバーを使う）。どちらもなければ Tika を使わない（下の「Tika を使わないとき」）。`TIKA_HEAP` などは [waha-emulator の README](../waha-emulator/README.md#環境変数)
- **失敗**
  - 移植元: `RuntimeException`（すべて `PARSER_FAILURE`）
  - Python 版: core の `CoreMediaPreprocessingResult` の失敗。ファイルの問題は、未対応の形式（415）が `UNSUPPORTED_MIME`、解析できない文書（そのほかの 4xx）が `CORRUPT_FILE`。Tika 側の障害（起動できない・応答しない・5xx・設定が不正）は `PARSER_FAILURE`

**Tika を使う対象**は、移植元の `TextCoreMediaProcessor` と同じ。次を除くすべて。

- 画像
- `.pdf`・`.docx`・`.pptx`・`.xlsx`（それぞれ専用のプロセッサが読む）
- MIME が `application/octet-stream` のもの。移植元と同じく、どのプロセッサも受け持たず `UNSUPPORTED_MIME` になる

つまり、`.doc`・`.xls`・`.ppt`・RTF・HTML・EPUB・HWP などが Tika に渡る。

**入れるコンテナ**は `waha-emulator`（`waha-emulator/Dockerfile`）だけ。アダプタはこのコンテナのプロセスの中で動くため。

- `onprem/docker-compose.yml` も、同じ Dockerfile からビルドする
- `secuaigent-server-local` は、Waha! にファイルを渡すだけでテキスト抽出はしないため、入れない
- 本物の Waha! には入れない（移植元の Java 版アダプタが、すでに Tika を組み込んでいる）
- クラウド側の `server/` は、同じ方式で Tika を使っている（#469。`server/app/core/tika_client.py`、`server/Dockerfile`）。移植元の `server/` も `TikaService` で Tika を使っている

**Tika を使わないとき**（`TIKA_SERVER_JAR`・`TIKA_URL` がどちらもない。core 単体のテストなど）: `TextCoreMediaProcessor` は Tika を使わず、テキスト系の MIME だけを自前のデコード（HTML はタグを除く）で読む。旧形式の Office や RTF などは `UNSUPPORTED_MIME` になる。

**移植元との差**（Tika 3.1.0 の jar を実際に動かして確かめた）:

- **OCR**: 移植元は OCR をしない。Python 版は、Tika の設定ファイルで `TesseractOCRParser` を除外して同じにする（コンテナに `tesseract` は入れない）
- **埋め込み画像**: 移植元は、埋め込みの画像を読み飛ばす（`EmbeddedDocumentExtractor`）。Tika のサーバーの設定では再現できなかった。画像のパーサーを除外しても、本文に `[image: ]` と埋め込みのファイル名（`image1.png` など）が出る。画像の中の文字は出ない（OCR なし）
- **`embedding-adapter/tika-config.xml`**: 移植元の中で、この設定ファイルを読み込む箇所が見つからなかったため、再現しない
- **失敗のコード**: 上のとおり、ファイルの問題を `UNSUPPORTED_MIME`・`CORRUPT_FILE` に分ける（移植元はすべて `PARSER_FAILURE`）
- **MIME の判定**
  - 移植元は Tika が判定する。Python 版は先頭のバイト・拡張子・中身で判定する（`detect_mime_type`）
  - RTF（先頭の `{\rtf`）と EPUB（ZIP の先頭＋拡張子 `.epub`）を判定に足した。足さないと、RTF は `text/plain`、EPUB は `application/zip` と判定され、Tika が RTF・EPUB として読まない
  - **Tika を使わない環境では、RTF・EPUB は `UNSUPPORTED_MIME` になる**（RTF は、これまでは制御語がそのまま本文に入っていた）
  - `.hwp` など、ほかの形式の判定は足していない
- **呼び出しの条件**: Tika に渡すときは、必ず判定済みの MIME を `Content-Type` に付ける（付けないと、200 で本文が空になることがある）

## 移植元にない拡張（Bedrock、#436）

移植元の Anthropic は「未対応」のスタブで、Bedrock のコードもない。Azure OpenAI の代わりに社内側から Bedrock を直接呼べるよう、Echo と同じ「Python 版だけのプロバイダ」として `Bedrock`（ID 97）を足した。

- 本体は `generative-ai-core/src/generative_ai_core/provider/clients/bedrock.py` の 1 ファイル。接続先ごとの違い（URL・認証のヘッダー）は、その中の `request_target` に集めてある
- OpenAI 系と同じ作りで、RAG のプロンプト・回答の解析・検証は `openai_compatible.py` の共通の関数を使う
- 既存のファイルに足したのは、`model.py`・`factory.py`・`vendor.py` の数行だけ。足した行には `bedrock-ext` の目印がある
- **未対応（スコープ外）**: 通常 chat の tools、ストリーミング

### 埋め込み（学習・検索のベクトル化）の Bedrock（#439）

Claude には埋め込みモデルがないため、回答の生成とは別に、Bedrock の Titan の埋め込みを呼ぶ実行器を足した。これも Python 版だけの拡張（ID は同じ `97`）。

- 本体は `generative-ai-core/src/generative_ai_core/embedding/bedrock.py` の 1 ファイル。学習用（埋め込みアダプタ）と質問用（検索アダプタ）の両方がこれを使う。接続先ごとの違い（URL・認証）は `request_target` に集めてある
- **接続先が回答の生成と別。** 回答の生成は Bedrock Mantle（`https://bedrock-mantle.<リージョン>.api.aws/anthropic`）だが、Mantle には埋め込みの入口がない。埋め込みは Bedrock Runtime の InvokeModel を呼ぶ。Bedrock API キーは同じものを使える
  - `URL` は `https://bedrock-runtime.<リージョン>.amazonaws.com`
  - `MODEL_NAME` は `amazon.titan-embed-text-v1`
- **次元数は 1536 で固定**（ベクトル DB のテーブルの `vector(1536)`）
  - Titan G1（V1）は 1536 次元で合う
  - **Titan V2（`amazon.titan-embed-text-v2:0`）は 1024・512・256 次元で合わず、使えない。** 返ったベクトルが 1536 次元でなければ、保存・検索の前に `DIMENSION_MISMATCH` で失敗にする。V2 を使うには、テーブルの次元数を設定にする別の変更が要る
- Titan G1 は英語に最適化されており、日本語の社内文書の検索の質は低い可能性がある
- 既存のファイルに足したのは、次の数行だけ（`bedrock-ext` の目印つき）
  - `embedding/factory.py`・`retrieval/query_embedding.py`
  - 埋め込みアダプタの `constants.py` と `service/embedding.py`
  - 検索アダプタの `constants.py`

### 消す手順

移植元が Bedrock に対応したときも、まずこれで外す。

1. `clients/bedrock.py` と `generative-ai-core/tests/test_bedrock_transport.py` を削除する
2. `embedding/bedrock.py` と `tests/test_bedrock_embedding.py` を削除する（埋め込みの拡張の分）
3. `grep -rn "bedrock-ext" generative-ai-adapter/ waha-emulator/ onprem/ .gitignore` で見つかった行を削除する（`generative-ai-adapter/` だけでも全部見つかる）。テストの関数（`bedrock-ext` のコメントを含むもの）は、関数ごと削除する
4. この節と、「プロバイダ」の `97` Bedrock の行、`onprem/` の Bedrock の設定（`config/`・README の節）を削除する
5. 移植元の実装に置き換えるなら、それを移植し、`factory.py` の分岐をそちらに向ける。ワークフロー定義は `VENDOR` の値を変えるだけで済む

手順を実行して元の状態に戻ることは、実際に取り除いて既存のテストが全件通ることで確かめた（`docs/issue-436/08_動作確認.md`）。
