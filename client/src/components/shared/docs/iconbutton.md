# IconButton

移植元: `shared/components/icon-button`。見た目は `index.css` の `.icon-button*`。

```tsx
<IconButton variant="tertiary-gray" ariaLabel={t('TENANT.EDIT')} onClick={onEdit}>
  <SvgIcon name="edit" />
</IconButton>
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `children` | `ReactNode` | - | アイコン |
| `variant` | `'primary' \| 'secondary' \| 'tertiary' \| 'primary-gray' \| 'secondary-gray' \| 'tertiary-gray'` | `'primary'` | |
| `size` | `'default' \| 'thin' \| 'large' \| 'largePc'` | `'default'` | 28px / 20px / 36px / SP28・PC36px |
| `type` | `'button' \| 'submit' \| 'file' \| 'icon'` | `'button'` | `file` はファイル選択、`icon` はクリックできる div |
| `link` | `string` | `''` | 指定すると `<Link>` |
| `multiple` | `boolean` | `false` | `type="file"` の複数選択 |
| `disabled` / `ariaLabel` / `classProps` / `className` / `dataTestid` | | | |
| `onClick` | `(e) => void` | - | |
| `onFileChange` | `(files: FileList) => void` | - | `type="file"` で選ばれたとき |

