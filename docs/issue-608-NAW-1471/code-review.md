# code-review 結果

差分（`develop...feature/issue-608-NAW-1471`）を移植元 `583c5d712` と突き合わせて自己レビューした。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `client/src/hooks/use-library-list.ts` | 一覧の取得に `retry: false` を足した。失敗の表示までに既定の再試行が挟まらないようにするため、他の一覧と挙動が少し違う | 対応しない |
| 2 | 🟡 注意 | `client/src/components/features/admin/library/library-edit-settings-dialog.tsx` | タイトルを取得できない行を編集すると名前の初期値が空になり、そのまま保存すると失敗になる | 対応しない |
| 3 | 🔵 提案 | `client/src/lib/utils/library-local-copy.ts` | ローカルの接続先の決め方が `toLocalLibraryTitleEndpoint` と重複している | 対応しない |

## 詳細

### 1. 一覧の取得の再試行（🟡 注意）→ 対応しない

移植元の `LibraryStore.load` は再試行せず、失敗したらすぐ「ライブラリを取得できませんでした」を出す。React でも同じ挙動にするため。

### 2. タイトルを取得できない行の編集（🟡 注意）→ 対応しない

移植元も取得できない行の `title` は空で、空のまま保存すると「更新できませんでした」になる。移植元に合わせる。

### 3. 接続先の決め方の重複（🔵 提案）→ 対応しない

`library-local-copy.ts` は #136 で作った削除用で、このチケットの範囲外。まとめるなら別 Issue にする。

🔴 致命的な指摘はない。
