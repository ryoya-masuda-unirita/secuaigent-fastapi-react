# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | ドキュメント 00〜07 | `docs/issue-664/` |
| 2 | 仮画面の検出の撤去 | `e2e-explorer/` |
| 3 | Dockerfile の重複・dockerignore | `e2e-explorer/docker/`・`e2e-spec/docker/`・README |
| 4 | CI の単体テスト | `.github/workflows/e2e-checks.yml` |
| 5 | e2e-spec の未使用 export | `e2e-spec/src/`・README |
| 6 | 名前の変更 | 両モジュールの compose・設定・package・README |
| 7 | 動作確認・レビュー | `docs/issue-664/` |

## 各コミットメッセージ案

```
#664 issue-664 e2e-explorer の仮画面の検出を撤去する
    - placeholderMarkers・isPlaceholder・placeholderStates・レポートの列・テスト・README を消す
```

ほかのコミットも同じ形式（`#664 issue-664 変更概要` + 4 スペースの `-` の詳細）にする。
