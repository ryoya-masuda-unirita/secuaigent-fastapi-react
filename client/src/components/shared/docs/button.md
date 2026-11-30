# Button

移植元: `shared/components/button`

```tsx
<Button variant="outline" intent="cancel" size="largePcDefault" heightPx={54} onClick={close}>
  {t('COMMON.CANCEL')}
</Button>
<Button type="submit" fullWidth loading={isPending} iconPosition="left" icon={<MatIcon name="login" size={24} />}>
  {t('AUTH.LOGIN.SUBMIT')}
</Button>
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `children` | `ReactNode` | - | ボタンの文言 |
| `type` | `'button' \| 'submit' \| 'reset'` | `'button'` | |
| `variant` | `'solid' \| 'outline' \| 'text' \| 'danger'` | `'solid'` | |
| `size` | `'sm' \| 'md' \| 'lg' \| 'largePcDefault'` | `'md'` | `largePcDefault` は SP で 54px、PC で 36px |
| `intent` | `'default' \| 'cancel' \| 'delete'` | `'default'` | 色の意味（キャンセルはグレー、削除は赤） |
| `fullWidth` | `boolean` | `false` | |
| `disabled` / `loading` | `boolean` | `false` | loading 中はスピナーを出して押せない |
| `icon` | `ReactNode` | - | 移植元の `[icon]` スロット |
| `iconPosition` | `'left' \| 'right'` | `'right'` | |
| `heightPx` | `number` | - | 高さの上書き（例: 54） |
| `classProps` | `string` | `''` | 内部の `<button>` に足すクラス |
| `className` | `string` | - | ホスト要素（`span.app-button`）のクラス |
| `dataTestid` | `string` | - | 内部の `<button>` の data-testid |
| `onClick` | `(e) => void` | - | |

