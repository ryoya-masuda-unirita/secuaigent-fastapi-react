# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 00〜07 | `docs/issue-643/` |
| 2 | プロパティの候補に VENDOR と環境変数 | `waha-emulator/waha_emulator/studio/catalog.py`・`tests/test_studio_admin_api.py` |
| 3 | エディターの画面を作り直す | `waha-emulator/ui/` |
| 4 | README・動作確認・スクリーンショット | `waha-emulator/README.md`・`onprem/README.md`・`docs/issue-643/` |
| 5 | レビューの指摘の修正と code-review.md | 該当ファイル |

## 各コミットメッセージ案

```text
#643 issue-643 ワークフローエディターの作り直しの docs を書く
    - 00〜07 を作成
```

```text
#643 issue-643 プロパティの候補に VENDOR ごとの欄と環境変数の名前を足す
    - 生成AI・埋め込み・ベクトル DB の VENDOR ごとに、出す欄・既定値・隠す値を返す
    - 接続に使う環境変数の名前と設定済みかを返す（値は返さない）
```

```text
#643 issue-643 ワークフローエディターを今風の画面に作り直す
    - 上部バー・パレット・サイドパネル・下の試し実行パネル・トースト・ライト／ダーク
    - 線・ノードのホバーの × と右クリックの削除、引き直しの置き換え、引けない理由をその場に出す
    - VENDOR のプルダウンと欄の出し分け、API キーの環境変数
```
