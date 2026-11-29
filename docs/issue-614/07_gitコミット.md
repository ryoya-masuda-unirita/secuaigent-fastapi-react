# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 一式 | `docs/issue-614/*` |
| 2 | 上限判定の追加とテスト | `server/app/services/message_service.py`・`room_service.py`・`server/tests/integration/test_messages.py`・`test_rooms.py` |
| 3 | code-review.md | `docs/issue-614/code-review.md` |

## 各コミットメッセージ案

```
#614 issue-614 docs 一式を作成する
    - 00〜08 を作成する
```

```
#614 issue-614 メッセージ作成・ルーム作成でもクレジット上限を判定する
    - create_message・create_room の先頭で enforce_within_quota を呼ぶ
    - 上限到達時に 429 を返し、作成しないことを結合テストで確かめる
```
