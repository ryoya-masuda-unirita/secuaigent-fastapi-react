# Loading（ロゴつきローディング）

移植元: `shared/components/loading/` → `loading.tsx`

```tsx
{isPending && <Loading />}
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `message` | `string` | `'CHAT.LOADING'` | i18n キー |
| `showMessage` | `boolean` | `true` | |
| `size` | `'sm' \| 'md' \| 'lg'` | `'md'` | ロゴと文言の間隔（gap-3 / 6 / 8） |
| `logoSrc` | `string` | `'/logo-min.svg'` | |
| `padding` | `string` | | 移植元でも未使用（受け取るだけ） |
| `className` | `string` | | |

