# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 00〜07 | `docs/issue-595-NAW-1415/` |
| 2 | 可視性・削除の共通部品化 | `app/core/`・`index_service.py`・`file_service.py` |
| 3 | テーブル・API・一覧反映・includeFile とテスト | `alembic/`・`app/`・`tests/` |
| 4 | 08・タスクリスト | `docs/issue-595-NAW-1415/` |

## 各コミットメッセージ案

```
#595 issue-595 NAW-1415 ローカル学習の参照とフィードバック学習ファイルのAPIを追加する
    - local_feedback_learning_files テーブルを追加する
    - クラウド学習ファイルの一覧・削除と、ローカル学習ファイルの記録・削除記録の API を追加する
    - 一覧の学習先にローカル学習の参照を加える
```
