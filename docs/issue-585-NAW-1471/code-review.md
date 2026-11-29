# code-review 結果

PR #609 の差分（server・secuaigent-server-local）を移植元 NAW-1471（`583c5d712`）と突き合わせて自己レビューした。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `server/app/services/library_service.py` | 一覧・問い合わせ先 API が、共有されたライブラリのセキュアアシスタントの LOCAL_SERVER の API キーを返す | 対応しない |
| 2 | 🟡 注意 | `server/app/repositories/library_repository.py` | 空白だけの `title` を検索語なしとして扱うようになった（従来は空白で部分一致） | 対応しない |
| 3 | 🟡 注意 | server / secuaigent-server-local | 新しい server は古い server-local が送る平文タイトルを 400 にする | 対応しない（PR に明記） |
| 4 | 🔵 提案 | `server/app/services/library_service.py` | 一覧のアシスタントのエンドポイントを、異なるアシスタントごとに 1 回ずつ引いている | 対応しない |

🔴 致命的な指摘はない。

## 詳細

### 1. API キーを一覧で返す（🟡 注意）→ 対応しない

移植元も一覧・問い合わせ先で詳細 API と同じ `toAssistantResponse` を使い、同じキーを返す。client が secuaigent-server-local にタイトルを問い合わせるのに必要で、詳細 API（既存）で既に見える範囲と同じため、移植元に合わせる。

### 2. 空白だけの検索語（🟡 注意）→ 対応しない

移植元の `titleMatches` は `title.isBlank()` で条件を外す。移植元の振る舞いに揃えた変更。

### 3. デプロイの順序（🟡 注意）→ 対応しない

移植元 §4.3 と同じ前提。PR 本文の未確認事項に、server と secuaigent-server-local を同時に更新する必要があることを書いた。

### 4. エンドポイントの取得回数（🔵 提案）→ 対応しない

同じアシスタントは 1 回だけ引くため、回数はページ内の異なるアシスタントの数（通常は少数）に限られる。まとめて引くリポジトリ関数を増やすほどの効果はない。
