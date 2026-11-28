# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔵 提案 | `server/app/schemas/prompt_template.py` | validator は代入時に走らないため、構築後に `addedAt` を代入すると UTC が付かない | 対応しない |
| 2 | 🔵 提案 | `server/app/schemas/` | 他エンティティ（アシスタント等）の日時も同じ形式に揃える横展開 | 対応しない |

## 詳細

### 1. 構築後の代入（🔵 提案）→ 対応しない

`PromptTemplateResponse` を作る箇所（`prompt_template_service.py`・`group_service.py` のグループ所属テンプレート一覧）はすべてコンストラクタで `updatedAt`・`addedAt` を渡しており、validator を通る。構築後に代入しているのは `AssistantResponse`（`group_service.py` 944 行）で、本 Issue の対象外。

### 2. 横展開（🔵 提案）→ 対応しない

移植元の NAW-1480 もプロンプトテンプレートのみを対象としている（スコープを守る）。こちらの列はいずれも timestamptz で、PostgreSQL 経由では aware で返る。

🔴 致命的な指摘はなし。
