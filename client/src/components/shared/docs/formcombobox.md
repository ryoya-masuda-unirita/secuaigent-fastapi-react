# FormCombobox

移植元: `shared/components/form/form-combobox`（`app-form-combobox`）。チェックボックス付きの複数選択（すべて選択あり）。選択中の項目はトリガーにチップで出て、チップの × で外せる。

```tsx
<FormCombobox label={t('ADMIN.GROUP')} options={groupOptions} value={groupIds} onValueChange={setGroupIds} />
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `label` | `string` | 必須 | |
| `badgeText` / `supportText` / `error` | `string` | `''` | |
| `placeholder` | `string` | `'選択してください'` | |
| `options` | `ComboboxOption[]`（`{ value, label, disabled?, description?, tag?, category? }`） | `[]` | |
| `value` | `string[]` | `[]` | |
| `disabled` | `boolean` | `false` | |
| `onValueChange` | `(value: string[]) => void` | - | |
| `onFormBlur` | `() => void` | - | ドロップダウンを閉じたとき |

