# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 00〜07 | `docs/issue-628/` |
| 2 | backend: サービス ID の解決結果・最近の呼び出し・管理用 API・ログ | `waha-emulator/waha_emulator/`・`waha-emulator/tests/` |
| 3 | 画面: ひな形・はじめの手順・サービス ID を調べる | `waha-emulator/ui/src/` |
| 4 | README | `onprem/README.md`・`waha-emulator/README.md` |
| 5 | 動作確認とスクリーンショット | `docs/issue-628/` |

## 各コミットメッセージ案

```
#628 issue-628 サービス ID で使われる定義とモデルを返す管理用 API を足す
    - 定義の種類（エディター／設定ファイル／ひな形／既定）とノードごとの VENDOR・MODEL_NAME を返す
    - 既定で動いたときに警告ログを出し、最近の呼び出しを記録する
```

```
#628 issue-628 エディターに、はじめの手順とサービス ID を調べる画面を足す
    - ひな形に下書き → 推敲を足す
    - SecuAiGent の入れ場所（画面・項目・DB の列）を書く
```
