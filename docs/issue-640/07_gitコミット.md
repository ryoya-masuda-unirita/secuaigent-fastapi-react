# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 00〜07 | `docs/issue-640/` |
| 2 | 試し実行 API に添付ファイル・会話履歴を足す | `waha-emulator/waha_emulator/`・`waha-emulator/tests/` |
| 3 | 試し実行のパネルに添付ファイル・会話履歴・画像説明を足す | `waha-emulator/ui/src/` |
| 4 | README | `waha-emulator/README.md` |
| 5 | 動作確認の記録 | `docs/issue-640/08_動作確認.md`・`screenshots/` |

## 各コミットメッセージ案

```text
#640 issue-640 試し実行で添付ファイル・会話履歴を送れるようにする
    - 試し実行 API の本文に attachment（base64）・history を足し、server-local と同じスロットに渡す
    - 資料を使う生成AI で添付を渡さない理由の文言を、移植元に合わせる
```

```text
#640 issue-640 試し実行のパネルに添付ファイル・会話履歴・画像説明を足す
    - 添付ファイルを選ぶ欄と会話履歴の欄、受け取る生成AI がないときの注意
    - 回答の imageExplanations を出す
```
