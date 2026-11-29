# code-review 結果

`/code-review medium 622` の結果。🔴 致命的はなかった。

## 指摘一覧

| # | 重大度 | ファイル | 指摘内容 | 対応 |
|---|---|---|---|---|
| 1 | 🟡 注意 | `client/src/components/features/admin/feedback/feedback-local-learning.ts` | 本文作成を共通トーストの try の外へ出したため、想定外の失敗が無言になる | 対応済み |
| 2 | 🟡 注意 | `client/src/components/features/admin/feedback/folder-modal.tsx` | クラウド可否の確認が通信失敗したとき、登録済みのクラウド先に「学習を解除」が出る | 対応済み |
| 3 | 🟡 注意 | `client/src/components/features/admin/feedback/folder-modal.tsx` | 同じ失敗で、後片付け待ちのクラウド先の「後片付けして選び直す」が出ず確定できない | 対応しない |
| 4 | 🔵 提案 | `client/src/components/features/admin/feedback/additional-learning-content.ts` | 一覧の概要に切り替える分岐が使われなくなった | 対応済み |
| 5 | 🔵 提案 | `client/src/components/features/admin/feedback/feedback-learning-source.test.ts` | 書き換えたテスト名が日本語のまま | 対応済み |
| 6 | 🔵 提案 | `docs/issue-606-NAW-1462/05_テスト詳細設計.md` | 05 に書いた画面テストが PR に無い | 対応済み（docs を実際に合わせた） |

## 詳細

### 1. 想定外の失敗が無言になる（🟡 注意）→ 対応済み

本文作成を別の try に分け、案内済みの失敗（`ApiError`・`LearningContentFetchError`・`CloudSourceError`・`RoomLearningError`）以外では従来どおり共通の失敗トーストを出すようにした。`use-feedback.test.ts` にテストを足した。

### 2. 確認失敗時に「学習を解除」が出る（🟡 注意）→ 対応済み

移植元（`FolderModalComponent.excludedSelectedFolder`）は取得中だけ隠すが、移植元の設計書は「候補の確認が終わるまでは、候補外の登録先の名前と解除ボタンを隠す」としている。照会の失敗は確認が終わっていない状態とみなし、`candidatesChecked`（state が `ready`）のときだけ出すようにした。一時的な通信失敗で有効なクラウドの学習を解除させないため。`folder-modal.test.tsx` にテストを足した。

### 3. 確認失敗時に後片付けへ進めない（🟡 注意）→ 対応しない

移植元の `excludedCleanupOperationId` も候補の状態が `ready` のときだけ値を持ち、同じ動きになる。照会に失敗した状態では、後片付け待ちの学習先が本当に候補外かを判断できないため、後片付けを出さないのは妥当。ダイアログを開き直せば照会し直す。状態欄に「学習先を確認できません」が出るので、利用者は止まっている理由が分かる。

### 4. 使われなくなった分岐（🔵 提案）→ 対応済み

`buildAccuracyAdditionalLearningContent` の原文を必須にし、一覧の概要に切り替える分岐を消した。テストは原文を渡す形に直した。

### 5. テスト名（🔵 提案）→ 対応済み

英語名にし、意図を日本語のコメントに移した。

### 6. 05 と実際のテストの差（🔵 提案）→ 対応済み

画面を通した BF-04 のテストは、ローカル用サーバーの追加学習・学習ファイル一覧・記録のモックが要り規模が大きいため作らず、05・08 を実際のテストに合わせ、画面を通した確認を 08 の未確認事項に書いた。
