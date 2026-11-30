# Checkbox

移植元: `shared/components/checkbox`

```tsx
<Checkbox checked={isAllSelected} indeterminate={hasSome && !isAllSelected} isHeader onCheckedChange={toggleAll} />
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `checked` | `boolean` | `false` | |
| `indeterminate` | `boolean` | `false` | 中間状態。クリックすると `true` を通知する |
| `label` | `string` | `''` | i18n キー |
| `isHeader` | `boolean` | `false` | 全選択用（中間状態のアイコンが変わる） |
| `onCheckedChange` | `(checked: boolean) => void` | - | クリックで反転した値 |
| `className` | `string` | - | |

