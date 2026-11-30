# FormSortInput

移植元: `shared/components/form/form-sort-input`（`app-form-sort-input`）。並べ替え項目と昇順/降順を選ぶ。デスクトップはトリガー下のメニュー（移植元は mat-menu）、モバイルはボトムドロワー。

```tsx
<FormSortInput
  size="sm"
  fields={SORT_FIELDS}
  selectedField={sortField}
  selectedOrder={sortOrder}
  onFieldChange={setSortField}
  onOrderChange={setSortOrder}
/>
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `fields` | `SortOption[]`（`{ value, label }`。label は i18n キー） | 更新日時順 / 用語順 | |
| `orders` | `SortOption[]` | 昇順 / 降順 | |
| `selectedField` / `selectedOrder` | `string \| null` | `null` | |
| `placeholder` | `string`（i18n キー） | `'更新日時順'` | |
| `size` | `'sm' \| 'md'` | `'md'` | |
| `disabled` | `boolean` | `false` | |
| `testidPrefix` | `string` | - | `${prefix}-trigger` / `-field-option` / `-order-option` / `-backdrop` |
| `onFieldChange` / `onOrderChange` | `(value: string \| null) => void` | - | 値が変わったときだけ呼ばれる。クリア時は null |
| `onClear` | `() => void` | - | |

