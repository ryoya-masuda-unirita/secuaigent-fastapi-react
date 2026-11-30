# FormSelect

移植元: `shared/components/form/form-select/form-select.component.*`

見出し・補足・警告・エラー付きの Select。エラーがあるとセレクトの背景と枠がエラー色になる。

```tsx
<FormSelect
  label={t('ADMIN.USER_MANAGEMENT.ROLE')}
  options={roleOptions}
  value={form.role}
  onValueChange={(role) => setForm({ ...form, role })}
  onFormBlur={() => setTouched({ ...touched, role: true })}
  error={touched.role && !form.role ? t('VALIDATION.REQUIRED') : ''}
/>
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `label` | `string` | （必須） | 見出し（翻訳済みの文言）。空文字なら見出し部分を出さない |
| `badgeText` | `string` | `''` | 見出し横のバッジ |
| `supportText` | `string` | `''` | 見出し下の補足 |
| `error` | `string` | `''` | エラー文言（警告アイコン付き） |
| `warning` | `string` | `''` | 警告文言（注意色） |
| `options` | `SelectOption<T>[]` | （必須） | 選択肢 |
| `value` | `T \| null` | `null` | 選択中の値 |
| `onValueChange` | `(value: T \| null) => void` | - | 選択・クリアのとき |
| `onFormBlur` | `() => void` | - | 値が変わった直後（touched にする用途。移植元の `(formBlur)`） |
| `placeholder` / `disabled` / `size` / `width` / `classNameInputSelect` | - | Select と同じ | Select にそのまま渡す |
| `dropdownSupportText` | `string` | `''` | Select の `supportText` |
| `inputId` | `string` | - | 移植元にあるが描画に使われていない |
| `className` | `string` | - | ホスト要素に足すクラス |

