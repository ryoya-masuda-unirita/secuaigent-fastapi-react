# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs を作成 | `docs/issue-644/` |
| 2 | ワークフローを DB に保存できるようにする | `waha-emulator/waha_emulator/`・`waha-emulator/tests/`・`waha-emulator/pyproject.toml`・`uv.lock` |
| 3 | onprem の compose で DB に保存し、手順を書く | `onprem/`・`waha-emulator/README.md` |
| 4 | 動作確認・code-review | `docs/issue-644/` |

## 各コミットメッセージ案

```text
#644 issue-644 エミュレーターのワークフローの DB 保存の docs を作成
    - 00_チケット内容.md〜07_gitコミット.md を作成
```

```text
#644 issue-644 エディターのワークフローを DB に保存できるようにする
    - WAHA_STUDIO_DATABASE_URL を設定すると、waha スキーマの表に保存する
    - サービス ID の一意制約・変更履歴の表を作る
    - DB 保存では平文の秘密を 400 にする
    - 保存先ディレクトリの JSON を起動時に取り込む
```
