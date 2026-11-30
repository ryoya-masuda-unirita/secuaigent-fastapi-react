# FormTextarea

移植元: `shared/components/form/form-textarea`（`app-form-textarea`）

```tsx
<FormTextarea label={t('COMMON.DESCRIPTION')} value={desc} onValueChange={setDesc} rows={6} />
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `label` | `string` | 必須 | |
| `badgeText` / `supportText` / `placeholder` | `string` | `''` | |
| `value` | `string` | 必須 | |
| `disabled` | `boolean` | `false` | |
| `error` | `string` | `''` | textarea の下に表示し、枠を赤にする |
| `rows` | `number` | `4` | |
| `textareaId` | `string` | `''` | |
| `areaHeight` | `number` | - | 最小の高さ（px） |
| `textareaClass` | `string` | `''` | textarea に足すクラス |
| `onValueChange` / `onFormBlur` | | - | |

