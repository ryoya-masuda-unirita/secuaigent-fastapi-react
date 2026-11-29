# code-review 結果

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🔵 提案 | `client/src/components/features/admin/groups/group-templates-added-at.test.tsx` | 画面のテストは翻訳キーで確かめており、実際の文言の組み合わせは JSON のテストに分かれている | 対応しない |

## 詳細

### 1. 文言の確認がキーと JSON に分かれている（🔵 提案）→ 対応しない
テスト全体の `t()` はキーを返す設定で、実辞書を読み込む仕組みは無い。画面が使うキー（BF-01〜03）と、そのキーの ja・en の文言（BF-05）を分けて確かめれば、移植元の不具合（文言の誤り・placeholder 未指定・列の値）はどれも検出できるため、このままとする。

## 自己レビューで確かめたこと
- 移植元 MR !205（`b545e4afd`）と同じ変更（i18n のキー置き換え・placeholder・testidPrefix・列の値）になっている。`TEAM.TEMPLATE` の ja 辞書は移植元と一致
- `TEAM.TEMPLATE.UPDATED_AT` の参照は他に無い（grep）
- server は `addedAt` を返し、並べ替えキー `addedAt` にも対応済み（`group_prompt_template_repository.py`）。server 変更は不要
- スコープ外の変更なし
