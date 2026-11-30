# ContextMenu

移植元: `shared/components/context-menu`。デスクトップはトリガーにつながるドロップダウン（CDK の connected overlay と同じく、候補位置を順に試して画面に収まる位置に出す）、モバイルは下からのドロワーです。

```tsx
<ContextMenu
  triggerIcon="more_vert"
  triggerTestid="admin-users-menu"
  menu={({ close }) => (
    <>
      <button type="button" className="flex items-center gap-2 h-9 px-2 py-1 rounded-lg hover:bg-bg-secondary w-full text-left" onClick={() => { onEdit(); close(); }}>
        <AppMatIcon icon="edit" className="text-xl!" />
        {t('TENANT.EDIT')}
      </button>
    </>
  )}
/>
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `menu` | `ReactNode \| ({ close }) => ReactNode` | - | メニューの中身（移植元 `menuTpl`）。モバイルのドロワーは中身のクリックで閉じないので、項目から閉じるときは関数で受け取った `close` を呼ぶ（移植元の `contextMenu.close()`） |
| `customTrigger` | `ReactNode` | - | 既定のトリガーボタンの代わり |
| `triggerIcon` | `string` | - | material-symbols 名。省略すると歯車の SVG |
| `triggerTestid` | `string` | - | |
| `menuMinWidth` | `string` | `'min-w-60'` | |
| `panelClass` | `string` | `'bg-bg-primary flex flex-col gap-1 p-4 rounded-lg shadow-default text-xs font-medium'` | `'dropdown-menu dropdown-menu--bordered w-70'` なども可 |
| `closeOnContentClick` | `boolean` | `true` | デスクトップで中身をクリックしたら閉じる |
| `overlayPositions` | `ConnectedPosition[]` | 右下 → 右上 | |
| `hasPaddingButton` | `boolean` | `true` | |
| `ref` | `Ref<ContextMenuHandle>` | - | `open()`・`close()`・`toggle()`（移植元の `@ViewChild(ContextMenuComponent)`） |

