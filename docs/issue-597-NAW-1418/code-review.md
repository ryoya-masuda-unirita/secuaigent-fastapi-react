# code-review 結果

対象: PR #600（`develop...feature/issue-597-NAW-1418`）。移植元 `IndexController`・`FileService`・`OperationGuard` と突き合わせて自己レビューした。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `secuaigent-server-local/app/services/file_service.py` | 解除で `rollback` のあとにパートの ID を読むと、期限切れの属性を読みに行って失敗する | 対応済み |
| 2 | 🟡 注意 | `secuaigent-server-local/app/repositories/operation_guard_repository.py` | 移植元は別トランザクション（REQUIRES_NEW）でガードを書く。こちらはリクエストのセッションでコミットするため、未確定の変更が一緒に確定するおそれ | 対応済み（呼ぶ前に読み取りを終える） |
| 3 | 🟡 注意 | `secuaigent-server-local/app/services/file_service.py` | 操作ガード付き追加学習で、ジョブ依頼後に失敗するとガードが残り、同じ操作 ID は以後 409 になる | 対応しない（移植元と同じ仕様） |
| 4 | 🔵 提案 | `secuaigent-server-local/app/services/file_service.py` | `except Exception` で広く受けている | 対応しない |

## 詳細

### 1. 期限切れの属性を読む（🟡 注意）→ 対応済み
`_find_feedback_learning_part_ids` で、`session.rollback()` のあとにパートの ID を読んでいて `DetachedInstanceError` になった（テストで検出）。ID を取り出してから接続を手放すように直した。

### 2. ガードのコミットの範囲（🟡 注意）→ 対応済み
`begin` はリクエストのセッションでコミットする。呼び出し元（追加学習・削除の再試行版）は、どちらも先に読み取りを終えて `rollback` しているか、何も読んでいないため、ほかの変更は一緒に確定しない。`begin` の docstring に前提を書いた。`release` も先に `rollback` してから記録だけを消す。

### 3. 依頼後の失敗でガードが残る（🟡 注意）→ 対応しない
移植元と同じ。依頼したあとの失敗は Waha! 側で学習が済んでいるかもしれない（結果不明）ため、再実行させずに 409 で止め、クラウド側が照会（一覧の `operationId`）で結果を確かめる設計（NAW-1419）。

### 4. 広い例外の受け方（🔵 提案）→ 対応しない
移植元は `RuntimeException` を受ける。Python では Waha! のエラー・HTTP クライアントのエラーなどがまとまった基底を持たないため、`Exception` で受けて、依頼前なら 422 に包み、そうでなければそのまま投げ直している（握り潰さない）。入力不備の `BadRequestError` は 400 のまま先に投げ直す。

## 結論
🔴 致命的な指摘はない。
