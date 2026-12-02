# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `waha-emulator/waha_emulator/config.py` | 短すぎる管理キーの設定検証エラーに入力値が表示される可能性 | 対応済み |
| 2 | 🟡 注意 | `.github/workflows/generative-ai-adapter-tests.yml` | nginx検証コンテナに必須の管理キーがなく、CIが失敗する | 対応済み |

## 詳細

### 1. 設定検証エラーの秘密露出（🟡 注意）→ 対応済み

- 管理キーを `SecretStr` で保持し、Settingsの `repr` に出さない実装に変更した。
- `hide_input_in_errors=True` を設定し、長さ検証失敗時のValidationErrorにも入力値を含めないことをテストした。
- 修正後にruff、mypy、全Pythonテスト（575 passed, 17 skipped）を再実行した。

### 2. CIのnginx検証で管理キーが未設定（🟡 注意）→ 対応済み

- CIの `docker run ... nginx -t` に検証用の32文字以上の管理キーを追加した。
- 値はCI限定の公開ダミーで、ビルド後のnginx設定検証にだけ使う。

## その他の確認

- `/admin` の全既存ルーターに共通認証が適用され、servicerunは対象外であることを確認した。
- ヘッダー比較は定数時間比較で、失敗応答とログに認証値を出さないことを確認した。
- nginx/Viteの認証値はプロキシの上流ヘッダーだけに使われ、生成したバンドルに含まれないことを確認した。
- 未対応の致命的な指摘はない。
