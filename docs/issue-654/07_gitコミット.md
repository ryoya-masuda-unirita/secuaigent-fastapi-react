# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 00〜07 を作成 | `docs/issue-654/00`〜`07` |
| 2 | サーバーから版 1・版 2 の読み込み・変換を削除し、テストを版 3 に付け替える | `waha-emulator/waha_emulator/`、`waha-emulator/tests/` |
| 3 | 画面から版 1 の変換・版 2 の「開けません」を削除 | `waha-emulator/ui/src/` |
| 4 | README を直す | `waha-emulator/README.md`、`onprem/README.md` |
| 5 | 動作確認を記録 | `docs/issue-654/06`・`08`、スクリーンショット |
| 6 | code-review.md を作成 | `docs/issue-654/code-review.md` |

## 各コミットメッセージ案

```text
#654 issue-654 00〜07 のドキュメントを作成
    - 着手前に DB の版を確かめ、sample-echo（版 1）を版 3 で作り直した結果を記録
```

```text
#654 issue-654 サーバーから版 1・版 2 のワークフロー形式の読み込みを削除
    - graph.py・graph_workflow.py を削除し、定義の型を FlowDefinition だけにする
    - 版 2 を一覧に unsupported で出す仕組みを削除
    - テスト部品の graph_data を消し、flow_data（検索ノードの有無を選べる）に付け替える
    - 版 1・版 2 にしかないテストを消す
```

```text
#654 issue-654 画面から版 1 の変換と版 2 の「開けません」を削除
    - convertLegacy・hasPlainAnswerNode・Legacy 型・unsupported を削除
```

```text
#654 issue-654 README から版 1・版 2 の説明を削除
```
