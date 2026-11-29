# 07_gitコミット

## コミット分割案
1. docs 00〜07
2. マイグレーション・モデル・リポジトリ
3. サービス・ルーター・テスト
4. 08_動作確認・タスクリスト更新
5. code-review.md

## 各コミットメッセージ案
```
#597 issue-597 NAW-1418 ローカル連携サーバーのフィードバック学習の設計を作成する
    - docs 00〜07 を作成する
#597 issue-597 NAW-1418 学習ファイルの操作 ID と操作ガードのテーブルを追加する
    - files に learning_operation_id を追加する
    - local_operation_guards を追加する
#597 issue-597 NAW-1418 学習ファイルの照会・解除と操作 ID 付きの追加学習を追加する
    - 移植元 IndexController・FileService・OperationGuard を移植する
```
