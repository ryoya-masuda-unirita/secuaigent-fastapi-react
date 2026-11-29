# code-review 結果

`/code-review medium 621` の結果。🔴 致命的の指摘はなかった。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `client/src/components/features/admin/feedback/feedback-learning-operation.ts` | 保存した操作の記録が読めない・保存先を使えないと、学習先ダイアログの描画で例外になる | 対応済み |
| 2 | 🟡 注意 | `client/src/components/features/admin/feedback/feedback-learning-operation.ts` | 選び直したローカルの追加が実際には行われていないと、その学習先が選べないまま残る | 対応しない |
| 3 | 🟡 注意 | `client/src/components/features/admin/feedback/use-feedback-learning-dialog.ts` | `add` 段階の途中の操作の学習先が候補から外れると、確定も選び直しもできない | 対応しない |
| 4 | 🔵 提案 | `client/src/components/features/admin/feedback/feedback-learning-operation.ts` | 移動の削除中（`delete` 段階）に、追加済みのファイルも削除件数に数える | 対応しない |
| 5 | 🔵 提案 | `client/src/components/features/admin/feedback/feedback-learning-operation.ts` | `withActiveOperation` が `navigator.locks` の有無を確かめない。処理中などの拒否で案内が出ない | 一部対応 |
| 6 | 🔵 提案 | `client/src/components/features/admin/feedback/satisfaction-tab.tsx` | `roomId` の無い行で追加学習を押すと何も起きない | 対応しない |
| 7 | 🔵 提案 | `client/src/lib/constants/api-paths.ts` | `INDEXES.ADDITIONAL_LEARNING`・`LOCAL_SERVER.ADDITIONAL_LEARNING` が使われなくなった | 対応しない |

## 詳細

### 1. 読めない記録で描画が落ちる（🟡 注意）→ 対応済み

`read()` で `localStorage.getItem` の例外は「途中の操作なし」とし、`JSON.parse` の失敗は記録を消して「途中の操作なし」とした（console.error で記録する）。移植元も同じ作りだが、壊れた記録が残ると画面が開けなくなり、消す手段もないため直した。テスト `treats an unreadable record as no pending operation and removes it` を足した。`local-training-api.ts` の `readDeletion` は描画からは呼ばれず、操作中の例外として扱われるため変えていない。

### 2. ローカルの選び直しが片付かない（🟡 注意）→ 対応しない

移植元 `reconcileDetachedAddition` と同じ挙動。ローカルの追加が「行われていない」と言い切る手段（server-local の操作状態の照会）が移植元にも無く、独自に判断すると二重登録の危険がある。移植元の扱いに合わせる。

### 3. `add` 段階で学習先が候補外になる（🟡 注意）→ 対応しない

移植元 `FeedbackLearningDialogController.confirmDisabled` と同じ条件。候補外の学習先の扱いは NAW-1462 の残り（#606「候補外の学習先の解除と再開」）の範囲のため、そちらで移植元に合わせる。

### 4. 移動の削除中の件数表示（🔵 提案）→ 対応しない

移植元 `describe` と同じ（`confirm-delete` のときだけ追加済みを除く）。この状態では確定ボタンが「前の操作を続ける」になり、確定しても追加済みのファイルは消さない（`removeOldFiles` が除く）ため、データは失われない。

### 5. `navigator.locks` の確認と拒否時の案内（🔵 提案）→ 一部対応

`withActiveOperation` に `changeState` と同じ確認を入れ、使えなければ「学習先を確認できません」の案内を出して始めないようにした（`closePendingCleanup` が先に呼ぶため TypeError になっていた）。処理中・結果不明の学習先の拒否で案内を出さないのは移植元と同じため変えていない。

### 6. `roomId` の無い行（🔵 提案）→ 対応しない

server の満足度一覧の応答（`server/app/schemas/feedback.py`）で `roomId` は必須のため、実際には起きない。

### 7. 使われなくなった API パス（🔵 提案）→ 対応しない

`API_PATHS` は移植元 `api-paths.config.ts`・`training-data.constants.ts` の全パスを持つ方針（`client/.claude/CLAUDE.md`）で、移植元にも両方のパスが残っているため、揃えて残す。
