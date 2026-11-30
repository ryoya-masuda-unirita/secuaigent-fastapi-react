# ChunkSelect

移植元: `shared/components/select/chunk-select/chunk-select.component.*`

チャンク分割（大・中・小）か任意の数値を選ぶ。「数値を指定」を選ぶと、PC は一覧の横に数値入力パネル、モバイルはドロワー内で数値入力に切り替わる。0 以下は確定できない。

```tsx
<ChunkSelect value={chunk} onValueChange={setChunk} size="lg" error={chunkError} />
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `options` | `SelectOption<string>[]` | 大/中/小（`large`/`medium`/`small`） | 選択肢 |
| `value` | `string \| null` | `null` | 選択中の値（数値指定時は数値の文字列） |
| `onValueChange` | `(value: string \| null) => void` | - | 値が変わったとき |
| `onSelectionChange` | `(value: string) => void` | - | 選択・数値確定時は値、クリア時は `''` |
| `placeholder` | `string` | `'チャンク分割を選択'` | 未選択時の表示 |
| `disabled` | `boolean` | `false` | 無効（クリアボタンも出さない） |
| `size` | `'default' \| 'small' \| 'lg'` | `'small'` | `lg` は高さ 48px、それ以外は 36px |
| `plainStyle` | `boolean` | `true` | 選択済みでも背景色を付けない |
| `error` | `string` | `''` | 空文字以外ならエラー枠 |
| `className` | `string` | - | ホスト要素に足すクラス |

