# code-review 結果

`/code-review medium 683` の結果。マージ前に直すべき不具合（🔴）はなし。移した 3 関数は中身が同一で、削除したシンボルの参照は残っておらず、`library_stream_router` との循環 import もない。ページ応答は項目の並びが保たれ、OpenAPI の型名はサブクラス名になる（変更前後の OpenAPI は `diff` で一致）。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `server/app/services/llm_chat_service.py` | ライブラリ生成時の「ライブラリ指示の前置き」と「system→user の降格」の順序が 2 サービスで逆（既存の挙動） | 対応しない |
| 2 | 🔵 提案 | `server/app/services/message_service.py` | 定数 1 つのために重い `core/file_vectorization` を import している | 対応しない |
| 3 | 🔵 提案 | `server/app/repositories/feedback_learning_operation_guard_repository.py` | `LEGACY_UNKNOWN` が `LEGACY_UNKNOWN_STATE` の別名として残る | 対応しない |
| 4 | 🔵 提案 | `server/tests/unit/test_message_service.py` | `apply_additional_prompt` のテストが 2 ファイルに重複した | 対応しない（後続に回す） |

## 詳細

### 1. 指示の前置きと降格の順序が 2 サービスで違う（🟡 注意）→ 対応しない

変更前からの挙動で、この PR では順序を変えていない（受入条件「API の応答は変わらない」）。2 サービスは移植元の別の処理に対応する。ルームのメッセージ送信は `getChatHistoryMessages` の createLibrary 分岐で、クライアントの履歴だけを降格してから今回の入力を足すため、指示は必ず今回の入力に付く。LLM チャット API は `buildSpringAiMessages` の `downgradeSystemToUser` に対応し、指示は元の user 発話に付く。順序を揃えるかは移植元の確認が要る挙動の変更なので、このリファクタリングの範囲外とした。

### 2. 重いモジュールからの定数の import（🔵 提案）→ 対応しない

`message_service` はもともと `pgvector_store`・`bedrock_embedding` を自分で import している。`file_vectorization` も起動時に `index_service`（`core/file_creation`・`core/file_deletion` 経由）から読み込まれる。そのため、新しく増える依存は実質的にない。Issue の指示（埋め込みモデル名を 1 か所の定数にする）どおり、移植元 `MessageService.EMBEDDING_MODEL_NAME` に当たる既存の定義を唯一の定義にした。チャット用の `llm_chat_support` は埋め込みの置き場として不自然なため、そこには移さない。

### 3. `LEGACY_UNKNOWN` の別名（🔵 提案）→ 対応しない

リポジトリは操作状態の定数（`CLOSED`・`RETRYABLE`・`RUNNING`・`SUCCEEDED`・`UNKNOWN`・`CLEANUP_PENDING`・`LEGACY_UNKNOWN`）を一続きで定義していて、`index_service` はそこからまとめて import している。1 つだけモデルの名前で参照すると読みにくくなる。文字列の重複がなくなったので、名前は揃えたまま残した。

### 4. テストの重複（🔵 提案）→ 対応しない（後続に回す）

`TestApplyAdditionalPrompt` が `test_message_service.py` と `test_llm_chat_service.py` の両方にある。別の worktree の #669 でテストの共通化が進んでいて、ぶつからないようにテストの変更は呼び先の付け替えだけにする指示だった。そのため今回はまとめなかった。#669 のマージ後に、`tests/unit/test_llm_chat_support.py` へ 1 つにまとめるのがよい。
