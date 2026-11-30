# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | docs 00〜07 を作成 | `docs/issue-665/` |
| 2 | 不要なファイルを消す | `docs/調査結果/`・`docs/issue-163/25DA61_結合テスト項目書_md/`・`docs/issue-139/mypy_report_raw.txt` |
| 3 | 項目書を e2e-spec に移す | `e2e-spec/spec-book/`・`e2e-spec/src/`・`e2e-spec/tests/`・`e2e-spec/README.md` |
| 4 | 古い記述を直す | `docs/github-projects-setup.md`・`README.md`・`AGENTS.md` |
| 5 | 動作確認を記録 | `docs/issue-665/06`・`08` |

## 各コミットメッセージ案

```text
#665 issue-665 docs とルート直下の整理のドキュメントを作成
    - 00_チケット内容.md〜07_gitコミット.md を作成
    - 方針を決める項目（#309 の二重・使い捨てスクリプト・下書き・スクリーンショット）はすべて残すと決めた
```

```text
#665 issue-665 参照されていない調査メモ・項目書の複製・mypy の生ログを消す
    - docs/調査結果/ を削除
    - docs/issue-163/25DA61_結合テスト項目書_md/ を削除（ルートの正本と差分なし）
    - docs/issue-139/mypy_report_raw.txt を削除
```

```text
#665 issue-665 結合テスト項目書を e2e-spec/spec-book/ に移す
    - ルートの 25DA61_結合テスト項目書_md/ を git mv
    - SPEC_BOOK_DIR を e2e-spec/spec-book に変更
    - README・spec・catalog のコメントのパスを直す
```

```text
#665 issue-665 GitHub Projects の手順と AGENTS.md の古い記述を直す
    - github-projects-setup.md のリポジトリ名と列名（Review）を直す
    - README の案内表から github-projects-setup.md へ張る
    - AGENTS.md の secuaigent-infra を移植済みの記述にする
```

```text
#665 issue-665 動作確認の結果を記録
    - 08_動作確認.md を作成し、06_タスクリスト.md を更新
```
