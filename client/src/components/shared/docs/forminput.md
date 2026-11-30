# FormInput

移植元: `shared/components/form/form-input`（`app-form-input`）

```tsx
<FormInput
  inputId="userName"
  label={t('ADMIN.USER_MANAGEMENT.USER_NAME')}
  value={name}
  onValueChange={setName}
  maxLength={50}
  error={nameError}
  dataTestid="admin-users-name-input"
/>
<FormInput label={t('AUTH.LOGIN.PASSWORD_LABEL')} type="password" showPasswordToggle value={pw} onValueChange={setPw} />
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `label` | `string` | `''` | ラベル（翻訳済みの文言） |
| `badgeText` | `string` | `''` | ラベル右のバッジ（例: 任意） |
| `supportText` | `string` | `''` | ラベル下の補足文 |
| `placeholder` | `string` | `''` | |
| `type` | `'text' \| 'password' \| 'email' \| 'number'` | `'text'` | |
| `value` | `string` | 必須 | |
| `disabled` / `readOnly` | `boolean` | `false` | |
| `maxLength` | `number \| null` | `null` | 超えた分は切り捨てて通知する |
| `error` / `warning` | `string` | `''` | 入力欄の上にアイコン付きで表示。error は枠もエラー表示 |
| `autocomplete`（`autoComplete` も可） | `string` | `''` | |
| `showPasswordToggle` | `boolean` | `false` | `type='password'` のとき表示切替ボタンを出す |
| `asciiOnly` | `boolean` | `false` | 印字可能な ASCII 以外を取り除く |
| `inputId`（`id` も可） | `string` | - | ラベルの for と input の id |
| `endAdornment` | `ReactNode` | - | 入力欄の右に置く要素 |
| `dataTestid` | `string` | - | input の data-testid。エラー文言は `${dataTestid}-error` |
| `onValueChange`（`onChange` も可） | `(value: string) => void` | - | 移植元の valueChange |
| `onFormBlur` | `() => void` | - | 移植元の formBlur |
| `className` | `string` | - | ホスト要素に足すクラス |

