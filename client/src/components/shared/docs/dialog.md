# Dialog

移植元: `shared/components/dialog`（`MatDialog.open(DialogComponent, { data, width, panelClass })` で開いていたもの）。
`document.body` 直下に、Material と同じ DOM で描画する（`cdk-overlay-pane.mat-mdc-dialog-panel > mat-mdc-dialog-container > mdc-dialog__surface > .modal-dialog`）。
開くと最初の操作可能な要素にフォーカスし、閉じると元の要素に戻す。開いている間、背面はスクロールしない。

```tsx
const [open, setOpen] = useState(false);

<Dialog
  open={open}
  title={t('ADMIN.USER_MANAGEMENT.CREATE_NEW_USER')}
  confirmText={t('COMMON.CREATE')}
  cancelText={t('COMMON.CANCEL')}
  showCancel
  showConfirm
  buttonAlign="right"
  confirmMinWidth="min-w-24.5"
  dialogWidth="800px"
  confirmLoading={mutation.isPending}
  onConfirm={handleSubmit}
  onClose={() => setOpen(false)}
>
  <UserForm />
</Dialog>
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `open` | `boolean` | - | 表示するか |
| `onClose` | `(result?: unknown) => void` | - | 閉じたいときに呼ばれる。確認ボタン=`true`、キャンセルボタン=`false`、×・Esc・背景クリック=`undefined`（移植元の `afterClosed()` の値） |
| `title` | `string` | - | |
| `titleClass` / `contentClass` | `string` | - | |
| `message` | `string` | - | 本文の前に出すメッセージ |
| `children` | `ReactNode` | - | 本文（移植元の `content` / `contentComponent`） |
| `showCancel` / `showConfirm` / `showClose` | `boolean` | `false` | |
| `cancelText` / `confirmText` | `string` | `'キャンセル'` / `'確認'` | 既定値は移植元どおりの日本語 |
| `buttonAlign` | `'center' \| 'right'` | 中央 | |
| `onCancel` / `onConfirm` | `() => void` | - | 指定するとボタンで閉じずにこれを呼ぶ（移植元の `cancelAction` / `confirmAction`） |
| `confirmDanger` | `boolean` | `false` | 確認ボタンを赤に |
| `confirmIcon` | `string` | - | `'delete'` は SVG、それ以外は material-symbols 名 |
| `confirmLoading` / `confirmDisabled` | `boolean` | `false` | |
| `confirmMinWidth` | `string` | `'min-w-30.5'` | |
| `leftActionText` / `leftActionIcon` / `leftActionDanger` / `leftActionLoading` / `onLeftAction` | | | 左下のボタン（無効化など） |
| `bottomLeftContent` | `ReactNode` | - | 左下に置く要素 |
| `headerTrailing` | `ReactNode` | - | タイトル右に置く要素 |
| `customActions` | `ReactNode` | - | 既定のボタン列の代わり |
| `showDefaultActions` | `boolean` | `true` | |
| `width` / `minWidth` | `string` | - | `.mdc-dialog__surface` の幅（移植元 `data.width`） |
| `dialogWidth` | `string` | - | パネルの幅（移植元 `dialog.open(..., { width })`） |
| `panelClass` | `string` | - | `dialog-xl`・`dialog-large`・`dialog-overflow-visible`・`delete-confirmation-dialog` など（`index.css` に定義あり）。`dialog-xl` は外枠に加え、中のカード（`.modal-dialog`）の最大幅 800px も外す（#456） |
| `disableClose` | `boolean` | `false` | Esc・背景クリックで閉じない |
| `confirmTestid` / `cancelTestid` | `string` | `'dialog-confirm-button'` / `'dialog-cancel-button'` | |

移植元の `DialogData` のうち `showDivider`・`padding`・`borderRadius`・`confirmVariant` はテンプレートで使われていないので持っていません。

削除確認:

```tsx
<Dialog
  open={deleting !== null}
  title={t('COMMON.DELETE_CONFIRM_TITLE')}
  message={t('COMMON.DELETE_CONFIRM_MESSAGE')}
  showCancel
  showConfirm
  confirmDanger
  confirmIcon="delete"
  confirmText={t('COMMON.DELETE')}
  onClose={(ok) => {
    if (ok) deleteMutation.mutate(deleting!.id);
    setDeleting(null);
  }}
/>
```

