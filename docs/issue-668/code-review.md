# code-review 結果

`/code-review`（medium、`origin/develop...feature/issue-668`）を実行した。正しさの不具合・CLAUDE.md の規約違反は検出されなかった。

確認された点:

- 削除したメソッド（`AssistantRepository.create`・`update`、`IndexRepository.create`・`update`、`MessageFeedbackRepository.find_by_ids_and_tenant_id`、`PgVectorStoreClient.ensure_table`）は、`server/app`・`server/tests` のどこからも（モック経由も含めて）呼ばれていない
- `add_rows` は今も `_create_table` を呼び、ロック・トランザクション・400 の扱いは同じ。書き換えたテストはその経路を通る
- 操作ガードの SQL は、全て `_TABLE`（`feedback_learning_operation_guards`）から名前を取り、生成される SQL は変わらない
- `asyncio_mode = "auto"` とセッション単位の既定ループのため、`event_loop` fixture と `@pytest.mark.asyncio` の削除は安全。`__init__.py` があるため、`sys.path.insert` なしでも `app` を import できる

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔵 提案 | `docs/issue-461/*` | 過去の Issue の設計メモに、削除した `ensure_table` の記述が残る | 対応しない |

## 詳細

### 1. 過去の Issue の設計メモに `ensure_table` が残る（🔵 提案）→ 対応しない

`docs/issue-461/` は #461 当時の設計・動作確認の記録であり、その時点の実装を書いたものとして残すのが正しい。後から書き換えると記録としての意味がなくなるため、変更しない。
