# SearchInput

移植元: `shared/components/input/search-input.component`（`app-search-input`）

```tsx
<SearchInput
  size="small"
  value={keyword}
  placeholder="COMMON.SEARCH_PLACEHOLDER"
  onValueChange={setKeyword}
/>
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `value` | `string` | `''` | |
| `placeholder` / `ariaLabel` | `string`（i18n キー） | `''` | |
| `size` | `'default' \| 'small'` | `'default'` | small はデスクトップで幅 160px |
| `showSearchIcon` / `showClearButton` | `boolean` | `true` | |
| `inputClass` | `string` | `''` | input に足すクラス |
| `dataTestid` | `string` | - | input の data-testid |
| `onValueChange` | `(value: string) => void` | - | クリア時は '' |
| `onCleared` | `() => void` | - | |

