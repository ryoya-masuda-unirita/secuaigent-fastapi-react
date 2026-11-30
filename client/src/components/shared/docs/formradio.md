# FormRadio

移植元: `shared/components/form/form-radio`（`app-form-radio`）

```tsx
<FormRadio
  label={t('ADMIN.USER_MANAGEMENT.ROLE')}
  options={[
    { label: t('ROLE.ADMIN'), value: 'ADMIN' },
    { label: t('ROLE.USER'), value: 'USER' },
  ]}
  value={role}
  onValueChange={setRole}
/>
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `options` | `FormRadioOption<T>[]`（`{ label, value, disabled?, testid? }`） | 必須 | `testid` はその選択肢の input の data-testid |
| `value` | `T \| null` | `null` | |
| `label` / `badgeText` / `supportText` / `error` / `warning` | `string` | `''` | |
| `disabled` | `boolean` | `false` | |
| `layout` | `'horizontal' \| 'vertical'` | `'horizontal'` | |
| `name` | `string` | 自動 | 省略すると部品ごとに一意な name |
| `inputClass` | `string` | `''` | 各選択肢の label に足すクラス |
| `classOption` | `string` | `''` | 選択肢の並びのクラス（gap の上書き） |
| `onValueChange` / `onFormBlur` | | - | |

