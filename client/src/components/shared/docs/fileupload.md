# FileUpload（ファイルのドロップ・選択）

移植元: `shared/components/file/file-upload/` → `file-upload.tsx`

```tsx
<FileUpload variant="full" onFilesSelected={(files) => addFiles(files)} />
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `id` | `string` | `'file-upload'` | ファイル input の id（フォルダ用は `${id}-folder`） |
| `variant` | `'simple' \| 'full'` | `'simple'` | `full` はファイル選択・フォルダ選択のボタンを出す |
| `onFilesSelected` | `(files: File[]) => void` | | ドロップ・選択したファイル |
| `className` | `string` | | |

