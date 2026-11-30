# code-review 結果

対象: `server/.python-version`（新規）、`docs/local-dev.md`（節の追加）、`docs/issue-667/`。コードの変更はない。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔵 提案 | `.github/workflows/backend-tests.yml` | CI の `python-version: "3.12"` と `server/.python-version` の 2 か所にバージョンがある。`python-version-file: server/.python-version` にすれば 1 か所で済む | 対応しない |
| 2 | 🔵 提案 | `docs/local-dev.md` | 手順の例が `server/` だけで、他の 3 ディレクトリはディレクトリ名の列挙のみ | 対応しない |

## 詳細

### 1. CI のバージョン指定を `.python-version` に寄せる（🔵 提案）→ 対応しない

他のワークフロー（server-local・generative-ai-adapter）も同じく直書きしており、変えるなら全ワークフローをまとめて変えるべきで、この Issue の範囲（`.python-version` を足す・手順を書く）を超える。値はどちらも 3.12 で一致しているため、今は問題ない。

### 2. 手順の例が `server/` だけ（🔵 提案）→ 対応しない

対象の 4 ディレクトリは本文に列挙し、コードブロックに「ディレクトリごとに実行する」と書いた。4 回分のコマンドを並べるより短く読める。
