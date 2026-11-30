# MultiSelect

移植元: `shared/components/multi-select/multi-select.component.*`

チェックボックスで複数選択し、「決定」（`COMMON.CONFIRM_SELECTION`）で確定する。

- キャンセル・外側クリック・Esc では、開く前の値に戻す
- モバイルのドロワーは背景タップで確定する。チップの × はその場で確定する

```tsx
// 確定した値だけ受け取る（移植元 library-edit-settings-dialog と同じ使い方）。名前で絞り込みたい欄は ComboboxMulti を使う
<MultiSelect options={userOptions} value={selection} onSelectionChange={setSelection} />
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `options` | `SelectOption<T>[]` | （必須） | 選択肢 |
| `value` | `T[]` | `[]` | 選択中の値 |
| `onValueChange` | `(value: T[]) => void` | - | 内部の値が変わるたび（開いている間のチェック操作・キャンセル時の巻き戻しを含む。移植元の `(valueChange)` と同じ） |
| `onSelectionChange` | `(value: T[]) => void` | - | 確定・チップ削除で値が決まったとき |
| `placeholder` | `string` | `'選択してください'` | 未選択時の表示 |
| `disabled` | `boolean` | `false` | 無効 |
| `supportText` | `string` | `''` | ドロップダウン上部の補足 |
| `forceBelow` | `boolean` | `false` | デスクトップで常に下に開く（既定は下が狭ければ上に開く） |
| `size` / `width` | - | - | 移植元にあるが描画に使われていない |
| `className` | `string` | - | ホスト要素に足すクラス |

