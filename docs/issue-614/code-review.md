# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `server/app/services/message_service.py` | 判定をアシスタント・ルームの検証より先にしたため、不正なアシスタント ID や他人のルーム指定でも上限到達中は 400/403/404 ではなく 429 になる | 対応しない |
| 2 | 🔵 提案 | `server/tests/integration/test_rooms.py`・`test_messages.py` | 上限到達を作るヘルパーが `test_files.py` の `_exceed_quota` と同じ内容で 3 ファイルに分かれている | 対応しない |

## 詳細

### 1. 判定の順序（🟡 注意）→ 対応しない

移植元 `MessageService.createMessage`・`RoomService.createRoom` も先頭で `enforceWithinQuota` を呼んでおり、同じ順序にした。テナント単位の判定でリソースの存在を漏らすものでもない。

### 2. テストヘルパーの重複（🔵 提案）→ 対応しない

各ファイルのフィクスチャ（テナント・プラン ID）に閉じた小さな関数で、共通化は既存の `test_files.py` も触ることになりスコープ外のため。必要になれば conftest への集約を別 Issue で行う。

## 確認したこと

- ルームを作る箇所は `RoomService.create_room` と `MessageService._resolve_room`（`create_message` から呼ぶ）の 2 つで、どちらも判定の後にある
- 既存の作成テスト（契約なしテナント）は判定をすり抜けてすべて成功する
- 追加テストはモックせず DB の実データで 429 と「作られていないこと」を確かめている
