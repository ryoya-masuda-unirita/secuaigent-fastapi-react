# FileImageChip（添付画像のサムネイル）

移植元: `shared/components/file-image/` → `file-image-chip.tsx`

64×64 のサムネイル。props は FileChip と同じ（`file` / `showRemoveBtn` / `onRemove` / `className`）。

```tsx
<FileImageChip file={image} onRemove={() => removeFile(i)} />
```

