# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | ドキュメント 00〜07 | `docs/issue-661/` |
| 2 | 旧ユーザー管理の取り残しと i18n キーを消す | `user-form-modal.tsx`・`legacy-user-store.ts`・`mock-data.ts`・`public/i18n/*.json` |
| 3 | 未使用の型・関数・API パスを消す | `src/types/**`・`src/lib/constants/*` |
| 4 | 隠れている MSW ハンドラを消す | `src/mocks/handlers/admin-groups.ts`・`training-data.ts` |
| 5 | 未使用の設定を消し、ファビコンを直す | `package.json`・`package-lock.json`・`tailwind.config.ts`・`index.html` |
| 6 | 動作確認・レビュー | `docs/issue-661/` |

## 各コミットメッセージ案

```
#661 issue-661 #536 で取り残した旧ユーザー管理の部品と i18n キーを消す
    - user-form-modal.tsx・legacy-user-store.ts・mock-data.ts を消す
    - ADMIN_CONSOLE の旧ユーザー管理用キー 19 件を ja.json・en.json から消す

#661 issue-661 使われていない型・関数・用語集の API パスを消す
    - 参照のない型・barrel・古いマッパーを消す
    - API_PATHS の GLOSSARY・USER_GLOSSARY を消す

#661 issue-661 先勝ちで隠れている MSW の既定ハンドラを消す
    - admin-groups.ts の ADMIN.ASSISTANTS.LIST、training-data.ts の INDEXES.LIST を消す

#661 issue-661 使われていない設定を消し、ファビコンを既存のロゴに直す
    - @eslint/js と tailwind.config.ts を消す
    - index.html のアイコンを /logo-min.svg にする
```
