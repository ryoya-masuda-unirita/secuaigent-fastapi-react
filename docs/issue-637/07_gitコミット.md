# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | 設計ドキュメント | `docs/issue-637/00`〜`07` |
| 2 | 重複した messageId を 409 にする実装・テスト・README | `secuaigent-server-local/app/...`、`tests/test_duplicate_message_id.py`、`README.md` |
| 3 | 動作確認の記録 | `docs/issue-637/06`・`08` |
| 4 | レビュー結果 | `docs/issue-637/code-review.md` |

## 各コミットメッセージ案

```text
#637 issue-637 設計ドキュメントを作成
    - 00〜07 を作成（移植元の重複時の挙動の確認結果を含む）
```

```text
#637 issue-637 server-local で重複した messageId を 409 にする
    - 登録前に messageId の重複を確かめ、Waha! を呼ばずに 409 を返す
    - 登録時の一意制約違反（同時送信）も 409 にし、ログにスタックを出さない
    - テストと README の移植元との違いを追加
```
