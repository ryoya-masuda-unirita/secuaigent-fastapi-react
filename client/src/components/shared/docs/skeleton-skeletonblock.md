# Skeleton / SkeletonBlock（読み込み中のプレースホルダー）

移植元: `shared/components/skeleton/` → `skeleton.tsx`

```tsx
<Skeleton variant="circle" width="1.25rem" height="1.25rem" />
<SkeletonBlock length={5} />
```

Skeleton:

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `variant` | `'text' \| 'circle' \| 'rect'` | `'rect'` | |
| `width` | `string` | `'100%'` | CSS の幅 |
| `height` | `string` | `'1rem'` | CSS の高さ |
| `rounded` | `string` | `'rounded'` | `rect` のときの角丸クラス |
| `className` | `string` | | |

SkeletonBlock: `length: number`（行数、必須）、`className`。

