# Table

移植元: `shared/components/table`。モバイル（`md` 未満）は `.table-list-row` のカード、デスクトップは列のある表で表示します（両方を描画して CSS で出し分け）。選択はデータが変わるとクリアされます。

```tsx
const columns: TableColumn<User>[] = [
  { field: 'name', header: 'ADMIN.USER_MANAGEMENT.NAME', sortable: true },
  { field: 'group.name', header: 'ADMIN.USER_MANAGEMENT.GROUP', width: 'w-40' },
  { field: 'status', header: 'ADMIN.USER_MANAGEMENT.STATUS', render: (u) => <StatusBadge user={u} /> },
];

<Table
  data={users}
  columns={columns}
  sortable
  selectable
  renderActions={(u) => <UserMenu user={u} />}
  onSortChange={setSort}
  onSelectionChange={setSelected}
/>
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `data` | `T[]` | `[]` | 行。`id` があれば key に使う |
| `columns` | `TableColumn<T>[]` | `[]` | `field`（`'group.name'` のようなドット区切り可）、`header`（i18n キー）、`width`（Tailwind の幅クラス。省略で flex-1）、`sortable`、`render(row)`、`align`、`hasBorder` |
| `selectable` | `boolean` | `false` | チェックボックスで選択 |
| `sortable` | `boolean` | `false` | 見出しクリックで 昇順 → 降順 → 解除 |
| `isLoading` | `boolean` | `false` | |
| `emptyMessage` | `string` | `'COMMON.NO_DATA'` | i18n キー |
| `renderActions` | `(row) => ReactNode` | - | 行末の操作（移植元 `actionsTemplate`） |
| `renderMobileRow` | `(row) => ReactNode` | - | モバイル行の中身（移植元 `mobileRowTemplate`） |
| `actionsWidth` / `selectionWidth` | `string` | `'w-25'` / `'w-6'` | |
| `selectedClass` / `hoverClass` | `string` | `'bg-secondary'` / `'hover:bg-bg-brand-weak'` | |
| `rowTestid` | `string` | - | デスクトップ行の data-testid |
| `onSortChange` | `(sort: SortEvent) => void` | - | |
| `onSelectionChange` | `(rows: T[]) => void` | - | |
| `onRowClick` | `(row: T) => void` | - | |

