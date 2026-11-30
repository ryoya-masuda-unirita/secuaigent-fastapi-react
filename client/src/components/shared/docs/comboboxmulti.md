# ComboboxMulti

移植元: `shared/components/combobox-multi/combobox-multi.component.*`

検索で絞り込みながら複数選択し、「決定」で確定する。見た目は `index.css` の `.combobox-*`。

- 開いている間の選択は仮の値。キャンセル・外側クリック・Esc で捨てる。「すべて選択」は、絞り込み中の選択肢だけが対象
- 閉じているとき、1 行に収まらないチップは隠して `+N` バッジを出す（毎回、1 つ目のチップの今の位置と比べて判定する）。開くと、隠したチップと入力欄を戻す

```tsx
<ComboboxMulti
  id="assistant-groups"
  name="groups"
  label={t('ADMIN.ASSISTANT.BELONGING_TEAM')}
  badgeText={t('COMMON.OPTIONAL')}
  placeholder={t('ADMIN.ASSISTANT.SELECT_TEAM')}
  searchHint={t('ADMIN.ASSISTANT.TEAMS_SEARCH_HINT')}
  options={groupOptions}
  value={groupIds}
  onValueChange={setGroupIds}
  errorMessage={groupsError}
/>
```

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `id` | `string` | （必須） | 検索欄（`${id}-search`）・リスト（`${id}-listbox`）の id |
| `name` | `string` | （必須） | 移植元にあるが描画に使われていない |
| `options` | `SelectOption<T>[]` | （必須） | 選択肢（`description`・`category` があれば 2 行表示、検索対象にもなる） |
| `value` | `T[]` | `[]` | 確定済みの値 |
| `onValueChange` | `(value: T[]) => void` | - | 確定（決定・閉じた状態でのチップ削除）で値が変わったとき |
| `onCommit` | `(value: T[]) => void` | - | 確定したとき（移植元の `(commit)`） |
| `label` | `string` | - | 見出し |
| `badgeText` | `string` | - | 見出し横のバッジ（「任意」など） |
| `supportText` | `string` | - | 見出し下の補足 |
| `errorMessage` | `string` | - | 見出し下のエラー文言 |
| `error` | `boolean` | `false` | エラー枠 |
| `placeholder` | `string` | `'選択してください'` | 未選択時の検索欄の表示 |
| `searchHint` | `string` | `''` | 検索欄の下の補足 |
| `emptyMessage` | `string` | `'表示するデータがありません'` | 絞り込み結果が空のときの文言 |
| `disabled` | `boolean` | `false` | 無効 |
| `filled` | `'active' \| 'inputed'` | - | トリガーの `data-filled` 属性 |
| `panelSize` | `'default' \| 'big' \| 'full'` | `'default'` | デスクトップのパネル幅（240px / 280px / トリガー幅） |
| `scrollChipsWhenOpen` | `boolean` | `false` | 一覧を開いている間、選んだチップの欄に高さの上限（`max-h-24`）を付けて中でスクロールさせる。選ぶたびに末尾までスクロールし、一覧を欄の下端に付け直す。大量に選ぶ欄（チーム詳細の所属ユーザー追加）で使う |
| `testidPrefix` | `string \| null` | `null` | `${prefix}-trigger` / `${prefix}-option` / `${prefix}-confirm-button` |
| `required` | `boolean` | - | 移植元にあるが描画に使われていない |
| `className` | `string` | - | ホスト要素（fieldset）に足すクラス |

