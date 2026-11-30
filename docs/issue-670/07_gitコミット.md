# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | ドキュメント 00〜07 | `docs/issue-670/` |
| 2 | 会話履歴の加工と定数（埋め込みモデル名・`LEGACY_UNKNOWN`）を 1 か所にまとめる（同じファイルにまたがるため 1 コミットにした） | `server/app/core/`・`server/app/services/`・`server/app/repositories/`・`server/tests/unit/` |
| 3 | ページ応答を汎用型の継承にする | `server/app/schemas/pagination.py`・`server/app/schemas/*.py` |
| 4 | 動作確認・code-review.md | `docs/issue-670/` |

## 各コミットメッセージ案

```
#670 issue-670 ドキュメント 00〜07 を作成する
    - 対象・方針・ページ応答の汎用化の判断を書く
```

```
#670 issue-670 重複していた会話履歴の加工と定数を 1 か所にまとめる
    - apply_additional_prompt・apply_library_instruction_to_last_user_turn・downgrade_system_turns_to_user を core/llm_chat_support に置く
    - message_service・llm_chat_service の複製を削除し、core の関数を呼ぶ
    - message_service は file_vectorization の AZURE_EMBEDDING_MODEL_NAME を使う
    - リポジトリの LEGACY_UNKNOWN はモデルの LEGACY_UNKNOWN_STATE を参照する
    - テストの呼び先を付け替える
```

```
#670 issue-670 ページ応答を汎用の PagedResponse の継承にする
    - schemas/pagination.py に PagedResponse・PagedResponseWithPageCount を置く
    - 12 個のページ応答を継承に替える（OpenAPI の定義は変わらない）
```
