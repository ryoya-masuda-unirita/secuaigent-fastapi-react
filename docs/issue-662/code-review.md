# code-review 結果

対象: PR #682（`origin/develop...feature/issue-662`）。`/code-review`（medium）で確認した。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔴 致命的 | `client/src/index.css` | `.input-radio*` を全部消したが、`form-radio.tsx:101` が `.input-radio` を使っている。FormRadio を使うダイアログ（評価・アシスタント・学習フォルダ・ユーザー・チームのユーザー）の選択肢が横並び・中央寄せ・間隔・ポインタを失う | 対応済み |
| 2 | 🔵 提案 | `client/src/lib/i18n-dictionary.test.ts` | 「参照しているキーが辞書にある」の検査を、今の辞書にある名前空間で絞っている。今回丸ごと消した名前空間（`USERS`・`USER_SETTINGS` など）のキーを後で参照しても見逃す | 対応済み |
| 3 | 🔵 提案 | `client/src/lib/i18n-dictionary.test.ts` | `FEEDBACK.` の前方一致の判定が緩い。残りの部分が src のどこかの大文字リテラル（`'USER'` など）にあれば使用扱いになる | 対応済み |
| 4 | 🔵 提案 | `client/src/components/shared/README.md` | 例の `t('COMMON.EDIT')`（115・436 行目）は今回辞書から消したキー | 対応済み |
| 5 | 🔵 提案 | `client/.claude/CLAUDE.md` | 「未参照の 485 件を消した」は和集合の件数で、ja・en それぞれの削除件数（464・459）と合わない | 対応済み |

## 詳細

### 1. FormRadio の見た目が崩れる（🔴 致命的）→ 対応済み

レビューでの重大度は important だが、画面の動きを変えない、という受入条件に反するため 🔴 とした。原因は、削除前の `input-radio` の参照を `grep ... | head` で見ていて、`index.css` の行で結果が切れ、`form-radio.tsx` を見落としたこと。

`.input-radio`（移植元 `styles.css` と同じ値）だけを戻した。本番コードが使うのは `.input-radio` だけ（`grep -rnoE "input-radio[a-zA-Z-]*" components routes lib` で `form-radio.tsx:101` の 1 件）なので、`.input-radio--detail`・`.input-radio-*` は消したままにした。ビルド後の CSS に `.input-radio{cursor:pointer;align-items:center;gap:...;padding-block:...;display:flex}` があることを確かめた。jsdom は CSS を適用しないため、自動テストでは確かめられない。

### 2. 名前空間での絞り込みで見逃す（🔵 提案）→ 対応済み

絞り込みをやめ、本番コードのキーの形のリテラルをすべて検査するようにした。キーではない前方一致（`API_PATHS.`。コメント中の `API_PATHS.MESSAGES.CONTENT`）だけを `NON_KEY_PREFIXES` で除く。今の本番コードで辞書にないキーの形のリテラルは、この 1 件と `AUTH.PERMISSION`（例外として許可）だけだった。

### 3. 動的キーの判定が緩い（🔵 提案）→ 対応済み

`DYNAMIC_KEYS` に「前方一致・組み立てるファイル・呼び出し名」を持たせ、`feedback-learning-operation.ts` の `notify(...)` の引数に出てくるリテラルだけを残りの部分として集めるようにした。ファイルが見つからないときは例外にし、0 件のときは最初のテストで失敗する（配下のキーをすべて未参照と誤らないため）。

厳しくした結果、`FEEDBACK.USER` が未参照だと分かった（これまでは無関係の `'USER'` リテラルで使用扱いになっていた）。参照がないことを `grep -rnw "FEEDBACK\.USER" src` で確かめ、ja・en から消した。削除は ja 465・en 460（和集合 486）になった。

### 4. README の例が消したキーを使う（🔵 提案）→ 対応済み

2 か所を辞書にある `TENANT.EDIT`（「編集」）に替えた。README のほかの例（`ADMIN.USER_MANAGEMENT.*` など）は、変更前の辞書にもない説明用の仮のキーだった（今回消したのは `COMMON.EDIT` だけ）。そのため「文言」の節に「例のキーには説明用の仮のものがある」と書き足した。README は見張りのテストの対象外のまま。

### 5. 件数の書き方（🔵 提案）→ 対応済み

`client/.claude/CLAUDE.md`・`03`・`06`・PR 本文を「ja から 465 件・en から 460 件（和集合 486 件）」に直した。

### 6. client/AGENTS.md が新しい方針と食い違う（🟡 注意。自分で見つけた）→ 対応済み

PR が develop と競合したため `origin/develop` を取り込んだ（`client/.claude/CLAUDE.md` の「画面を直す・足す手順」が #536 で書き換わっていた。develop 側の手順を採り、手順 1 に i18n のキーが足りないときの扱いを足した）。develop では `client/AGENTS.md`（Codex 用。「CLAUDE.md と揃える」と決めている）が新しくなっていて、i18n は「方針を見直し中のため CLAUDE.md に従う」と保留していた。決まった方針と、この PR の CLAUDE.md の変更（API パス・共通 hooks・`test/`・手順・テストの置き方）を AGENTS.md に写した。差分は見出し・冒頭の説明・Codex 用の補足など、もともと意図された違いだけになった。

## 自分で読んだ確認

- 消した部品・関数・API パスは、移植元でも使われておらず、React の本番コードからの参照が 0 であることを `grep` で確かめた。`LIBRARY.DETAIL` は一度誤って消したが、型チェックの失敗で気づいて戻した（Issue の一覧にもない）
- まとめ直したテスト 9 件は、内容を変えずに移した（ダブルクォートをシングルクォートにしたなど書式だけの違い）
- 修正後: lint・type-check・build 成功。test は 150 ファイル・1571 件成功（修正前と同じ件数。`i18n-dictionary.test.ts` の件数は 4 のまま）
