# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔵 提案 | `client/src/components/features/admin/training-data/training-data-files-view.tsx` | 参照表示の現在値は `toSplitLength` の数値（例: `1000`）をそのまま出し、プリセット名（中）にしない | 対応しない |
| 2 | 🔵 提案 | `client/src/components/features/admin/training-data/training-data-files-view.tsx` | 空ファイル選択時の分割長の破棄をローカルに限った（移植元はローカル専用画面のため常に破棄） | 対応しない |
| 3 | 🔵 提案 | `client/src/routes/admin/training-data/training-data-detail.test.tsx` | 移植元 BF-05 のローカル新規追加のテストを足していない | 対応しない |

## 詳細

### 1. 参照表示の現在値の書式（🔵 提案）→ 対応しない

移植元も `toSplitLength(file.chunkSize) ?? (file.chunkSize || null)` をそのまま表示している。ローカル用サーバーは分割長を返さないため、現行 API では常に「不明」になり、数値が出る場面はない。移植元に合わせた。

### 2. 空ファイル選択時の破棄をローカルに限定（🔵 提案）→ 対応しない

React の一覧画面はクラウドとローカルで共通のため、クラウドの挙動を変えないよう `isLocal` を条件にした。クラウドは差し替えなしでも分割長を変えられる既存仕様で、選んだ値を捨てる理由がない。

### 3. ローカル新規追加のテスト（🔵 提案）→ 対応しない

PC の追加は別ダイアログで、参照表示の条件（既存ファイルの編集）に入らない。スマートフォンの追加も `editingFile` が null のため操作可になる。既存の追加テストで分割長を選んで送ることを確認済み。

## 自己レビューで確かめたこと

- 移植元 `47876f240` の client 差分（モーダル・ローカル画面・Store・文言）をすべて移した
- 差し替え時の送信・不正値の停止（NAW-1478）の既存テストが通る
- スコープ外の変更・整形はない
- 🔴 致命的な指摘はない
