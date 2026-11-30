# Tab

移植元: `shared/components/tab`。`activeTabId` がなければ先頭のタブ（無効でなければ）を選択中にします。`route` を持つタブは `<Link>` になります。

```tsx
<Tab tabs={[{ id: 'assistant', label: 'ADMIN.ASSISTANT.TAB' }, { id: 'category', label: 'ADMIN.CATEGORY.TAB' }]} activeTabId={tab} onTabChange={(t) => setTab(t.id)} />
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `tabs` | `TabItem[]` | - | `id`・`label`（i18n キー）・`icon`・`disabled`・`route` |
| `activeTabId` | `string` | `''` | |
| `fullWidth` | `boolean` | `false` | 均等幅 |
| `containerClass` / `className` | `string` | - | |
| `onTabChange` | `(tab: TabItem) => void` | - | |

