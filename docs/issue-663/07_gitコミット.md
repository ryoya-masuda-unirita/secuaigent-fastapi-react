# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 00〜07 | `docs/issue-663/` |
| 2 | W0 依存 | `client/package.json`・`package-lock.json`・`postcss.config.js`・`routes/auth/login.tsx`・`pw-reset.tsx` |
| 3 | W1 フィードバック | `components/features/admin/feedback/`・`routes/admin/feedback/` |
| 4 | W2 グループ・絞り込み | `routes/admin/groups/`・`components/features/admin/{groups,templates,chat-history}/` |
| 5 | W3 共通 UI | `components/shared/` |
| 6 | W4 アシスタント・サイドバー | `components/features/admin/assistants/`・`components/layouts/` |
| 7 | W5 学習データ | `components/features/admin/training-data/`・`routes/admin/training-data/` |
| 8 | W6 メッセージ store | `store/` |
| 9 | 動作確認・レビュー | `docs/issue-663/08_動作確認.md`・`code-review.md` |

## 各コミットメッセージ案

```
#663 issue-663 依存を整理する
    - react-icons を外し、ログイン・パスワード再設定のアイコンを MatIcon にする
    - Tailwind v4 と重複する autoprefixer を外す
    - package.json の name を secuaigent-client にする
```

W1〜W6 も同じ形式で「#663 issue-663 {作業単位}の重複を共通化し、大きいファイルを分割する」とし、詳細に共通化・分割したファイルを書く。
