# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | ドキュメントを作成 | `docs/issue-669/00`〜`07` |
| 2 | server の unit・integration で共通の部品を helpers に集め、unit のテストファイル同士の import をなくす（integration の conftest が helpers を使うため先に入れる） | `server/tests/helpers.py`・`server/tests/conftest.py`・`server/tests/unit/*` |
| 3 | server の integration のデータ作成を factories と conftest に集める | `server/tests/integration/factories.py`・`server/tests/integration/conftest.py`・`server/tests/integration/test_*.py` |
| 4 | server-local のテストファイル同士の import をなくす | `secuaigent-server-local/tests/*` |
| 5 | 動作確認を記録 | `docs/issue-669/06`・`08` |

## 各コミットメッセージ案

```text
#669 issue-669 ドキュメントを作成
    - docs/issue-669 の 00〜07 を作成
```

```text
#669 issue-669 server の integration テストのデータ作成を factories と conftest に集める
    - テナント・ユーザー・認証ヘッダー・プラン・サブスクリプション・token usage・上限到達を factories.py の関数にする
    - admin_user・member_user・各ヘッダー・client・ファイル API の fixture を conftest に集める
```

```text
#669 issue-669 server のテストの共通部品を helpers に集める
    - migration の部品・SSE の分解・検証用アプリを tests/helpers.py にする
    - fake_redis をルートの conftest に移す
    - unit の RAG の部品を rag_helpers.py に移し、テストファイル同士の import をなくす
```

```text
#669 issue-669 server-local のテストファイル同士の import をなくす
    - 学習ファイル API とメッセージのストリームの部品を tests/helpers.py に移す
```
