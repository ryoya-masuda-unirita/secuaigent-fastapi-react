# FileChip（添付ファイルのチップ）

移植元: `shared/components/file/file-chip.component.*` → `file-chip.tsx`

ファイル名と種別ラベル（PDF / DOC / XLS / 画像形式 / 拡張子）を出す。`data-testid="chat-attached-file-item"`。

```tsx
{files.map((file, i) => (
  <FileChip key={file.name} file={file} onRemove={() => removeFile(i)} />
))}
```

| props | 型 | 既定値 | 説明 |
|---|---|---|---|
| `file` | `File` | （必須） | |
| `showRemoveBtn` | `boolean` | `true` | |
| `onRemove` | `() => void` | | 削除ボタン |
| `className` | `string` | | |

