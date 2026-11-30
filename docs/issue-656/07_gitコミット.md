# 07_gitコミット

## コミット分割案

| # | コミット内容 | 対象ファイル |
|---|---|---|
| 1 | ドキュメント（00〜07） | `docs/issue-656/` |
| 2 | 未使用のコードを消す | `embedding.py`・`test_service_embedding.py`（テストの削除）・`embedding_controller.py`・`domain.py`・`settings.py`・`model.py`・`resource_set.py`・`constants.py` |
| 3 | 識別子の切り詰めをまとめる | `vector/target.py`・`vector/schema.py`・`test_vector_pgvector.py` |
| 4 | assert のないテストの docstring | テスト 7 ファイル（`test_service_embedding.py` の 1 件は #2 に含める） |
| 5 | 動作確認の記録 | `docs/issue-656/08_動作確認.md` |
| 6 | レビュー結果 | `docs/issue-656/code-review.md` |

## 各コミットメッセージ案

```text
#656 issue-656 00〜07 のドキュメントを作成
    - 候補ごとの参照確認と移植元の有無、消す・残すの判定を記録
```

```text
#656 issue-656 generative-ai-adapter の未使用のコードを消す
    - 埋め込みの旧サービス 2 クラスとそのテスト、request_embedding_api を削除
    - RequestSchema の clear_* と、呼び出し元がなくなった clear_tool_choice を削除
    - from_vector_db・delete_file_unique_id・ingestion_tables・runtime_indexes・OUT_MODE_LEGACY_TSV を削除
```

```text
#656 issue-656 索引名の 63 文字の切り詰めを 1 か所にまとめる
    - vector/target.py に suffixed_identifier を置き、HNSW と PGroonga の索引名で使う
    - schema.py の未使用の正規表現・接尾辞・重複した上限を削除
    - HNSW 索引名の切り詰めのテストを追加
```

```text
#656 issue-656 assert のないテストに例外を出さないことを明記する
    - 9 件の docstring を「例外を出さないこと」に揃える
```

```text
#656 issue-656 08_動作確認.md に確認結果を記録
    - 4 プロジェクトと waha-emulator の pytest・ruff・mypy の結果
```

```text
#656 issue-656 code-review.md を作成
    - セルフレビューの指摘と対応を記録
```
