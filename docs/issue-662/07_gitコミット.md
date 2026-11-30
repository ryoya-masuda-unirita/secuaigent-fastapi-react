# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | 設計ドキュメントを作成 | `docs/issue-662/00`〜`05` |
| 2 | 移植元でも使われていない部品・関数とそのテストを消す | `client/src/components/features/chat/*`・`client/src/components/shared/*`・`client/src/hooks/*`・`client/src/lib/utils/*`・`client/src/lib/constants/validation.ts`・`client/src/store/*`・`client/src/index.css`・README |
| 3 | 呼ばれない API パスを消す | `client/src/lib/constants/api-paths.ts` |
| 4 | テスト用の補助を `src/test/` へ移し、チケット番号単位のテストを対象部品へ分ける | `client/src/test/*`・`client/src/components/shared/*.test.tsx`・`client/src/components/features/admin/**/*.test.tsx` |
| 5 | i18n 辞書を参照するキーだけにし、見張りのテストと方針を足す | `client/public/i18n/*`・`client/src/lib/i18n-dictionary.test.ts`・`client/.claude/CLAUDE.md` |
| 6 | 動作確認を記録 | `docs/issue-662/06`〜`08` |

## 各コミットメッセージ案

```text
#662 issue-662 設計ドキュメントを作成
    - 00_チケット内容〜05_テスト詳細設計を作成
```

```text
#662 issue-662 移植元でも使われていない部品・関数とそのテストを消す
    - chat-alert・chat-file-preview・chat-new-room-dialog・circular-progress・date-range-select・dropdown-select・radio を削除
    - use-token-usage と、連鎖して使われなくなった buildTokenUsageDateRange・startOfUtcDay を削除
    - validation.ts の validate 系と、連鎖して使われなくなった ValidationRule・VALIDATION_PATTERNS を削除
    - selectPinnedRooms と index.css の .input-radio* を削除し、README を直す
```

```text
#662 issue-662 呼ばれない API パスを消す
    - TAGS.* など、本番コードから参照されない 21 件を削除
```

```text
#662 issue-662 テスト用の補助を src/test へ移し、チケット番号単位のテストを対象部品へ分ける
    - icons/test-helpers.ts を src/test/icon-queries.ts へ移動
    - name-sort-removal・group-templates-added-at のテストを部品ごとのテストへ移す
    - 並べ替えメニューを開く処理を src/test/sort-menu.tsx にまとめる
```

```text
#662 issue-662 i18n 辞書を参照するキーだけにし、見張りのテストと方針を足す
    - 本番コードから参照されないキー 485 件を ja・en から削除
    - ja・en の一致、未参照、辞書にないキーを確かめる i18n-dictionary.test.ts を追加
    - client/.claude/CLAUDE.md の i18n の方針・API パス・テストの置き方を実態に合わせて直す
```

```text
#662 issue-662 動作確認を記録
    - 06_タスクリスト・07_gitコミット・08_動作確認を作成
```
