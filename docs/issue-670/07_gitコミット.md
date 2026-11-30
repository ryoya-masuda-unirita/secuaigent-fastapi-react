# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | ドキュメント 00〜07 | `docs/issue-670/` |
| 2 | 会話履歴の加工を core に移す | `server/app/core/llm_chat_support.py`・`server/app/services/message_service.py`・`server/app/services/llm_chat_service.py`・`server/tests/unit/test_message_service.py`・`server/tests/unit/test_llm_chat_service.py` |
| 3 | 埋め込みモデル名・`LEGACY_UNKNOWN` をまとめる | `server/app/services/message_service.py`・`server/app/repositories/feedback_learning_operation_guard_repository.py`・`server/tests/unit/test_embedding_selection_bedrock.py` |
| 4 | ページ応答を汎用型の継承にする | `server/app/schemas/pagination.py`・`server/app/schemas/*.py` |
| 5 | 動作確認・code-review.md | `docs/issue-670/` |

## 各コミットメッセージ案

```
#670 issue-670 ドキュメント 00〜07 を作成する
    - 対象・方針・ページ応答の汎用化の判断を書く
```

```
#670 issue-670 重複していた会話履歴の加工を llm_chat_support に移す
    - apply_additional_prompt・apply_library_instruction_to_last_user_turn・downgrade_system_turns_to_user を core に置く
    - message_service・llm_chat_service の複製を削除し、core の関数を呼ぶ
    - テストの呼び先を付け替える
```

```
#670 issue-670 埋め込みモデル名と LEGACY_UNKNOWN の定数を 1 か所にする
    - message_service は file_vectorization の AZURE_EMBEDDING_MODEL_NAME を使う
    - リポジトリの LEGACY_UNKNOWN はモデルの LEGACY_UNKNOWN_STATE を参照する
```

```
#670 issue-670 ページ応答を汎用の PagedResponse の継承にする
    - schemas/pagination.py に PagedResponse・PagedResponseWithPageCount を置く
    - 12 個のページ応答を継承に替える（OpenAPI の定義は変わらない）
```
