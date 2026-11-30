# Pagination

移植元: `shared/components/pagination`。既定ではページと件数を URL のクエリ（`page`・`pageSize`）で持ち、他のクエリは残します（`queryParamsHandling: 'merge'` と同じ）。件数を変えると 1 ページ目に戻します。`useSearchParams` を使うので Router の中に置いてください。

```tsx
<Pagination totalPages={data.totalPages} countDisplay={`${from}-${to} / ${data.totalElements}`} />
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `totalPages` | `number` | - | |
| `maxVisiblePages` | `number` | `5` | |
| `pageSizeOptions` | `number[]` | `[10, 20, 50]` | |
| `showPageSize` / `showPageSizeLabel` / `showPageNumbers` / `showFirstLast` | `boolean` | `true` | |
| `countDisplay` | `string` | `''` | 件数表示 |
| `useQueryParams` | `boolean` | `true` | false なら下の 2 つで現在値を渡す |
| `currentPageOverride` / `pageSizeOverride` | `number \| null` | `null` | |
| `pageParamName` / `pageSizeParamName` | `string` | `'page'` / `'pageSize'` | |
| `defaultPageSize` | `number` | `10` | |
| `onPageChange` / `onPageSizeChange` | `(n: number) => void` | - | |

