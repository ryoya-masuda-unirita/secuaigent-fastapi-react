# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `server/tests/unit/test_password_mismatch_store.py` | 「ロック時間を過ぎた失敗は数えない」テストは、判定の変更後は「2 番目に新しい失敗が古いのでロックしない」というログインの規則で通っている | 対応しない |
| 2 | 🔵 提案 | `server/tests/unit/test_password_mismatch_store.py` | docstring「ロック時間内の件数に数える」が旧判定の言い方のまま | 対応しない |
| 3 | 🔵 提案 | `server/app/core/password_mismatch_store.py` | 再設定用の `is_locked_out`・`record_failure_and_check_lockout` はログイン側を呼ぶだけの薄い関数 | 対応しない |

## 詳細

### 1. 期間外の失敗のテストの意味（🟡 注意）→ 対応しない

期待値（期間外の失敗だけではロックしない、新しい 1 件を足してもロックしない）は新しい判定でも正しい。移植元の判定と同じ挙動を確かめているので、そのまま残す。

### 2. docstring の言い方（🔵 提案）→ 対応しない

振る舞い（ログインの失敗も再設定のロックに数える）は正しく、スコープを広げないため据え置く。

### 3. 薄い関数（🔵 提案）→ 対応しない

移植元も `PasswordResetAttemptService.isLockedOut` が `LoginAttemptService.isLockedOut` を呼ぶ構成で、呼び出し側から再設定の判定だと読めるよう残す。

🔴 致命的な指摘はなし。
