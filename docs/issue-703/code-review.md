# code-review 結果

PR #711 の `develop` との差分を、DB原子性・複数プロセス・API契約・秘密情報・UI状態維持・既存自動移行の観点でレビューした。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `ui/src/editor/useEditor.ts` / `ui/src/api/client.ts` | UIが409の日本語文言を部分一致してrevision競合を判定しており、文言変更で退避・再読込が出なくなる | 対応済み |
| 2 | 🟡 注意 | `admin/router.py` / `workflows/service.py` | APIレスポンスへ加えたrevisionをそのまま検証・旧版移行へ送ると、定義側で未知項目として拒否される | 対応済み |

## 詳細

### 1. 競合種別の文字列判定（🟡 注意）→ 対応済み

409はサービスID重複にも使われるため、HTTPステータスだけではrevision競合を区別できない。当初は日本語メッセージの一部で識別していたが、表示文言の修正で挙動が壊れる。

revision競合だけ `detail.code=revision_conflict` と `detail.message` を返す構造化エラーに変更し、`ApiError.code` で分岐するようにした。従来の文字列detailも互換維持し、クライアント単体テストを追加した。

### 2. revisionメタデータと定義検証（🟡 注意）→ 対応済み

ワークフロー定義のパーサーは未知のルート項目を拒否するため、取得結果をそのまま検証・移行するとrevisionが400の原因になる。検証前はrevisionを定義から分離し、移行では分離して変換後に同じrevisionを戻すようにした。APIテストでrevision付き検証と旧版移行を固定した。

## 最終確認

- 🔴 致命的な指摘なし
- waha-emulator: Ruff/mypy成功、pytest 554 passed, 13 skipped
- UI: ESLint/TypeScript/build成功、200 tests passed
- PostgreSQL実DBテストは環境変数未設定のためskip。条件付きUPDATEの統合テストは実行可能な形で追加済み
- `git diff --check` 成功
