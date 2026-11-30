# SelectWithSearch

移植元: `shared/components/select-with-search/select.component.*`（`<app-select-with-search>`）

```tsx
<SelectWithSearch
  options={userOptions}
  value={userId}
  onValueChange={setUserId}
  testidPrefix="admin-user"
/>
```

Select と同じ props（`plainStyle`・`showClear`・`classNameInputSelect` を除く）に加えて:

| prop | 型 | 既定値 | 説明 |
|---|---|---|---|
| `testidPrefix` | `string \| null` | `null` | `${prefix}-trigger` / `${prefix}-option` の data-testid を付ける |

トリガーが入力欄になっている。入力した文字で、ラベルまたはカテゴリ（`SelectOption.category`）を絞り込む（部分一致・大文字小文字を区別しない）。

- 移植元はラベルだけが対象。こちらは新規チャットの案内文に合わせてカテゴリも対象にした（#396）。カテゴリがない選択肢は、ラベルだけで判定する
- クリアボタンは、値と検索語の両方を空にする（`onValueChange(null)`）

