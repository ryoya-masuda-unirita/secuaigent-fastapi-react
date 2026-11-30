# OptionalLabel（「任意」ラベル）

移植元: `shared/components/labels/` → `optional-label.tsx`

props は `className` のみ。文言は `CHAT.VIEWER.SAVE_LIBRARY_DIALOG.OPTIONAL`。

```tsx
<label className="fieldset-title">
  {t('ADMIN.XXX.DESCRIPTION')}
  <OptionalLabel />
</label>
```

