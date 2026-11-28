# 07_gitコミット

## コミット分割案
1. docs（00〜08）
2. 実装とテスト
3. code-review.md

## 各コミットメッセージ案
```
#574 issue-574 NAW-1480 プロンプトテンプレートの更新日時をタイムゾーン付きで返す
    - PromptTemplateResponse の updatedAt・addedAt で、タイムゾーンの無い値を UTC として扱う
    - 一覧の更新日時がタイムゾーン付きで保存時刻どおりに返るテストを追加する
```
