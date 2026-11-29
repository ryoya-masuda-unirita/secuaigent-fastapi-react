# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `client/src/components/features/admin/training-data/local-server-call.ts` | 送信前の検証で出したトーストに、`viaLocalServer` の汎用エラーが重なる | 対応済み |
| 2 | 🟡 注意 | `client/src/components/features/admin/training-data/local-training-api.ts` | 画面の検証と送信直前の検証が二重になっている | 対応しない |
| 3 | 🔵 提案 | `client/src/components/features/admin/training-data/training-data-files-view.tsx` | 共通画面のため、差し替えの判定をローカルに限定する必要がある | 対応済み |

## 詳細

### 1. トーストの二重表示（🟡 注意）→ 対応済み

`NotifiedError` を追加し、`viaLocalServer` はこれを汎用エラーの対象外にした。API 層のテストでトーストが 1 件だけであることを確かめている。

### 2. 検証の二重化（🟡 注意）→ 対応しない

移植元も画面（`local-view`）とサービス（`local-training-api.service`）の両方で検証している。画面を経由しない呼び出しでも不正な作り直しを送らないための防御として残す。

### 3. ローカルへの限定（🔵 提案）→ 対応済み

移植元の `local-view` はローカル専用だが、React の一覧画面はローカル・クラウド共通のため、`isLocal` を条件に入れた。クラウドの差し替えで分割長を送らないテストを追加した。
