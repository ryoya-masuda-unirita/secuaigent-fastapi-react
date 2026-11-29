# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 00〜07 を作成 | `docs/issue-599-NAW-1418/` |
| 2 | 操作ガードのテーブルとリポジトリを追加 | model・migration・repository |
| 3 | 操作 ID 付きの追加学習・照会・クローズを追加 | core・service・router・schema・テスト |
| 4 | 動作確認・code-review を記録 | `08_動作確認.md`・`code-review.md` |

## 各コミットメッセージ案

```text
#599 issue-599 NAW-1418 追加学習の操作ガードのテーブルとリポジトリを追加する
    - feedback_learning_operation_guards のモデルとマイグレーションを追加する
    - 移植元 FeedbackLearningOperationRegistry 相当のリポジトリを追加する
```

```text
#599 issue-599 NAW-1418 操作 ID 付きの追加学習と操作状態の照会・クローズを追加する
    - 移植元 FeedbackLearningOperationService を IndexService に移植する
    - 対象・学習先フォルダの確認を core に移して共用する
    - 結合テストを追加する
```
