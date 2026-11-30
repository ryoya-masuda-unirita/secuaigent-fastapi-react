# Select

移植元: `shared/components/select/select.component.*`

```tsx
const [role, setRole] = useState<string | null>(null);
<Select options={roleOptions} value={role} onValueChange={setRole} placeholder={t('COMMON.SELECT')} />
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `options` | `SelectOption<T>[]` | （必須） | 選択肢 |
| `value` | `T \| null` | `null` | 選択中の値 |
| `onValueChange` | `(value: T \| null) => void` | - | 値が変わったとき（選択・クリア・矢印キー） |
| `placeholder` | `string` | `'選択してください'` | 未選択時の表示（移植元のハードコードどおり） |
| `disabled` | `boolean` | `false` | 無効 |
| `size` | `'default' \| 'small'` | `'default'` | 高さ 48px / 36px |
| `width` | `string` | `'240px'` | `size='small'` のときのドロップダウン幅 |
| `supportText` | `string` | `''` | ドロップダウン上部の補足 |
| `plainStyle` | `boolean` | `false` | 選択済みでも背景色・ブランド色を付けない |
| `showClear` | `boolean` | `true` | クリアボタンを出す |
| `classNameInputSelect` | `string` | `''` | トリガーに足すクラス |
| `className` | `string` | - | ホスト要素に足すクラス |

キーボード: Enter/Space で開閉、Esc で閉じる、↓ で開く・次を選ぶ、↑ で前を選ぶ。

