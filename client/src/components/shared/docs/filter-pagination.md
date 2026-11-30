# FilterPagination

一覧の絞り込み欄に件数付きページ送りを表示する。URL のクエリは変更しない。

| prop | 型 | 説明 |
|---|---|---|
| `pageIndex` | `number` | 現在のページ番号（1 始まり） |
| `totalPages` | `number` | 総ページ数 |
| `countDisplay` | `string` | 件数表示 |
| `onPageIndexChange` | `(page: number) => void` | ページ変更時に 1 始まりの番号を受け取る |
