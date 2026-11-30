# TableList / TableListItem

移植元: `shared/components/table-list`。一覧の外枠と行。見た目は `index.css` の `.table-list*`。

```tsx
<TableList>
  <TableListItem isHeader showCheckbox checked={allChecked} indeterminate={someChecked} onCheckedChange={toggleAll}>
    <span className="table-list-date">{t('LIBRARY.NAME')}</span>
  </TableListItem>
  {items.map((item) => (
    <TableListItem
      key={item.id}
      showCheckbox
      checked={selected.has(item.id)}
      onCheckedChange={() => toggle(item.id)}
      actions={<ContextMenu menu={...} />}
    >
      {item.name}
    </TableListItem>
  ))}
</TableList>
```

`TableListItem` の props:

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `children` | `ReactNode` | - | 行の中身（`.table-list-row-content`） |
| `actions` | `ReactNode` | - | 右端（移植元の `slot="right"`、`.table-list-actions`） |
| `isHeader` | `boolean` | `false` | 見出し行 |
| `showCheckbox` / `checked` / `indeterminate` | `boolean` | `false` | チェックボックス付きのデータ行は行クリックでも切り替わる |
| `hasActions` | `boolean` | `true` | false で `.table-list-actions` を出さない |
| `dataTestid` / `className` | `string` | - | |
| `onCheckedChange` | `(checked: boolean) => void` | - | |

