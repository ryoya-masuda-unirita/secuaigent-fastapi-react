# FormSwitch

移植元: `shared/components/form/form-switch`（`app-form-switch`）。中身は `Switch`。

```tsx
<FormSwitch label={t('ADMIN.TENANT.ENABLE')} checked={enabled} onCheckedChange={setEnabled} />
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `label` | `string` | 必須 | |
| `badgeText` / `supportText` / `error` / `warning` | `string` | `''` | |
| `inputId` | `string` | `''` | ラベルの for |
| `switchLabel` | `string` | `''` | スイッチ右の文言 |
| `checked` | `boolean` | `false` | |
| `disabled` | `boolean` | `false` | |
| `size` | `'sm' \| 'md' \| 'lg'` | `'md'` | |
| `showIcon` | `boolean` | `true` | つまみの中のアイコン |
| `dataTestid` | `string` | - | スイッチを包む要素の data-testid |
| `onCheckedChange` | `(checked: boolean) => void` | - | |
| `onFormBlur` | `() => void` | - | 移植元どおり切り替えのたびに呼ばれる |

