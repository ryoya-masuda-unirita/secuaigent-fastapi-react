# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs を作成 | `docs/issue-653/` |
| 2 | パッケージの作り直し（servicerun・admin・studio/nodes）、埋め込みノード、サービス ID の当て方、設定ファイル・JSON 保存の削除 | `waha-emulator/waha_emulator/`・`waha-emulator/tests/` |
| 3 | 取り込みのスクリプト | `waha-emulator/scripts/` |
| 4 | 画面 | `waha-emulator/ui/` |
| 5 | compose・README | `onprem/`・`waha-emulator/README.md` |
| 6 | 動作確認 | `docs/issue-653/08_動作確認.md`・`screenshots/` |

## 各コミットメッセージ案

```
#653 issue-653 ワークフローをノードを線でつないだもの 1 つにまとめる
    - waha_emulator を servicerun・admin・studio に分け、ノードの処理を studio/nodes/<種類>.py にする
    - 学習・削除・同期を埋め込みノードにする（#627）
    - 設定ファイル・既定ワークフロー・JSON 保存を消す（#652）
```
