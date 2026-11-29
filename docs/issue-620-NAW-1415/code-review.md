# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `client/src/hooks/use-training-data-detail.ts` | 一覧への反映失敗（`LocalLearningDeletionReflectionError`）は専用のトーストを出したうえで、`viaLocalServer` が汎用エラーのトーストも重ねて出す | 対応しない |
| 2 | 🔵 提案 | `client/src/components/features/admin/training-data/local-training-api.ts` | `listPendingDeletionIds` は `localStorage` が使えないブラウザーで例外になる | 対応しない |
| 3 | 🔵 提案 | `client/src/hooks/use-training-data-detail.ts` | 再試行ボタンの表示は描画のたびに `localStorage` を読み直す | 対応しない |

🔴 致命的な指摘はなし。

## 詳細

### 1. 反映失敗時のトーストの重複（🟡 注意）→ 対応しない

`viaLocalServer` は `ApiError`・`NotifiedError` 以外に汎用のエラートーストを出すため、反映失敗の専用トーストと 2 件出る。#601 で入れた削除処理の作り（専用トーストのあと独自の例外を投げる）とこのファイルの共通処理の組み合わせで起きるもので、直すには `local-server-call.ts` と `local-training-api.ts` の循環参照を避ける形で例外の扱いを見直す必要があり、本 Issue のスコープを越える。動作（削除・記録・再試行）には影響しない。

### 2. `localStorage` が使えない場合（🔵 提案）→ 対応しない

移植元 `pendingDeletionIds` も同じく `localStorage` を直接読む。途中経過をブラウザーに残す仕組み自体が `localStorage` 前提（#601 の `readDeletion`・`saveDeletion` も同様）のため、移植元に合わせた。

### 3. 描画のたびの読み直し（🔵 提案）→ 対応しない

移植元は signal の更新で再計算する。React では削除・再試行・一覧の再取得で状態が変わると再描画されるため、そのたびに読めば足りる。キーの走査は件数が小さく負荷は問題にならない。
