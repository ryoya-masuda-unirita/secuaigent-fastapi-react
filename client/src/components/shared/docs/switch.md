# Switch

移植元: `shared/components/switch`。クリックは親に伝えません（行クリックと両立させるため）。

```tsx
<Switch checked={enabled} onCheckedChange={setEnabled} />
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `checked` | `boolean` | `false` | |
| `label` | `string` | `''` | 表示文言（翻訳しない。移植元と同じ） |
| `disabled` | `boolean` | `false` | |
| `size` | `'sm' \| 'md' \| 'lg'` | `'md'` | |
| `showIcon` | `boolean` | `true` | つまみのアイコン |
| `onCheckedChange` | `(checked: boolean) => void` | - | |

